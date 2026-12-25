#!/usr/bin/env python3
"""Classify a labelled dataset with the configured cloud model."""

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments"))
from common.cloud_classifier import CloudClassifier  # noqa: E402
from common.edge_frames import make_frame, receiver_rgb  # noqa: E402
from common.experiment_settings import DEFAULT_SETTINGS, discover_samples, effective_settings  # noqa: E402


def batch_classify(input_dir: Path, output_path: Path, settings: dict, batch_size: int = 32,
                   frame_manifest: Path | None = None) -> None:
    model = CloudClassifier(batch_size, settings)
    samples = discover_samples(input_dir, settings)
    expected = None
    if frame_manifest is not None:
        expected = {item["image"]: item["frame_sha256"] for item in
                    json.loads(frame_manifest.read_text(encoding="utf-8"))}
        if not set(expected).issubset({str(path.resolve()) for path, _ in samples}):
            raise ValueError(f"Dataset images differ from the frame manifest: {input_dir}")
        samples = [(path, label) for path, label in samples if str(path.resolve()) in expected]
    hashes = []

    def images():
        for path, _ in samples:
            data = path.read_bytes()
            hashes.append(hashlib.sha256(data).hexdigest())
            if expected is not None:
                frame = make_frame(path)
                if expected.get(str(path.resolve())) != hashlib.sha256(frame).hexdigest():
                    raise ValueError(f"Frame changed since the experiment started: {path}")
                yield receiver_rgb(frame).astype(np.float32)
            else:
                with Image.open(io.BytesIO(data)) as image:
                    yield np.asarray(image.convert("RGB").resize((224, 224)), dtype=np.float32)

    predictions = model.predict_details(images())
    if len(predictions) != len(samples) or len(hashes) != len(samples):
        raise ValueError("Prediction count differs from the dataset")
    results = []
    for (path, label), (prediction, scores, raw), digest in zip(samples, predictions, hashes):
        ranked = []
        for index in sorted(range(len(scores)), key=lambda index: scores[index], reverse=True):
            item = {
                "synset": settings["classes"][index]["folder"],
                "breed": settings["classes"][index]["name"],
                "imagewoof_probability": scores[index],
                "label": settings["classes"][index]["name"],
                "probability": scores[index],
            }
            if settings["cloud"]["type"] != "keras":
                item["imagenet_probability"] = raw[index]
            ranked.append(item)
        results.append({
            "image": str(path), "true_label": label, "prediction": prediction,
            "confidence": max(scores), "top_predictions": ranked, "image_sha256": digest,
        })
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Classified {len(results)} images -> {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--frame-manifest", type=Path,
                        help="Classify device-style RAW frames and verify their hashes")
    args = parser.parse_args()
    batch_classify(args.input, args.output, effective_settings(args.settings), frame_manifest=args.frame_manifest)
