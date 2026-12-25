"""Evaluate the deployed CNN on original and JPEG-recompressed holdout images."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

from batch_classify import ROOT, ImageWoofInterpreter
from plot_comparison import plot_results

sys.path.insert(0, str(ROOT / "experiments"))
from experiment_settings import (add_output_arguments, class_names, discover_samples, effective_settings,
                                 prepare_output, setting_path)  # noqa: E402

OUTPUT_BASE = Path(__file__).resolve().parent / "experiments"
QUALITIES = [95, 90, 80, 70, 60, 50, 40, 30, 20, 15, 10, 9, 8, 7, 6, 5, 4, 3, 2]


def evaluate(samples, model, quality, rgb565, compressed_dir=None):
    results = []
    for path, label in samples:
        with Image.open(path) as source:
            image = source.convert("RGB")
        size_bytes = path.stat().st_size
        if quality is not None:
            stream = io.BytesIO()
            image.save(stream, "JPEG", quality=quality, optimize=True)
            size_bytes = stream.tell()
            if compressed_dir is not None:
                destination = compressed_dir / path.parent.name / (path.name + ".jpg")
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(stream.getvalue())
            stream.seek(0)
            with Image.open(stream) as decoded:
                image = decoded.convert("RGB")
        predictions = model.predict(image, rgb565)
        results.append({
            "image": str(path), "true_label": label,
            "prediction": predictions[0]["breed"],
            "output_score": predictions[0]["score"],
            "top_predictions": predictions, "size_bytes": size_bytes,
        })
        if len(results) % 100 == 0:
            print(f"  Processed {len(results)}/{len(samples)} images", flush=True)
    return results


def summarize(name, results):
    total = len(results)
    counts = Counter(record["true_label"] for record in results)
    correct = Counter(record["true_label"] for record in results if record["true_label"] == record["prediction"])
    accuracies = [correct[label] / count for label, count in counts.items()]
    return {
        "Quality": name, "Accuracy": sum(correct.values()) / total,
        "MeanClassAccuracy": sum(accuracies) / len(accuracies),
        "WorstClassAccuracy": min(accuracies), "BestClassAccuracy": max(accuracies),
        "Images": total, "MeanBytes": sum(record["size_bytes"] for record in results) / total,
    }


def positive_integer(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Must be at least 1")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    add_output_arguments(parser)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--qualities", type=int, nargs="+", default=QUALITIES)
    parser.add_argument("--limit-per-class", type=positive_integer)
    parser.add_argument("--threads", type=positive_integer, default=2)
    parser.add_argument("--rgb565", action="store_true")
    parser.add_argument("--keep-compressed", action="store_true")
    args = parser.parse_args()
    if any(quality < 1 or quality > 100 for quality in args.qualities):
        parser.error("JPEG qualities must be between 1 and 100")
    settings = effective_settings(args.settings)
    args.input = args.input or setting_path(settings["dataset"])
    args.model = args.model or setting_path(settings["edge"]["model"])
    args.config = args.config or setting_path(settings["edge"]["config"])
    qualities = sorted(set(args.qualities), reverse=True)
    model = ImageWoofInterpreter(args.model, args.config, args.threads)
    if model.class_names != class_names(settings):
        raise ValueError("Edge model class order differs from settings")
    samples = discover_samples(args.input.resolve(), settings)
    if args.limit_per_class is not None:
        selected = []
        counts = Counter()
        for path, label in samples:
            if counts[label] < args.limit_per_class:
                selected.append((path, label))
                counts[label] += 1
        samples = selected
    args.output = prepare_output(args, OUTPUT_BASE)
    results_dir = args.output / "results"
    results_dir.mkdir(exist_ok=True)
    metadata = {
        "model": str(args.model.resolve()),
        "model_sha256": hashlib.sha256(args.model.read_bytes()).hexdigest(),
        "input": str(args.input.resolve()), "images": len(samples),
        "class_names": model.class_names, "qualities": qualities,
        "preprocessing": "RGB, bilinear aspect-preserving resize, center crop, [0,1], model quantization",
        "rgb565": args.rgb565, "threads": args.threads,
        "input_shape": model.input["shape"].tolist(),
        "input_dtype": str(model.input["dtype"]),
        "input_quantization": model.input["quantization"],
        "output_quantization": model.output["quantization"],
        "output_scores": "Raw dequantized model scores, not probabilities",
        "jpeg": {"optimize": True, "subsampling": "Pillow default"},
        "pillow_version": Image.__version__,
    }
    (args.output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Testing {len(samples)} images at original + {len(qualities)} JPEG qualities", flush=True)
    metrics = []
    for quality in [None, *qualities]:
        name = "original" if quality is None else f"quality_{quality}"
        print(f"Evaluating {name}...", flush=True)
        compressed_dir = args.output / "compressed" / name if args.keep_compressed and quality is not None else None
        results = evaluate(samples, model, quality, args.rgb565, compressed_dir)
        (results_dir / f"{name}.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        metric = summarize(name, results)
        metrics.append(metric)
        print(f"  Accuracy: {metric['Accuracy']:.4f}", flush=True)
    with (args.output / "metrics.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(metrics[0]))
        writer.writeheader()
        writer.writerows(metrics)
    plot_results(args.output)
    print(f"Experiment complete: {args.output.resolve()}")


if __name__ == "__main__":
    main()