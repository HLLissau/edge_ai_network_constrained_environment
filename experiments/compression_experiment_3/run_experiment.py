"""Edge vs cloud accuracy on identical device frames.

Every holdout image is mapped once to the 224x224 big-endian RGB565 frame the
edge device produces (shared definition in ImageWoofTraining/frames.py).
- Edge: deployed int8 TFLite model on that frame (firmware bit-replication expansion).
- Cloud: ImageNet ResNet-50 on the frame after the device path: RAW RGB565 as
  decoded by the laptop receiver, or JPEG encoded by the firmware's jpge encoder.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for path in (ROOT / "ImageWoofTraining", ROOT / "experiments/imagewoof_resnet50", ROOT / "experiments/compression_experiment_2"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from frames import model_frame, pack_rgb565_be, unpack_rgb565_be  # noqa: E402
from classify import IMAGEWOOF_CLASSES  # noqa: E402
import jpge_codec  # noqa: E402
import edge_device  # noqa: E402

FRAME_SIZE = 224
FRAGMENT_PAYLOAD = 244  # image bytes per LoRa fragment in the image-transfer protocol
QUALITIES = [100, 95, 90, 80, 70, 60, 50, 40, 30, 20, 15, 10, 9, 8, 7, 6, 5, 4, 3, 2]
DEFAULT_INPUT = ROOT / "data/imagewoof2-320/val"
DEFAULT_OUTPUT = HERE / "experiments/matched_frames"
DEFAULT_MODEL = ROOT / "ImageWoofTraining/gen/imagewoof_model.tflite"
DEFAULT_CONFIG = ROOT / "ImageWoofTraining/gen/export_config.json"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
SYNSET_TO_BREED = {synset: breed for _, synset, breed in IMAGEWOOF_CLASSES}
BREEDS = [breed for _, _, breed in IMAGEWOOF_CLASSES]


def discover_samples(directory: Path) -> list[tuple[Path, str]]:
    samples = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
            label = SYNSET_TO_BREED.get(path.parent.name, path.parent.name)
            if label not in BREEDS:
                raise ValueError(f"Unknown class folder for {path}")
            samples.append((path, label))
    if not samples:
        raise ValueError(f"No labelled images found in {directory}")
    return samples


def make_frame(path: Path) -> bytes:
    with Image.open(path) as image:
        return pack_rgb565_be(np.asarray(model_frame(image, FRAME_SIZE, FRAME_SIZE), dtype=np.uint8))


def receiver_rgb(frame: bytes) -> np.ndarray:
    """Vectorised laptop receiver conversion (laptop/src/processor.py: value * 255 // max)."""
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


class EdgeModel:
    def __init__(self, model_path: Path, config_path: Path, threads: int):
        from batch_classify import ImageWoofInterpreter

        self.interpreter = ImageWoofInterpreter(model_path, config_path, threads)
        if self.interpreter.class_names != BREEDS:
            raise ValueError("Edge model class order differs from the ImageNet class mapping")
        if (self.interpreter.width, self.interpreter.height) != (FRAME_SIZE, FRAME_SIZE):
            raise ValueError("Edge model input must be the 224x224 device frame")

    def predict(self, frame: bytes) -> tuple[str, list[float]]:
        rgb = unpack_rgb565_be(frame, FRAME_SIZE, FRAME_SIZE)
        ranked = self.interpreter.predict(Image.fromarray(rgb))
        scores = {item["breed"]: item["score"] for item in ranked}
        return ranked[0]["breed"], [scores[breed] for breed in BREEDS]


@dataclass(frozen=True)
class EdgeModelSpec:
    name: str
    slug: str
    model_path: Path
    config_path: Path


class DeviceEdgeModel:
    """Edge model that runs on a usb_infer board: the frame is uploaded over USB, inference happens on the ESP32-S3."""

    def __init__(self, device: "edge_device.EdgeDevice", info: "edge_device.DeviceInfo"):
        self.device = device
        self.info = info
        self.timings: list[tuple[int, int]] = []

    @classmethod
    def connect(cls, port: str, spec: EdgeModelSpec, prompt=input) -> "DeviceEdgeModel":
        """Open the board and make sure it holds `spec.model_path`; otherwise wait for the user to flash it."""
        import serial

        class_names = json.loads(spec.config_path.read_text(encoding="utf-8")).get("class_names")
        if class_names != BREEDS:
            raise ValueError("Edge model class order differs from the ImageNet class mapping")
        size, crc = edge_device.model_identity(spec.model_path)
        while True:
            try:
                device = edge_device.EdgeDevice(port)
                info = device.info()
            except (serial.SerialException, edge_device.EdgeDeviceError) as error:
                prompt(f"Cannot reach the usb_infer board on {port}: {error}\nFix the connection, then press Enter to retry...")
                continue
            if info.frame_bytes != edge_device.FRAME_BYTES or info.num_classes != len(BREEDS):
                device.close()
                raise ValueError(f"Board reports frame {info.frame_bytes} B / {info.num_classes} classes; expected {edge_device.FRAME_BYTES} B / {len(BREEDS)}")
            if (info.model_bytes, info.model_crc32) == (size, crc):
                return cls(device, info)
            device.close()
            prompt(
                f"The board holds a different model ({info.model_bytes} B, crc32 {info.model_crc32:08x}) "
                f"than {spec.name} ({size} B, crc32 {crc:08x}).\n"
                f"Flash it: idf.py -DUSB_INFER_MODEL={spec.model_path.resolve()} build flash "
                "(in firmware/edge/apps/usb_infer), then press Enter..."
            )

    def predict(self, frame: bytes) -> tuple[str, list[float]]:
        result = self.device.infer(frame)
        if result.top_class >= len(BREEDS):
            raise edge_device.EdgeDeviceError(f"Device returned class index {result.top_class}")
        self.timings.append((result.preprocess_us, result.invoke_us))
        return BREEDS[result.top_class], list(result.scores)

    def close(self) -> None:
        self.device.close()


class CloudModel:
    def __init__(self, batch_size: int):
        import tensorflow as tf

        self.tf = tf
        self.model = tf.keras.applications.ResNet50(weights="imagenet")
        self.indices = [index for index, _, _ in IMAGEWOOF_CLASSES]
        self.batch_size = batch_size

    def predict(self, images) -> list[tuple[str, list[float]]]:
        """Classify an iterable of 224x224 RGB uint8 arrays, consumed batch by batch."""
        results, batch = [], []
        for image in images:
            batch.append(image)
            if len(batch) == self.batch_size:
                results.extend(self._predict_batch(batch))
                batch = []
        if batch:
            results.extend(self._predict_batch(batch))
        return results

    def _predict_batch(self, images: list[np.ndarray]) -> list[tuple[str, list[float]]]:
        batch = self.tf.keras.applications.resnet50.preprocess_input(np.stack(images).astype(np.float32))
        selected = self.model.predict(batch, verbose=0)[:, self.indices]
        totals = selected.sum(axis=1, keepdims=True)
        if np.any(totals <= 0.0):
            raise RuntimeError("ResNet-50 returned zero probability for all ImageWoof classes")
        return [(BREEDS[int(np.argmax(row))], [float(value) for value in row]) for row in selected / totals]


def wilson_interval(correct: int, total: int, z: float = 1.959964) -> tuple[float, float]:
    if total == 0:
        return math.nan, math.nan
    p = correct / total
    centre = (p + z * z / (2 * total)) / (1 + z * z / total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return centre - margin, centre + margin


def mcnemar_exact(only_a: int, only_b: int) -> float:
    from scipy.stats import binomtest

    total = only_a + only_b
    return 1.0 if total == 0 else float(binomtest(min(only_a, only_b), total, 0.5).pvalue)


def summarize(
    name: str,
    model: str,
    quality,
    records: list[dict],
    edge_predictions: dict[str, list[str]],
) -> dict:
    total = len(records)
    correct_flags = [record["prediction"] == record["true_label"] for record in records]
    counts = Counter(record["true_label"] for record in records)
    hits = Counter(record["true_label"] for record, ok in zip(records, correct_flags) if ok)
    per_class = [hits[label] / count for label, count in counts.items()]
    sizes = np.array([record["size_bytes"] for record in records], dtype=np.float64)
    subset = [ok for record, ok in zip(records, correct_flags) if "ILSVRC2012_val" in Path(record["image"]).name]
    low, high = wilson_interval(sum(correct_flags), total)
    metric = {
        "Variant": name, "Model": model, "Quality": "" if quality is None else quality,
        "Images": total, "Accuracy": sum(correct_flags) / total,
        "AccuracyCI95Low": low, "AccuracyCI95High": high,
        "MeanClassAccuracy": sum(per_class) / len(per_class),
        "WorstClassAccuracy": min(per_class), "BestClassAccuracy": max(per_class),
        "MeanBytes": float(sizes.mean()), "MedianBytes": float(np.median(sizes)),
        "MinBytes": int(sizes.min()), "MaxBytes": int(sizes.max()),
        "MeanFragments": float(np.mean(np.ceil(sizes / FRAGMENT_PAYLOAD))),
        "IlsvrcValImages": len(subset),
        "IlsvrcValAccuracy": (sum(subset) / len(subset)) if subset else math.nan,
    }
    for edge_name, predictions in edge_predictions.items():
        if len(predictions) != total:
            raise ValueError(f"Edge predictions for {edge_name} do not match the cloud result count")
        edge_flags = [prediction == record["true_label"] for record, prediction in zip(records, predictions)]
        only_cloud = sum(cloud and not edge for cloud, edge in zip(correct_flags, edge_flags))
        only_edge = sum(edge and not cloud for cloud, edge in zip(correct_flags, edge_flags))
        metric[f"OnlyCloudCorrectVs_{edge_name}"] = only_cloud
        metric[f"OnlyEdgeCorrectVs_{edge_name}"] = only_edge
        metric[f"McNemarPValueVs_{edge_name}"] = mcnemar_exact(only_cloud, only_edge)
    return metric


def records_for(samples, predictions, sizes) -> list[dict]:
    return [
        {
            "image": str(path), "true_label": label, "prediction": prediction,
            "scores": dict(zip(BREEDS, scores)), "size_bytes": size,
        }
        for (path, label), (prediction, scores), size in zip(samples, predictions, sizes)
    ]


def positive_integer(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Must be at least 1")
    return number


def named_path(value: str) -> tuple[str, Path]:
    name, separator, path = value.partition("=")
    if not separator or not name or not path:
        raise argparse.ArgumentTypeError("Values must use name=path")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        raise argparse.ArgumentTypeError("Names may contain only letters, numbers, '.', '_' and '-'")
    return name, Path(path)


def edge_model_spec(value: str, fallback_config: Path = DEFAULT_CONFIG) -> EdgeModelSpec:
    name, model_path = named_path(value)
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_").lower()
    config = model_path.parent / "export_config.json"
    if not config.is_file():
        config = fallback_config
    return EdgeModelSpec(name, slug, model_path, config)


def ensure_edge_model_files(edge_models: list[EdgeModelSpec]) -> None:
    missing = []
    for spec in edge_models:
        for label, path in (("model", spec.model_path), ("config", spec.config_path)):
            if not path.exists():
                missing.append((label, path))
    if not missing:
        return
    missing_text = "\n".join(f" - {label}: {path}" for label, path in missing)
    raise FileNotFoundError(
        "Missing edge model artifacts required by Experiment 3. "
        "Train/export the ImageWoof model first, then rerun this script.\n"
        f"{missing_text}\n"
        "Typical export step: cd ImageWoofTraining && python main.py && python export_tflite.py"
    )


def add_edge_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--model", type=Path, help="Single edge model (legacy; use --edge-model for named models)")
    parser.add_argument("--config", type=Path, help="Export config for --model")
    parser.add_argument(
        "--edge-model", action="append", default=[], metavar="NAME=PATH",
        type=edge_model_spec, help="Evaluate a named edge model; repeat to compare multiple models",
    )
    parser.add_argument(
        "--edge-config", action="append", default=[], metavar="NAME=PATH",
        type=named_path, help="Override the export config for a named --edge-model",
    )
    parser.add_argument(
        "--edge-device", metavar="PORT",
        help="Run the edge model on a usb_infer board (firmware/edge/apps/usb_infer) via this serial port "
             "(its protocol port, CDC 1, not the console/log port) instead of the desktop TFLite emulation",
    )
    parser.add_argument("--threads", type=positive_integer, default=4, help="TFLite threads for the desktop emulation")


def resolve_edge_models(parser: argparse.ArgumentParser, args: argparse.Namespace) -> list[EdgeModelSpec]:
    if args.edge_model and (args.model is not None or args.config is not None):
        parser.error("--edge-model cannot be combined with --model or --config")
    if args.edge_model:
        edge_models = args.edge_model
        edge_configs = dict(args.edge_config)
        if len(edge_configs) != len(args.edge_config):
            parser.error("Each edge model can have at most one --edge-config")
        names = {spec.name for spec in edge_models}
        if set(edge_configs) - names:
            parser.error("--edge-config names must match a --edge-model name")
        edge_models = [
            EdgeModelSpec(spec.name, spec.slug, spec.model_path, edge_configs.get(spec.name, spec.config_path))
            for spec in edge_models
        ]
        slugs = [spec.slug for spec in edge_models]
        if len(slugs) != len(set(slugs)):
            parser.error("Edge model names must be unique after normalization")
    else:
        if args.edge_config:
            parser.error("--edge-config requires --edge-model")
        model_path = args.model or DEFAULT_MODEL
        config_path = args.config or DEFAULT_CONFIG
        edge_models = [EdgeModelSpec("edge", "edge", model_path, config_path)]
    ensure_edge_model_files(edge_models)
    return edge_models


@dataclass
class EdgeRun:
    predictions: list[tuple[str, list[float]]]
    metadata: dict
    timings_us: list[tuple[int, int]] | None  # per-image (preprocess, invoke) when run on a board


def run_edge_model(spec: EdgeModelSpec, frames: list[bytes], device_port: str | None, threads: int) -> EdgeRun:
    """Classify every frame with one edge model, on a usb_infer board if `device_port` is given."""
    on_device = device_port is not None
    print(f"Edge model {spec.name} on RAW frames ({'on device' if on_device else 'desktop emulation'})...", flush=True)
    edge = DeviceEdgeModel.connect(device_port, spec) if on_device else EdgeModel(spec.model_path, spec.config_path, threads)
    predictions = []
    for index, frame in enumerate(frames, 1):
        predictions.append(edge.predict(frame))
        if index % 25 == 0 or index == len(frames):
            print(f"  {index}/{len(frames)}", flush=True)
    metadata = {
        "name": spec.name,
        "model": str(spec.model_path.resolve()),
        "model_sha256": hashlib.sha256(spec.model_path.read_bytes()).hexdigest(),
        "config": str(spec.config_path.resolve()),
        "trained_with_rgb565": json.loads(spec.config_path.read_text(encoding="utf-8")).get("rgb565"),
    }
    if not on_device:
        metadata.update(backend="desktop TFLite emulation", input_shape=edge.interpreter.input["shape"].tolist())
        return EdgeRun(predictions, metadata, None)
    timings = list(edge.timings)
    metadata.update(
        backend="usb_infer board", port=device_port, board_model_bytes=edge.info.model_bytes,
        board_model_crc32=f"{edge.info.model_crc32:08x}",
        mean_preprocess_ms=float(np.mean([t[0] for t in timings])) / 1000,
        mean_invoke_ms=float(np.mean([t[1] for t in timings])) / 1000,
    )
    edge.close()
    return EdgeRun(predictions, metadata, timings)


def annotate_edge_run(run: EdgeRun, records: list[dict], metric: dict) -> None:
    """Add the backend and, for a board, the per-image latency to an edge variant's records and metric row."""
    if run.timings_us is None:
        metric["Backend"] = "desktop_emulation"
        return
    for record, (preprocess_us, invoke_us) in zip(records, run.timings_us):
        record["device_preprocess_us"], record["device_invoke_us"] = preprocess_us, invoke_us
    metric["Backend"] = "device"
    metric["MeanPreprocessMs"] = run.metadata["mean_preprocess_ms"]
    metric["MeanInvokeMs"] = run.metadata["mean_invoke_ms"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    add_edge_arguments(parser)
    parser.add_argument("--qualities", type=int, nargs="+", default=QUALITIES)
    parser.add_argument("--limit-per-class", type=positive_integer)
    parser.add_argument("--batch-size", type=positive_integer, default=64)
    parser.add_argument("--keep-jpeg", action="store_true", help="Write every encoded JPEG under output/jpeg")
    args = parser.parse_args()
    if any(quality < 2 or quality > 100 for quality in args.qualities):
        parser.error("JPEG qualities must be between 2 and 100 (firmware limit)")
    edge_models = resolve_edge_models(parser, args)
    qualities = sorted(set(args.qualities), reverse=True)

    samples = discover_samples(args.input.resolve())
    if args.limit_per_class is not None:
        selected, counts = [], Counter()
        for path, label in samples:
            if counts[label] < args.limit_per_class:
                selected.append((path, label))
                counts[label] += 1
        samples = selected

    cloud = CloudModel(args.batch_size)
    results_dir = args.output / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    print(f"Building {len(samples)} device frames ({FRAME_SIZE}x{FRAME_SIZE} RGB565)", flush=True)
    frames = [make_frame(path) for path, _ in samples]
    raw_sizes = [len(frame) for frame in frames]

    metrics = []
    edge_predictions = {}
    edge_metadata = []
    for spec in edge_models:
        run = run_edge_model(spec, frames, args.edge_device, args.threads)
        edge_predictions[spec.slug] = [prediction for prediction, _ in run.predictions]
        variant = "edge_raw" if spec.slug == "edge" else f"edge_{spec.slug}_raw"
        edge_records = records_for(samples, run.predictions, raw_sizes)
        metric = summarize(variant, spec.name, None, edge_records, {})
        annotate_edge_run(run, edge_records, metric)
        (results_dir / f"{variant}.json").write_text(json.dumps(edge_records, indent=1), encoding="utf-8")
        metrics.append(metric)
        edge_metadata.append(run.metadata)

    print("Cloud model on RAW frames...", flush=True)
    cloud_raw = records_for(samples, cloud.predict(receiver_rgb(frame) for frame in frames), raw_sizes)
    variants = [("cloud_raw", "cloud", None, cloud_raw)]

    for quality in qualities:
        print(f"Cloud model on jpge quality {quality}...", flush=True)
        encoded = [jpge_codec.encode_rgb565_be(frame, FRAME_SIZE, FRAME_SIZE, quality) for frame in frames]
        if args.keep_jpeg:
            for (path, _), data in zip(samples, encoded):
                destination = args.output / "jpeg" / f"quality_{quality}" / path.parent.name / (path.stem + ".jpg")
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
        predictions = cloud.predict(decode_jpeg(data) for data in encoded)
        variants.append((f"cloud_q{quality}", "cloud", quality, records_for(samples, predictions, [len(d) for d in encoded])))

    for name, model, quality, records in variants:
        (results_dir / f"{name}.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
        metric = summarize(name, model, quality, records, edge_predictions)
        metrics.append(metric)
        print(f"  {name}: accuracy {metric['Accuracy']:.4f}, mean bytes {metric['MeanBytes']:.0f}", flush=True)

    with (args.output / "metrics.csv").open("w", newline="", encoding="utf-8") as handle:
        fieldnames = list(dict.fromkeys(key for metric in metrics for key in metric))
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(metrics)

    import tensorflow as tf

    metadata = {
        "dataset": str(args.input.resolve()), "images": len(samples), "qualities": qualities,
        "frame": {
            "definition": "aspect-preserving bilinear cover resize + centre crop (ImageWoofTraining/frames.py)",
            "width": FRAME_SIZE, "height": FRAME_SIZE, "format": "RGB565 big-endian", "raw_bytes": FRAME_SIZE * FRAME_SIZE * 2,
        },
        "edge_models": edge_metadata,
        "edge_input_expansion": "RGB565 bit replication (firmware image_preprocess.cpp)",
        "cloud": {
            "model": "Keras ResNet50 ImageNet weights, output restricted to the 10 ImageWoof classes",
            "raw_expansion": "value * 255 // max (laptop/src/processor.py)",
            "jpeg_encoder": "firmware jpge (esp32-camera to_jpg.cpp path), H2V2, RGB565 zero-fill expansion",
            "jpeg_decoder": f"Pillow {Image.__version__}",
            "jpge_source_digest": jpge_codec.source_digest(),
            "tensorflow": tf.__version__,
        },
        "fragment_payload_bytes": FRAGMENT_PAYLOAD,
    }
    (args.output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    from plot_results import plot_results

    plot_results(args.output)
    print(f"Experiment complete: {args.output.resolve()}")


if __name__ == "__main__":
    main()
