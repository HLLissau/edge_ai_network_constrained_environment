#!/usr/bin/env python3
"""Classify a labelled dataset with the configured cloud model."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments"))
from cloud_classifier import CloudClassifier  # noqa: E402
from experiment_settings import DEFAULT_SETTINGS, discover_samples, effective_settings  # noqa: E402


def batch_classify(input_dir: Path, output_path: Path, settings: dict, batch_size: int = 32) -> None:
    model = CloudClassifier(batch_size, settings)
    samples = discover_samples(input_dir, settings)
    def images():
        for path, _ in samples:
            with Image.open(path) as image:
                yield np.asarray(image.convert("RGB").resize((224, 224)), dtype=np.float32)

    predictions = model.predict_details(images())
    results = []
    for (path, label), (prediction, scores, raw) in zip(samples, predictions):
        ranked = []
        for index in sorted(range(len(scores)), key=lambda index: scores[index], reverse=True):
            item = {
                "synset": settings["classes"][index]["folder"],
                "breed": settings["classes"][index]["name"],
                "imagewoof_probability": scores[index],
                "label": settings["classes"][index]["name"],
                "probability": scores[index],
            }
            if settings["cloud"]["type"] == "imagenet_resnet50":
                item["imagenet_probability"] = raw[index]
            ranked.append(item)
        results.append({
            "image": str(path), "true_label": label, "prediction": prediction,
            "confidence": max(scores), "top_predictions": ranked,
        })
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Classified {len(results)} images -> {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output, effective_settings(args.settings))
