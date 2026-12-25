"""Experiment 1: laptop-uploaded ImageWoof frames sent edge -> bridge over LoRa, with timings.

One laptop is connected to both boards. For every validation image the runner
uploads the 224x224 big-endian RGB565 frame (ImageWoofTraining/frames.py) to the
edge lora_experiment firmware (USB CDC port 1). The edge first runs the local path:
on-device inference and the result packet over LoRa (local.csv). It then sends the RAW
frame and JPEG versions at every sweep quality over LoRa. The bridge_v2 receiver
reassembles each image and forwards it with its timing JSON and a forward report to the
laptop (USB CDC port 1). Received images are decoded and classified by the cloud model one
at a time, and both steps are timed (transfers.csv).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import queue
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for path in (HERE, ROOT / "ImageWoofTraining", ROOT / "experiments"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from frames import model_frame, pack_rgb565_be  # noqa: E402
from common.experiment_settings import (DEFAULT_SETTINGS, add_output_arguments, class_names, discover_samples,
                                 effective_settings, prepare_output, setting_path)  # noqa: E402
import lora_link  # noqa: E402

FRAME_SIZE = 224
OUTPUT_BASE = HERE / "experiments"
ACCEPT_RETRIES = 3
BUSY_RETRY_S = 10.0
# Converts the reader's perf_counter record times to Unix time, so elapsed time spans resumed runs.
PERF_TO_UNIX_S = time.time() - time.perf_counter()

EDGE_JSON_FIELDS = ["sender_elapsed_ms", "data_retries", "data_ack_timeouts", "ack_timeout_ms",
                    "edge_initial_wait_ms", "edge_airtime_ms", "edge_tx_busy_ms",
                    "edge_duty_wait_ms", "edge_ack_wait_ms"]
RECEIVER_JSON_FIELDS = ["transfer_duration_ms", "receiver_metadata_wait_ms", "receiver_ack_duty_wait_ms",
                        "receiver_ack_airtime_ms", "duplicate_fragments"]
TRANSFER_FIELDS = (["sample", "label", "upload_seq", "variant", "report_unix_s", "image_id", "format", "jpeg_quality",
                    "edge_status", "image_size_bytes", "bpp", "upload_ms", "edge_encode_us", "edge_total_ms"]
                   + EDGE_JSON_FIELDS + RECEIVER_JSON_FIELDS
                   + ["forward_us", "forward_bytes", "laptop_variant_ms", "received", "prediction", "correct",
                      "cloud_confidence", "cloud_decode_ms", "cloud_infer_ms"])
METRIC_FIELDS = ["format", "jpeg_quality", "variants", "delivered", "delivery_rate", "mean_image_size_bytes",
                 "mean_bpp", "mean_edge_encode_us", "mean_edge_total_ms", "mean_edge_initial_wait_ms",
                 "mean_edge_airtime_ms", "mean_edge_tx_busy_ms", "mean_edge_duty_wait_ms", "mean_edge_ack_wait_ms",
                 "mean_transfer_duration_ms", "mean_receiver_metadata_wait_ms", "mean_forward_us",
                 "mean_laptop_variant_ms", "mean_data_retries", "classified", "accuracy",
                 "mean_cloud_decode_ms", "mean_cloud_infer_ms"]
LOCAL_TIMING_FIELDS = ["edge_capture_us", "edge_resize_us", "edge_preprocess_us", "edge_invoke_us",
                       "result_initial_wait_us", "result_airtime_us",
                       "result_duty_wait_us", "result_ack_wait_us", "result_retries", "result_ack_timeouts",
                       "edge_local_total_us", "forward_us", "laptop_local_ms"]
LOCAL_FIELDS = (["sample", "label", "upload_seq", "report_unix_s", "result_id", "edge_status", "edge_prediction", "edge_confidence",
                 "correct", "received"] + LOCAL_TIMING_FIELDS)
LOCAL_METRIC_FIELDS = (["samples", "delivered", "delivery_rate", "classified", "accuracy"]
                       + [f"mean_{field}" for field in LOCAL_TIMING_FIELDS])


def make_frame(path: Path) -> bytes:
    with Image.open(path) as image:
        return pack_rgb565_be(np.asarray(model_frame(image, FRAME_SIZE, FRAME_SIZE), dtype=np.uint8))


def receiver_rgb(frame: bytes) -> np.ndarray:
    """Laptop receiver RGB565 conversion (laptop/src/processor.py: value * 255 // max)."""
    pixels = np.frombuffer(frame, dtype=">u2").reshape(FRAME_SIZE, FRAME_SIZE).astype(np.uint32)
    red = ((pixels >> 11) & 0x1F) * 255 // 31
    green = ((pixels >> 5) & 0x3F) * 255 // 63
    blue = (pixels & 0x1F) * 255 // 31
    return np.stack([red, green, blue], axis=-1).astype(np.uint8)


def decode_jpeg(data: bytes) -> np.ndarray:
    with Image.open(io.BytesIO(data)) as image:
        array = np.asarray(image.convert("RGB"), dtype=np.uint8)
    if array.shape != (FRAME_SIZE, FRAME_SIZE, 3):
        raise ValueError(f"Unexpected decoded JPEG shape {array.shape}")
    return array


def received_rgb(image: lora_link.ReceivedImage) -> np.ndarray:
    if image.image_format == lora_link.FORMAT_RAW:
        if len(image.data) != lora_link.FRAME_BYTES:
            raise ValueError(f"RAW image {image.image_id} has {len(image.data)} bytes")
        return receiver_rgb(image.data)
    return decode_jpeg(image.data)


class UploadError(RuntimeError):
    pass


class Sweep:
    """All records belonging to one uploaded frame."""

    def __init__(self, seq: int):
        self.seq = seq
        self.upload_ms = 0.0
        self.accepted_at = 0.0
        self.local: tuple[float, lora_link.LocalReport] | None = None
        self.variants: list[tuple[float, lora_link.VariantReport]] = []
        self.end: lora_link.SweepEnd | None = None
        self.images: dict[int, tuple[float, lora_link.ReceivedImage]] = {}
        self.results: dict[int, tuple[float, lora_link.BridgePacket]] = {}
        self.forwards: dict[int, lora_link.ForwardReport] = {}
        self.bridge_other: list[lora_link.BridgePacket] = []

    def add_bridge(self, timestamp: float, record) -> None:
        if isinstance(record, lora_link.ReceivedImage):
            self.images[record.image_id] = (timestamp, record)
        elif isinstance(record, lora_link.ForwardReport):
            self.forwards[record.image_id] = record
        elif record.packet_type == lora_link.TYPE_RESULT:
            self.results.setdefault(record.message_id, (timestamp, record))
        else:
            self.bridge_other.append(record)

    def missing_bridge_records(self) -> bool:
        delivered = [report.image_id for _, report in self.variants if report.status == 0]
        if self.local is not None and self.local[1].status == 0:
            result_id = self.local[1].result_id
            if result_id not in self.results or result_id not in self.forwards:
                return True
        return any(image_id not in self.images or image_id not in self.forwards for image_id in delivered)


def write_all(port, data: bytes) -> None:
    for offset in range(0, len(data), lora_link.WRITE_CHUNK):
        port.write(data[offset:offset + lora_link.WRITE_CHUNK])
    port.flush()


def collect_bridge(bridge, sweep: Sweep) -> None:
    for timestamp, record in bridge.drain():
        sweep.add_bridge(timestamp, record)


def upload_and_sweep(edge_port, edge, bridge, seq: int, frame: bytes, accept_timeout: float,
                     variant_timeout: float, bridge_grace: float, log=print) -> Sweep:
    """Uploads one frame, waits for the full edge sweep and gathers the bridge's forwarded images."""
    request = lora_link.encode_frame_request(seq, frame)
    sweep = Sweep(seq)
    attempts = 0
    while True:
        edge.drain()
        for item in bridge.drain():
            log(f"  ignoring stale bridge record {item[1]!r:.120}")
        started = time.perf_counter()
        write_all(edge_port, request)
        sweep.upload_ms = (time.perf_counter() - started) * 1000
        accept = wait_for(edge, lambda r: isinstance(r, lora_link.Accept) and r.seq == seq, accept_timeout,
                          f"upload {seq} acceptance")
        sweep.accepted_at, status = accept[0], accept[1].status
        if status == lora_link.UPLOAD_OK:
            break
        attempts += 1
        if status == lora_link.UPLOAD_BUSY:
            log(f"  edge busy with a camera experiment, retrying in {BUSY_RETRY_S:.0f} s")
            time.sleep(BUSY_RETRY_S)
            continue
        if status in (lora_link.UPLOAD_BAD_CRC, lora_link.UPLOAD_BAD_LENGTH) and attempts < ACCEPT_RETRIES:
            log(f"  upload {seq} rejected with status {status}, retrying")
            continue
        raise UploadError(f"Edge rejected upload {seq} with status {status}")

    deadline = time.monotonic() + variant_timeout
    while sweep.end is None:
        collect_bridge(bridge, sweep)
        try:
            timestamp, record = edge.get(min(1.0, max(0.0, deadline - time.monotonic())))
        except queue.Empty:
            if time.monotonic() >= deadline:
                raise UploadError(f"No edge report for upload {seq} within {variant_timeout:.0f} s") from None
            continue
        if isinstance(record, lora_link.LocalReport) and record.seq == seq:
            sweep.local = (timestamp, record)
            deadline = time.monotonic() + variant_timeout
            log(f"  local: id={record.result_id} status="
                f"{lora_link.LOCAL_STATUS.get(record.status, record.status)} class={record.class_index} "
                f"conf={record.confidence_per_mille / 1000:.3f} invoke={record.invoke_us / 1000:.1f} ms "
                f"total={record.total_us / 1000:.1f} ms")
        elif isinstance(record, lora_link.VariantReport) and record.seq == seq:
            sweep.variants.append((timestamp, record))
            deadline = time.monotonic() + variant_timeout
            log(f"  variant {len(sweep.variants)}: id={record.image_id} fmt={record.image_format} "
                f"q={record.quality} status={lora_link.VARIANT_STATUS.get(record.status, record.status)} "
                f"size={record.image_size} total={record.edge_total_ms} ms")
        elif isinstance(record, lora_link.SweepEnd) and record.seq == seq:
            sweep.end = record

    grace_end = time.monotonic() + bridge_grace
    while True:
        collect_bridge(bridge, sweep)
        if not sweep.missing_bridge_records() or time.monotonic() >= grace_end:
            return sweep
        time.sleep(0.05)


def wait_for(reader, predicate, timeout: float, what: str):
    deadline = time.monotonic() + timeout
    while True:
        try:
            item = reader.get(max(0.0, deadline - time.monotonic()))
        except queue.Empty:
            raise UploadError(f"Timed out waiting for {what}") from None
        if predicate(item[1]):
            return item


def unix_time(perf_time: float) -> str:
    return f"{perf_time + PERF_TO_UNIX_S:.3f}"


def local_row(sample: str, label: str, sweep: Sweep, names: list[str]) -> dict:
    """The local path of one upload: on-device inference and the result packet over LoRa."""
    row = {field: "" for field in LOCAL_FIELDS}
    row.update({"sample": sample, "label": label, "upload_seq": sweep.seq, "edge_status": "missing",
                "received": 0})
    if sweep.local is None:
        return row
    report_time, report = sweep.local
    row.update({
        "report_unix_s": unix_time(report_time), "result_id": report.result_id, "edge_status": lora_link.LOCAL_STATUS.get(report.status, report.status),
        "edge_preprocess_us": report.preprocess_us, "edge_invoke_us": report.invoke_us,
        "result_initial_wait_us": report.initial_wait_us, "result_airtime_us": report.airtime_us,
        "result_duty_wait_us": report.duty_wait_us, "result_ack_wait_us": report.ack_wait_us,
        "result_retries": report.retries, "result_ack_timeouts": report.ack_timeouts,
        "edge_local_total_us": report.total_us,
        **{f"edge_{name}_us": "" if value == lora_link.NOT_MEASURED else value
           for name, value in (("capture", report.capture_us), ("resize", report.resize_us))},
    })
    if report.status != 1:
        prediction = names[report.class_index] if report.class_index < len(names) else ""
        row.update({"edge_prediction": prediction, "edge_confidence": f"{report.confidence_per_mille / 1000:.3f}",
                    "correct": int(prediction == label)})
    arrival = sweep.results.get(report.result_id)
    if arrival is not None:
        timestamp, packet = arrival
        try:
            row["edge_prediction"] = lora_link.decode_result(packet.payload)[0]
            row["correct"] = int(row["edge_prediction"] == label)
        except ValueError:
            pass
        forward = sweep.forwards.get(report.result_id)
        row.update({"received": 1, "forward_us": forward.forward_us if forward else "",
                    "laptop_local_ms": f"{(timestamp - sweep.accepted_at) * 1000:.3f}"})
    return row


def sweep_rows(sample: str, label: str, sweep: Sweep) -> tuple[list[dict], list[lora_link.ReceivedImage]]:
    rows, images = [], []
    previous = sweep.local[0] if sweep.local is not None else sweep.accepted_at
    for index, (report_time, report) in enumerate(sweep.variants):
        image_time, image = sweep.images.get(report.image_id, (None, None))
        forward = sweep.forwards.get(report.image_id)
        measurements = image.measurements if image is not None else {}
        is_raw = report.image_format == lora_link.FORMAT_RAW
        row = {
            "sample": sample, "label": label, "upload_seq": sweep.seq, "variant": index,
            "report_unix_s": unix_time(report_time), "image_id": report.image_id, "format": "RAW" if is_raw else "JPEG",
            "jpeg_quality": "" if is_raw else report.quality,
            "edge_status": lora_link.VARIANT_STATUS.get(report.status, report.status),
            "image_size_bytes": report.image_size,
            "bpp": f"{report.image_size * 8 / (FRAME_SIZE * FRAME_SIZE):.6f}" if report.image_size else "",
            "upload_ms": f"{sweep.upload_ms:.3f}" if index == 0 else "",
            "edge_encode_us": report.encode_us, "edge_total_ms": report.edge_total_ms,
            **{field: measurements.get(field, "") for field in EDGE_JSON_FIELDS + RECEIVER_JSON_FIELDS},
            "forward_us": forward.forward_us if forward else "",
            "forward_bytes": forward.forwarded_bytes if forward else "",
            "laptop_variant_ms": f"{(image_time - previous) * 1000:.3f}" if image_time is not None else "",
            "received": int(image is not None), "prediction": "", "correct": "",
            "cloud_confidence": "", "cloud_decode_ms": "", "cloud_infer_ms": "",
        }
        rows.append(row)
        images.append(image)
        previous = report_time
    return rows, images


def classify(rows: list[dict], images: list, classifier) -> None:
    """Decodes and classifies each received image on its own, timing both steps as a server would."""
    if classifier is None:
        return
    for row, image in zip(rows, images):
        if image is None:
            continue
        started = time.perf_counter()
        try:
            array = received_rgb(image)
        except (ValueError, OSError) as error:
            row["prediction"] = f"decode_error: {error}"
            continue
        decoded = time.perf_counter()
        name, scores = classifier.predict([array])[0]
        finished = time.perf_counter()
        row.update({"prediction": name, "correct": int(name == row["label"]),
                    "cloud_confidence": f"{max(scores):.4f}",
                    "cloud_decode_ms": f"{(decoded - started) * 1000:.3f}",
                    "cloud_infer_ms": f"{(finished - decoded) * 1000:.3f}"})


def summarize(rows: list[dict]) -> list[dict]:
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in rows:
        groups[(row["format"], str(row["jpeg_quality"]))].append(row)

    def mean(items: list[dict], field: str) -> str:
        values = [float(item[field]) for item in items if item.get(field) not in ("", None)]
        return f"{sum(values) / len(values):.3f}" if values else ""

    def order(key):
        fmt, quality = key
        return (0, 0) if fmt == "RAW" else (1, -int(quality))

    metrics = []
    for key in sorted(groups, key=order):
        items = groups[key]
        delivered = [item for item in items if str(item["received"]) == "1"]
        classified = [item for item in delivered if item.get("correct") not in ("", None)]
        metrics.append({
            "format": key[0], "jpeg_quality": key[1], "variants": len(items), "delivered": len(delivered),
            "delivery_rate": f"{len(delivered) / len(items):.4f}",
            "mean_image_size_bytes": mean(items, "image_size_bytes"), "mean_bpp": mean(items, "bpp"),
            "mean_edge_encode_us": mean(items, "edge_encode_us"), "mean_edge_total_ms": mean(delivered, "edge_total_ms"),
            **{f"mean_{field}": mean(delivered, field) for field in (
                "edge_initial_wait_ms", "edge_airtime_ms", "edge_tx_busy_ms", "edge_duty_wait_ms",
                "edge_ack_wait_ms", "transfer_duration_ms", "receiver_metadata_wait_ms", "forward_us",
                "laptop_variant_ms", "data_retries")},
            "classified": len(classified),
            "accuracy": f"{sum(int(item['correct']) for item in classified) / len(classified):.4f}" if classified else "",
            "mean_cloud_decode_ms": mean(classified, "cloud_decode_ms"),
            "mean_cloud_infer_ms": mean(classified, "cloud_infer_ms"),
        })
    return metrics


def mean_of(items: list[dict], field: str) -> str:
    values = [float(item[field]) for item in items if item.get(field) not in ("", None)]
    return f"{sum(values) / len(values):.3f}" if values else ""


def summarize_local(rows: list[dict]) -> list[dict]:
    delivered = [row for row in rows if str(row["received"]) == "1"]
    classified = [row for row in rows if row.get("correct") not in ("", None)]
    return [{
        "samples": len(rows), "delivered": len(delivered),
        "delivery_rate": f"{len(delivered) / len(rows):.4f}" if rows else "",
        "classified": len(classified),
        "accuracy": f"{sum(int(row['correct']) for row in classified) / len(classified):.4f}" if classified else "",
        **{f"mean_{field}": mean_of(delivered, field) for field in LOCAL_TIMING_FIELDS},
    }]


def read_rows(path: Path, fields: list[str] | None = None) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if fields is not None and reader.fieldnames != fields:
            raise SystemExit(f"{path} has different columns from this version of the runner; "
                             "start a new run with --run instead of resuming it")
        return list(reader)


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def append_rows(path: Path, fields: list[str], rows: list[dict]) -> None:
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        if new:
            writer.writeheader()
        writer.writerows(rows)


def select_samples(samples: list[tuple[Path, str]], limit_per_class: int | None) -> list[tuple[Path, str]]:
    if limit_per_class is None:
        return samples
    counts: Counter = Counter()
    selected = []
    for path, label in samples:
        if counts[label] < limit_per_class:
            counts[label] += 1
            selected.append((path, label))
    return selected


def positive_integer(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--edge-port", required=True, help="Edge lora_experiment USB CDC 1 (upload port)")
    parser.add_argument("--bridge-port", required=True, help="Bridge bridge_v2 USB CDC 1 (data port)")
    add_output_arguments(parser)
    parser.add_argument("--input", type=Path, help="Labelled image folder (default: dataset in the settings)")
    parser.add_argument("--limit-per-class", type=positive_integer, help="Upload at most N images per class")
    parser.add_argument("--skip-cloud", action="store_true", help="Do not decode and classify the received images")
    parser.add_argument("--accept-timeout", type=float, default=30.0,
                        help="Seconds to wait for the edge to accept an upload")
    parser.add_argument("--variant-timeout", type=float, default=4 * 3600.0,
                        help="Seconds to wait for each edge variant report (SF12 RAW takes hours)")
    parser.add_argument("--bridge-grace", type=float, default=5.0,
                        help="Seconds to wait for bridge records after the edge reports the sweep end")
    return parser.parse_args(argv)


def open_port(name: str):
    import serial  # pyserial
    return serial.Serial(name, baudrate=115200, timeout=0.2, write_timeout=10)


def run(args: argparse.Namespace, open_serial=open_port, classifier_factory=None, log=print) -> Path:
    settings = effective_settings(args.settings)
    input_dir = (args.input or setting_path(settings["dataset"])).resolve()
    samples = select_samples(discover_samples(input_dir, settings), args.limit_per_class)
    output = prepare_output(args, OUTPUT_BASE)
    rows = read_rows(output / "transfers.csv", TRANSFER_FIELDS)
    local_rows = read_rows(output / "local.csv", LOCAL_FIELDS)
    edge_port = open_serial(args.edge_port)
    try:
        bridge_port = open_serial(args.bridge_port)
    except Exception:
        edge_port.close()
        raise
    try:
        return run_with_ports(args, settings, input_dir, samples, output, rows, local_rows, edge_port, bridge_port,
                              classifier_factory, log)
    finally:
        edge_port.close()
        bridge_port.close()


def run_with_ports(args, settings, input_dir, samples, output, rows, local_rows, edge_port, bridge_port,
                   classifier_factory, log) -> Path:
    transfers = output / "transfers.csv"
    local = output / "local.csv"
    done = {row["sample"] for row in rows}
    pending = [(path, label) for path, label in samples if str(path.relative_to(input_dir)) not in done]
    log(f"{len(samples)} samples, {len(samples) - len(pending)} already done, writing to {output}")

    classifier = None
    if not args.skip_cloud and pending:
        if classifier_factory is None:
            from common.cloud_classifier import CloudClassifier
            classifier_factory = CloudClassifier
        classifier = classifier_factory(1, settings)
        classifier.predict([np.zeros((FRAME_SIZE, FRAME_SIZE, 3), dtype=np.uint8)])  # keep warm-up out of timings
    names = class_names(settings)

    seq = max((int(row["upload_seq"]) for row in rows), default=0)
    edge = lora_link.SerialReader(edge_port, lora_link.EdgeStreamParser(), "edge-reader")
    bridge = lora_link.SerialReader(bridge_port, lora_link.BridgeStreamParser(), "bridge-reader")
    try:
        for number, (path, label) in enumerate(pending, start=1):
            seq += 1
            sample = str(path.relative_to(input_dir))
            log(f"[{number}/{len(pending)}] {sample} (seq {seq})")
            sweep = upload_and_sweep(edge_port, edge, bridge, seq, make_frame(path), args.accept_timeout,
                                     args.variant_timeout, args.bridge_grace, log)
            new_rows, images = sweep_rows(sample, label, sweep)
            classify(new_rows, images, classifier)
            new_local = local_row(sample, label, sweep, names)
            append_rows(local, LOCAL_FIELDS, [new_local])
            local_rows.append(new_local)
            append_rows(transfers, TRANSFER_FIELDS, new_rows)
            rows.extend(new_rows)
            log(f"  sweep done: {sweep.end.delivered}/{len(sweep.variants)} delivered in {sweep.end.total_ms} ms")
    finally:
        edge.close()
        bridge.close()
        if rows:
            write_csv(output / "metrics.csv", METRIC_FIELDS, summarize(rows))
        if local_rows:
            write_csv(output / "local_metrics.csv", LOCAL_METRIC_FIELDS, summarize_local(local_rows))
        if rows:
            (output / "run.json").write_text(json.dumps({
                "edge_port": args.edge_port, "bridge_port": args.bridge_port, "input": str(input_dir),
                "limit_per_class": args.limit_per_class, "samples": len(samples),
                "cloud": not args.skip_cloud,
            }, indent=2) + "\n", encoding="utf-8")
    return output


def main(argv=None) -> None:
    run(parse_args(argv))


if __name__ == "__main__":
    main()
