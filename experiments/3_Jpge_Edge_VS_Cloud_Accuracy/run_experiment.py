"""Edge vs cloud accuracy on identical device frames.

Every holdout image is mapped once to the 224x224 big-endian RGB565 frame the
edge device produces (shared definition in ImageWoofTraining/frames.py).
- Edge: deployed int8 TFLite model on that frame (firmware bit-replication expansion).
- Cloud: predictions and JPEGs from an Experiment 2 run on those same frames.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for path in (ROOT / "ImageWoofTraining", ROOT / "experiments/legacy_Jpeg_Compression_VS_Accuracy_Edge_Model", ROOT / "experiments"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from frames import unpack_rgb565_be  # noqa: E402
from edge_frames import FRAME_SIZE, make_frame, receiver_rgb  # noqa: E402
from experiment_settings import (DEFAULT_SETTINGS, add_output_arguments, class_names,
                                 discover_samples as discover_configured_samples, effective_settings,
                                 prepare_output, setting_path)  # noqa: E402
import edge_device  # noqa: E402
from image_metrics import add_fidelity  # noqa: E402
from experiment_metrics import FRAGMENT_PAYLOAD, summarize, wilson_interval  # noqa: E402

OUTPUT_BASE = HERE / "experiments"
DEFAULTS = effective_settings(DEFAULT_SETTINGS)
DEFAULT_INPUT = setting_path(DEFAULTS["dataset"])
DEFAULT_MODEL = setting_path(DEFAULTS["edge"]["model"])
DEFAULT_CONFIG = setting_path(DEFAULTS["edge"]["config"])
IMAGEWOOF_CLASSES = tuple((item.get("imagenet_index"), item["folder"], item["name"]) for item in DEFAULTS["classes"])
BREEDS = class_names(DEFAULTS)


def discover_samples(directory: Path, settings: dict | None = None) -> list[tuple[Path, str]]:
    return discover_configured_samples(directory, settings or effective_settings(DEFAULT_SETTINGS))


def decode_jpeg(data: bytes) -> np.ndarray:
    with Image.open(io.BytesIO(data)) as image:
        array = np.asarray(image.convert("RGB"), dtype=np.uint8)
    if array.shape != (FRAME_SIZE, FRAME_SIZE, 3):
        raise ValueError(f"Unexpected decoded JPEG shape {array.shape}")
    return array


class EdgeModel:
    def __init__(self, model_path: Path, config_path: Path, threads: int, names: list[str] | None = None):
        from batch_classify import ImageWoofInterpreter

        self.interpreter = ImageWoofInterpreter(model_path, config_path, threads)
        self.names = BREEDS if names is None else names
        if self.interpreter.class_names != self.names:
            raise ValueError("Edge model class order differs from settings")
        if (self.interpreter.width, self.interpreter.height) != (FRAME_SIZE, FRAME_SIZE):
            raise ValueError("Edge model input must be the 224x224 device frame")

    def predict(self, frame: bytes) -> tuple[str, list[float]]:
        rgb = unpack_rgb565_be(frame, FRAME_SIZE, FRAME_SIZE)
        ranked = self.interpreter.predict(Image.fromarray(rgb))
        scores = {item["breed"]: item["score"] for item in ranked}
        return ranked[0]["breed"], [scores[name] for name in self.names]


@dataclass(frozen=True)
class EdgeModelSpec:
    name: str
    slug: str
    model_path: Path
    config_path: Path


class DeviceEdgeModel:
    """Edge model that runs on a usb_infer board: the frame is uploaded over USB, inference happens on the ESP32-S3."""

    def __init__(self, device: "edge_device.EdgeDevice", info: "edge_device.DeviceInfo", names: list[str]):
        self.device = device
        self.info = info
        self.names = names
        self.timings: list[tuple[int, int]] = []
        self.logits: list[list[float]] = []

    @classmethod
    def connect(cls, port: str, spec: EdgeModelSpec, prompt=input, names: list[str] | None = None) -> "DeviceEdgeModel":
        """Open the board and make sure it holds `spec.model_path`; otherwise wait for the user to flash it."""
        import serial

        names = BREEDS if names is None else names
        if len(names) != edge_device.NUM_CLASSES:
            raise ValueError(f"usb_infer firmware currently requires {edge_device.NUM_CLASSES} classes")
        model_names = json.loads(spec.config_path.read_text(encoding="utf-8")).get("class_names")
        if model_names != names:
            raise ValueError("Edge model class order differs from settings")
        size, crc = edge_device.model_identity(spec.model_path)
        while True:
            try:
                device = edge_device.EdgeDevice(port)
                info = device.info()
            except (serial.SerialException, edge_device.EdgeDeviceError) as error:
                prompt(f"Cannot reach the usb_infer board on {port}: {error}\nFix the connection, then press Enter to retry...")
                continue
            if info.frame_bytes != edge_device.FRAME_BYTES or info.num_classes != len(names):
                device.close()
                raise ValueError(f"Board reports frame {info.frame_bytes} B / {info.num_classes} classes; expected {edge_device.FRAME_BYTES} B / {len(names)}")
            if not info.features & edge_device.FEATURE_LOGITS:
                device.close()
                raise edge_device.EdgeDeviceError(
                    "The board firmware does not support logits; rebuild and flash the current usb_infer firmware")
            if (info.model_bytes, info.model_crc32) == (size, crc):
                return cls(device, info, names)
            device.close()
            prompt(
                f"The board holds a different model ({info.model_bytes} B, crc32 {info.model_crc32:08x}) "
                f"than {spec.name} ({size} B, crc32 {crc:08x}).\n"
                f"Flash it: idf.py -DUSB_INFER_MODEL={spec.model_path.resolve()} build flash "
                "(in firmware/edge/apps/usb_infer), then press Enter..."
            )

    def predict(self, frame: bytes) -> tuple[str, list[float]]:
        result = self.device.infer(frame, include_logits=True)
        if result.top_class >= len(self.names):
            raise edge_device.EdgeDeviceError(f"Device returned class index {result.top_class}")
        if result.logits is None or not np.isfinite(result.logits).all() or not np.isfinite(result.scores).all():
            raise edge_device.EdgeDeviceError("Device returned missing or non-finite logits or probabilities")
        self.timings.append((result.preprocess_us, result.invoke_us))
        self.logits.append(list(result.logits))
        return self.names[result.top_class], list(result.scores)

    def close(self) -> None:
        self.device.close()


def records_for(samples, predictions, sizes, names: list[str] | None = None) -> list[dict]:
    names = BREEDS if names is None else names
    if len(samples) != len(predictions) or len(samples) != len(sizes):
        raise ValueError("Prediction and size counts must match the dataset")
    if any(prediction not in names or len(scores) != len(names) for prediction, scores in predictions):
        raise ValueError("Predictions must match the configured classes")
    return [
        {
            "image": str(path), "true_label": label, "prediction": prediction,
            "scores": dict(zip(names, scores)), "size_bytes": size,
        }
        for (path, label), (prediction, scores), size in zip(samples, predictions, sizes)
    ]


def positive_integer(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Must be at least 1")
    return number


def serial_port(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("Device port must not be empty")
    return value.strip()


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
    backend = parser.add_mutually_exclusive_group(required=True)
    backend.add_argument(
        "--edge-device", metavar="PORT", type=serial_port,
        help="Run on the usb_infer board using its protocol port (CDC 1, not the console/log port)",
    )
    backend.add_argument("--desktop-emulation", action="store_true",
                         help="Explicitly opt in to desktop TFLite emulation instead of the device")
    parser.add_argument("--threads", type=positive_integer, default=4, help="TFLite threads for the desktop emulation")


def resolve_edge_models(parser: argparse.ArgumentParser, args: argparse.Namespace, settings: dict) -> list[EdgeModelSpec]:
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
            EdgeModelSpec(
                spec.name, spec.slug, spec.model_path,
                edge_configs.get(spec.name, spec.config_path if (spec.model_path.parent / "export_config.json").is_file()
                                 else setting_path(settings["edge"]["config"])),
            )
            for spec in edge_models
        ]
        slugs = [spec.slug for spec in edge_models]
        if len(slugs) != len(set(slugs)):
            parser.error("Edge model names must be unique after normalization")
    else:
        if args.edge_config:
            parser.error("--edge-config requires --edge-model")
        model_path = args.model or setting_path(settings["edge"]["model"])
        config_path = args.config or setting_path(settings["edge"]["config"])
        edge_models = [EdgeModelSpec("edge", "edge", model_path, config_path)]
    ensure_edge_model_files(edge_models)
    return edge_models


@dataclass
class EdgeRun:
    predictions: list[tuple[str, list[float]]]
    metadata: dict
    timings_us: list[tuple[int, int]] | None  # per-image (preprocess, invoke) when run on a board
    logits: list[list[float]] | None = None


def run_edge_model(spec: EdgeModelSpec, frames: list[bytes], device_port: str | None, threads: int,
                   names: list[str] | None = None) -> EdgeRun:
    """Classify every frame with one edge model, on a usb_infer board if `device_port` is given."""
    on_device = device_port is not None
    print(f"Edge model {spec.name} on RAW frames ({'on device' if on_device else 'desktop emulation'})...", flush=True)
    edge = (DeviceEdgeModel.connect(device_port, spec, names=names) if on_device else
            EdgeModel(spec.model_path, spec.config_path, threads, names))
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
        score_format="softmax probabilities", logits_format="dequantized model output",
        frame_hash="SHA-256 of the uploaded RGB565 frame",
        mean_preprocess_ms=float(np.mean([t[0] for t in timings])) / 1000,
        mean_invoke_ms=float(np.mean([t[1] for t in timings])) / 1000,
    )
    edge.close()
    return EdgeRun(predictions, metadata, timings, list(edge.logits))


def annotate_edge_run(run: EdgeRun, records: list[dict], metric: dict,
                      frames: list[bytes], names: list[str]) -> None:
    """Add the backend and, for a board, the per-image latency to an edge variant's records and metric row."""
    if run.timings_us is None:
        metric["Backend"] = "desktop_emulation"
        return
    if run.logits is None or len(records) != len(run.timings_us) or len(records) != len(run.logits) or len(records) != len(frames):
        raise ValueError("Device result, logit, timing, and frame counts must match")
    for record, (preprocess_us, invoke_us), logits, frame in zip(records, run.timings_us, run.logits, frames):
        if len(logits) != len(names):
            raise ValueError("Device logits must match the configured classes")
        record["device_preprocess_us"], record["device_invoke_us"] = preprocess_us, invoke_us
        record["logits"] = dict(zip(names, logits))
        record["probabilities"] = dict(record["scores"])
        record["frame_sha256"] = hashlib.sha256(frame).hexdigest()
    metric["Backend"] = "device"
    metric["MeanPreprocessMs"] = run.metadata["mean_preprocess_ms"]
    metric["MeanInvokeMs"] = run.metadata["mean_invoke_ms"]


