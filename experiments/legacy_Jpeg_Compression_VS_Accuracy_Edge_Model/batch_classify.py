"""Run the deployed ImageWoof TFLite CNN on laptop images."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments"))
from experiment_settings import DEFAULT_SETTINGS, class_names, discover_samples, effective_settings, setting_path  # noqa: E402

DEFAULTS = effective_settings(DEFAULT_SETTINGS)
DEFAULT_MODEL = setting_path(DEFAULTS["edge"]["model"])
DEFAULT_CONFIG = setting_path(DEFAULTS["edge"]["config"])
SYNSETS = tuple(item["folder"] for item in DEFAULTS["classes"])
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def discover_images(directory: Path, class_names: list[str]) -> list[tuple[Path, str]]:
    labels = dict(zip(SYNSETS, class_names))
    labels.update({name: name for name in class_names})
    samples = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
            if path.parent.name not in labels:
                raise ValueError(f"Unknown class folder for {path}")
            samples.append((path, labels[path.parent.name]))
    if not samples:
        raise ValueError(f"No labelled images found in {directory}")
    return samples


def prepare_image(image: Image.Image, width: int, height: int, rgb565: bool = False) -> np.ndarray:
    image = image.convert("RGB")
    scale = max(width / image.width, height / image.height)
    image = image.resize(
        (round(image.width * scale), round(image.height * scale)), Image.Resampling.BILINEAR
    )
    left = round((image.width - width) / 2)
    top = round((image.height - height) / 2)
    image = image.crop((left, top, left + width, top + height))
    array = np.asarray(image).copy()
    if rgb565:
        red = array[..., 0] >> 3
        green = array[..., 1] >> 2
        blue = array[..., 2] >> 3
        array[..., 0] = (red << 3) | (red >> 2)
        array[..., 1] = (green << 2) | (green >> 4)
        array[..., 2] = (blue << 3) | (blue >> 2)
    return array.astype(np.float32) / 255.0


def quantize(array: np.ndarray, detail: dict) -> np.ndarray:
    dtype = np.dtype(detail["dtype"])
    if np.issubdtype(dtype, np.floating):
        return array.astype(dtype)
    scale, zero_point = detail["quantization"]
    if scale <= 0:
        raise ValueError("Input tensor needs valid per-tensor quantization")
    values = array / scale + zero_point
    rounded = np.copysign(np.floor(np.abs(values) + 0.5), values)
    limits = np.iinfo(dtype)
    return np.clip(rounded, limits.min, limits.max).astype(dtype)


class ImageWoofInterpreter:
    def __init__(self, model_path: Path = DEFAULT_MODEL, config_path: Path = DEFAULT_CONFIG, threads: int = 2):
        import tensorflow as tf

        config = json.loads(config_path.read_text(encoding="utf-8"))
        self.class_names = config["class_names"]
        self.width = config["input_width"]
        self.height = config["input_height"]
        if not self.class_names or len(set(self.class_names)) != len(self.class_names):
            raise ValueError("Model class names must be non-empty and unique")
        self.interpreter = tf.lite.Interpreter(model_path=str(model_path), num_threads=threads)
        self.interpreter.allocate_tensors()
        inputs = self.interpreter.get_input_details()
        outputs = self.interpreter.get_output_details()
        if len(inputs) != 1 or len(outputs) != 1:
            raise ValueError("Expected one input tensor and one output tensor")
        self.input = inputs[0]
        self.output = outputs[0]
        shape = tuple(self.input["shape"])
        self.channels_first = shape == (1, 3, self.height, self.width)
        if not self.channels_first and shape != (1, self.height, self.width, 3):
            raise ValueError(f"Unexpected input shape: {shape}")
        if int(np.prod(self.output["shape"])) != len(self.class_names):
            raise ValueError("Output tensor does not match the class labels")

    def predict(self, image: Image.Image, rgb565: bool = False) -> list[dict]:
        array = prepare_image(image, self.width, self.height, rgb565)
        if self.channels_first:
            array = array.transpose(2, 0, 1)
        tensor = quantize(array[None, ...], self.input)
        self.interpreter.set_tensor(self.input["index"], tensor)
        self.interpreter.invoke()
        raw = self.interpreter.get_tensor(self.output["index"])
        scores = raw.astype(np.float32).reshape(-1)
        if np.issubdtype(raw.dtype, np.integer):
            scale, zero_point = self.output["quantization"]
            if scale <= 0:
                raise ValueError("Output tensor needs valid per-tensor quantization")
            scores = (scores - zero_point) * scale
        if not np.isfinite(scores).all():
            raise ValueError("Model produced non-finite output scores")
        return [
            {"breed": self.class_names[index], "score": float(scores[index])}
            for index in np.argsort(-scores, kind="stable")
        ]


def classify_samples(samples: list[tuple[Path, str]], model: ImageWoofInterpreter, rgb565: bool = False) -> list[dict]:
    results = []
    for path, label in samples:
        with Image.open(path) as image:
            predictions = model.predict(image, rgb565)
        results.append({
            "image": str(path), "true_label": label,
            "prediction": predictions[0]["breed"],
            "output_score": predictions[0]["score"], "top_predictions": predictions,
        })
        if len(results) % 100 == 0:
            print(f"  Processed {len(results)}/{len(samples)} images", flush=True)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--rgb565", action="store_true")
    args = parser.parse_args()
    settings = effective_settings(args.settings)
    model = ImageWoofInterpreter(args.model or setting_path(settings["edge"]["model"]),
                                 args.config or setting_path(settings["edge"]["config"]), args.threads)
    if model.class_names != class_names(settings):
        raise ValueError("Edge model class order differs from settings")
    dataset = args.input or setting_path(settings["dataset"])
    results = classify_samples(discover_samples(dataset, settings), model, args.rgb565)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Classified {len(results)} images -> {args.output}")


if __name__ == "__main__":
    main()