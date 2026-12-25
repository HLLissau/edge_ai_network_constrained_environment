#!/usr/bin/env python3
"""Compare ImageNet Keras classifiers on the configured original dataset."""

import argparse
import gc
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments"))
from common.cloud_classifier import CloudClassifier  # noqa: E402
from common.experiment_settings import (  # noqa: E402
    DEFAULT_SETTINGS,
    discover_samples,
    effective_settings,
    setting_path,
)

ARCHITECTURES = ("ResNet50", "ConvNeXtTiny", "ConvNeXtBase")
DEFAULT_OUTPUT = (
    Path(__file__).resolve().parent / "experiments" / "imagewoof" / "cloud_model_comparison.json"
)


def _read_image(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB").resize((224, 224)), dtype=np.uint8)


def compare_models(
    settings_path: Path,
    architectures: list[str],
    output_path: Path,
    batch_size: int,
) -> None:
    settings = effective_settings(settings_path)
    if settings["cloud"]["type"] == "keras":
        raise ValueError("Cloud model comparison requires ImageNet classes with imagenet_index values")
    samples = discover_samples(setting_path(settings["dataset"]), settings)
    labels = [label for _, label in samples]
    results = []

    for architecture in architectures:
        model_settings = dict(settings)
        model_settings["cloud"] = {"type": "imagenet_keras", "architecture": architecture}
        load_started = time.perf_counter()
        classifier = CloudClassifier(batch_size, model_settings)
        load_seconds = time.perf_counter() - load_started

        warmup_started = time.perf_counter()
        classifier.predict_details([_read_image(samples[0][0])])
        warmup_seconds = time.perf_counter() - warmup_started

        inference_started = time.perf_counter()
        predictions = classifier.predict_details(_read_image(path) for path, _ in samples)
        inference_seconds = time.perf_counter() - inference_started
        per_class_total = defaultdict(int)
        per_class_correct = defaultdict(int)
        top5_correct = 0
        for label, (prediction, scores, _) in zip(labels, predictions):
            per_class_total[label] += 1
            per_class_correct[label] += prediction == label
            ranked = np.argsort(scores)[::-1][:5]
            top5_correct += label in [classifier.names[index] for index in ranked]

        correct = sum(prediction == label for label, (prediction, _, _) in zip(labels, predictions))
        results.append({
            "architecture": architecture,
            "model": classifier.identity["model"],
            "images": len(samples),
            "top1_accuracy_closed_set": correct / len(samples),
            "top5_accuracy_closed_set": top5_correct / len(samples),
            "per_class_top1_accuracy": {
                name: per_class_correct[name] / per_class_total[name]
                for name in classifier.names
            },
            "model_load_seconds_including_weight_download": load_seconds,
            "warmup_seconds": warmup_seconds,
            "inference_seconds_including_image_decode_resize": inference_seconds,
            "images_per_second": len(samples) / inference_seconds,
        })
        print(
            f"{architecture}: top-1 {correct / len(samples):.4%}, "
            f"top-5 {top5_correct / len(samples):.4%}, "
            f"{len(samples) / inference_seconds:.2f} images/s; "
            f"load {load_seconds:.1f}s"
        )

        tf = classifier.tf
        del classifier, predictions
        tf.keras.backend.clear_session()
        gc.collect()

    report = {
        "dataset": settings["dataset"],
        "images": len(samples),
        "input": "RGB resized to 224x224, matching the experiment cloud input",
        "class_names": [item["name"] for item in settings["classes"]],
        "batch_size": batch_size,
        "models": results,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Saved comparison of {len(samples)} images to {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument("--architectures", nargs="+", choices=ARCHITECTURES, default=ARCHITECTURES)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")
    compare_models(args.settings, args.architectures, args.output, args.batch_size)