def load_predictions(path: Path, expected_paths: list[Path], labels: list[str], names: list[str],
                     verify_images: bool, result_digest: str) -> tuple[list[tuple[str, list[float]]], list[str]]:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != result_digest:
        raise ValueError(f"Experiment 2 predictions have changed: {path}")
    records = json.loads(data)
    by_path = {}
    for record in records:
        image_path = Path(record["image"])
        if verify_images:
            if image_path.parent.parent.parent.name != "compressed" or image_path.parent.parent.name != path.stem:
                raise ValueError(f"Unexpected compressed image path in {path}: {image_path}")
            image_path = path.parent.parent / "compressed" / image_path.parent.parent.name / image_path.parent.name / image_path.name
        image_path = image_path.resolve()
        if image_path in by_path:
            raise ValueError(f"Duplicate prediction for {image_path} in {path}")
        by_path[image_path] = record
    predictions = []
    digests = []
    for image_path, label in zip(expected_paths, labels):
        image_path = image_path.resolve()
        record = by_path.get(image_path)
        if record is None or record["true_label"] != label:
            raise ValueError(f"Missing or mismatched prediction for {image_path} in {path}")
        if verify_images and hashlib.sha256(image_path.read_bytes()).hexdigest() != record.get("image_sha256"):
            raise ValueError(f"JPEG differs from the classified image: {image_path}")
        scores = {item["label"]: item["probability"] for item in record["top_predictions"]}
        if set(scores) != set(names) or len(record["top_predictions"]) != len(names):
            raise ValueError(f"Prediction classes do not match settings for {image_path}")
        values = [scores[name] for name in names]
        if (not np.isfinite(values).all() or any(value < 0 or value > 1 for value in values)
                or not np.isclose(sum(values), 1.0, atol=1e-4)
                or record["prediction"] != names[int(np.argmax(values))]):
            raise ValueError(f"Invalid prediction scores for {image_path}")
        predictions.append((record["prediction"], values))
        digests.append(record["image_sha256"])
    return predictions, digests


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path)
    add_output_arguments(parser)
    add_edge_arguments(parser)
    parser.add_argument("--experiment2", "--experiment1", dest="experiment2", type=Path, required=True,
                        help="Completed Experiment 2 run directory (--experiment1 is a legacy alias)")
    parser.add_argument("--qualities", type=int, nargs="+", help="Subset of qualities from Experiment 2")
    parser.add_argument("--limit-per-class", type=positive_integer)
    parser.add_argument("--keep-jpeg", action="store_true", help="Copy selected Experiment 2 JPEGs under output/jpeg")
    args = parser.parse_args()
    if args.qualities and any(quality < 2 or quality > 100 for quality in args.qualities):
        parser.error("JPEG qualities must be between 2 and 100 (firmware limit)")
    source = args.experiment2.resolve()
    metadata = json.loads((source / "metadata.json").read_text(encoding="utf-8"))
    if metadata.get("pipeline") != "rgb565_jpge_v1" or metadata.get("complete") is not True:
        raise ValueError(f"Not a completed device-frame Experiment 2 run: {source}")
    source_settings = effective_settings(source / "settings.json")
    settings = effective_settings(args.settings)
    if any(settings[key] != source_settings[key] for key in ("classes", "cloud")):
        raise ValueError("Experiment 2 and Experiment 3 class and cloud settings must match")
    names = class_names(settings)
    args.input = (args.input or Path(metadata["dataset"])).resolve()
    if args.input != Path(metadata["dataset"]).resolve():
        raise ValueError("--input must match the dataset used by Experiment 2")
    qualities = sorted(set(args.qualities if args.qualities is not None else metadata["qualities"]), reverse=True)
    if not set(qualities).issubset(metadata["qualities"]):
        raise ValueError("Requested qualities are not present in the Experiment 2 run")
    manifest_data = (source / "frames.json").read_bytes()
    if hashlib.sha256(manifest_data).hexdigest() != metadata["frames_sha256"]:
        raise ValueError("Experiment 2 frame manifest has changed")
    manifest = json.loads(manifest_data)
    if len(manifest) != metadata["images"]:
        raise ValueError("Experiment 2 frame count does not match its metadata")
    discovered = dict(discover_samples(args.input, settings))
    entries = []
    seen = set()
    counts = Counter()
    for item in manifest:
        path = Path(item["image"]).resolve()
        if path in seen or discovered.get(path) != item["label"]:
            raise ValueError(f"Duplicate, missing or mismatched Experiment 2 sample: {path}")
        seen.add(path)
        if args.limit_per_class is None or counts[item["label"]] < args.limit_per_class:
            entries.append(item)
            counts[item["label"]] += 1
    if not entries:
        raise ValueError("Experiment 2 contains no selected frames")
    samples = [(Path(item["image"]).resolve(), item["label"]) for item in entries]
    frames = [make_frame(path) for path, _ in samples]
    for (path, _), frame, item in zip(samples, frames, entries):
        if hashlib.sha256(frame).hexdigest() != item["frame_sha256"]:
            raise ValueError(f"Frame differs from Experiment 2: {path}")
    labels = [label for _, label in samples]
    raw_predictions, _ = load_predictions(source / "results" / "original.json",
                                          [path for path, _ in samples], labels, names, False,
                                          metadata["results_sha256"]["original"])
    jpeg_paths = {
        q: [source / "compressed" / f"quality_{q}" / path.relative_to(args.input).with_suffix(".jpg")
            for path, _ in samples]
        for q in qualities
    }
    jpeg_results = {
        q: load_predictions(source / "results" / f"quality_{q}.json", jpeg_paths[q], labels, names, True,
                            metadata["results_sha256"][f"quality_{q}"])
        for q in qualities
    }
    edge_models = resolve_edge_models(parser, args, settings)
    if args.edge_device and len(names) != edge_device.NUM_CLASSES:
        raise ValueError(f"usb_infer firmware currently requires {edge_device.NUM_CLASSES} classes")
    for spec in edge_models:
        if json.loads(spec.config_path.read_text(encoding="utf-8")).get("class_names") != names:
            raise ValueError(f"{spec.config_path}: edge model class order differs from settings")
    if args.output is not None and (args.output.resolve() == source or source in args.output.resolve().parents):
        raise ValueError("Experiment 3 output must not be inside the Experiment 2 run")
    args.output = prepare_output(args, OUTPUT_BASE)
    results_dir = args.output / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    print(f"Building {len(samples)} device frames ({FRAME_SIZE}x{FRAME_SIZE} RGB565)", flush=True)
    raw_sizes = [len(frame) for frame in frames]

    metrics = []
    edge_metadata = []
    for spec in edge_models:
        run = run_edge_model(spec, frames, args.edge_device, args.threads, names)
        variant = "edge_raw" if spec.slug == "edge" else f"edge_{spec.slug}_raw"
        edge_records = records_for(samples, run.predictions, raw_sizes, names)
        metric = summarize(variant, spec.name, None, edge_records)
        annotate_edge_run(run, edge_records, metric, frames, names)
        (results_dir / f"{variant}.json").write_text(json.dumps(edge_records, indent=1), encoding="utf-8")
        metrics.append(metric)
        edge_metadata.append(run.metadata)

    print("Reading Experiment 2 RAW-frame predictions...", flush=True)
    references = [receiver_rgb(frame) for frame in frames]
    cloud_raw = records_for(samples, raw_predictions, raw_sizes, names)
    variants = [("cloud_raw", "cloud", None, cloud_raw)]
    fidelity = {}

    for quality in qualities:
        print(f"Reading Experiment 2 JPEG quality {quality}...", flush=True)
        encoded = [path.read_bytes() for path in jpeg_paths[quality]]
        predictions, digests = jpeg_results[quality]
        for path, data, digest in zip(jpeg_paths[quality], encoded, digests):
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"JPEG differs from the classified image: {path}")
        if args.keep_jpeg:
            for (path, _), data in zip(samples, encoded):
                destination = args.output / "jpeg" / f"quality_{quality}" / path.parent.name / (path.stem + ".jpg")
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
        decoded = [decode_jpeg(data) for data in encoded]
        records = records_for(samples, predictions, [len(d) for d in encoded], names)
        fidelity[f"cloud_q{quality}"] = add_fidelity(records, references, decoded)
        variants.append((f"cloud_q{quality}", "cloud", quality, records))

    for name, model, quality, records in variants:
        (results_dir / f"{name}.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
        metric = summarize(name, model, quality, records)
        if quality is not None:
            metric["MeanBpp"] = metric["MeanBytes"] * 8 / (FRAME_SIZE * FRAME_SIZE)
            metric.update(fidelity[name])
        metrics.append(metric)
        print(f"  {name}: accuracy {metric['Accuracy']:.4f}, mean bytes {metric['MeanBytes']:.0f}", flush=True)

    with (args.output / "metrics.csv").open("w", newline="", encoding="utf-8") as handle:
        fieldnames = list(dict.fromkeys(key for metric in metrics for key in metric))
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(metrics)

    output_metadata = {
        "dataset": str(args.input.resolve()), "images": len(samples), "qualities": qualities,
        "experiment2": str(source), "experiment1": str(source),
        "frame": {
            "definition": "aspect-preserving bilinear cover resize + centre crop (ImageWoofTraining/frames.py)",
            "width": FRAME_SIZE, "height": FRAME_SIZE, "format": "RGB565 big-endian", "raw_bytes": FRAME_SIZE * FRAME_SIZE * 2,
        },
        "edge_models": edge_metadata,
        "edge_input_expansion": "RGB565 bit replication (firmware image_preprocess.cpp)",
        "cloud": {
            **metadata["cloud"],
            "raw_expansion": "value * 255 // max (laptop/src/processor.py)",
            "jpeg_encoder": metadata["jpeg_encoder"],
            "jpeg_decoder": metadata["jpeg_decoder"],
            "fidelity_decoder": f"Pillow {Image.__version__}",
            "jpge_source_digest": metadata["jpge_source_digest"],
        },
        "fragment_payload_bytes": FRAGMENT_PAYLOAD,
    }
    (args.output / "metadata.json").write_text(json.dumps(output_metadata, indent=2), encoding="utf-8")

    print(f"Experiment complete: {args.output.resolve()}")


if __name__ == "__main__":
    main()
