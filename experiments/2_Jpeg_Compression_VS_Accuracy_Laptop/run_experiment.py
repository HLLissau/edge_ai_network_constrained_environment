#!/usr/bin/env python3
"""Run full JPEG compression degradation experiment."""

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

from PIL import __version__ as pillow_version

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from common.experiment_settings import add_output_arguments, discover_samples, effective_settings, prepare_output, setting_path  # noqa: E402
from common.cloud_classifier import cloud_identity  # noqa: E402
from common.edge_frames import FRAME_SIZE, make_frame  # noqa: E402
import jpge_codec  # noqa: E402

OUTPUT_BASE = HERE / "experiments"

def positive_integer(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Must be at least 1")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_output_arguments(parser)
    parser.add_argument("--input", type=Path, help="Override the configured dataset directory")
    parser.add_argument("--qualities", type=int, nargs="+", help="Override the profile's JPEG quality sweep")
    parser.add_argument("--limit-per-class", type=positive_integer)
    args = parser.parse_args()
    settings = effective_settings(args.settings)
    requested_qualities = (
        args.qualities if args.qualities is not None
        else settings["experiments"]["jpeg_accuracy"]["qualities"]
    )
    if any(q < 2 or q > 100 for q in requested_qualities):
        parser.error("JPEG qualities must be between 2 and 100")
    qualities = sorted(set(requested_qualities), reverse=True)
    data_path = (args.input or setting_path(settings["dataset"])).resolve()
    # Validate data path
    if not data_path.exists():
        raise FileNotFoundError(f"Data path does not exist: {data_path}")
    
    # Count images
    samples = discover_samples(data_path, settings)
    if args.limit_per_class is not None:
        counts = Counter()
        selected = []
        for path, label in samples:
            if counts[label] < args.limit_per_class:
                selected.append((path, label))
                counts[label] += 1
        samples = selected
    num_images = len(samples)
    print(f"Found {num_images} images in {data_path}")
    print(f"This experiment will process: {num_images} raw + {len(qualities) * num_images} compressed = {num_images * (len(qualities) + 1)} total images")
    
    # Create directories
    base = prepare_output(args, OUTPUT_BASE).resolve()
    if any((base / name).exists() for name in ("metadata.json", "frames.json", "results", "compressed")):
        raise FileExistsError(f"Experiment output already contains run data: {base}. Choose a new output directory.")
    metadata = {
        "dataset": str(data_path.resolve()),
        "images": num_images,
        "cloud": cloud_identity(settings),
        "pipeline": "rgb565_jpge_v1",
        "complete": False,
        "qualities": qualities,
        "frame": {"width": FRAME_SIZE, "height": FRAME_SIZE, "format": "RGB565 big-endian"},
        "jpeg_encoder": "firmware jpge (esp32-camera to_jpg.cpp path), H2V2, RGB565 zero-fill expansion",
        "jpeg_decoder": f"Pillow {pillow_version}",
        "jpge_source_digest": jpge_codec.source_digest(),
    }
    (base / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    manifest = [
        {"image": str(path.resolve()), "label": label, "frame_sha256": hashlib.sha256(make_frame(path)).hexdigest()}
        for path, label in samples
    ]
    manifest_path = base / "frames.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    metadata["frames_sha256"] = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    results_dir = base / "results"
    compressed_dir = base / "compressed"
    os.makedirs(results_dir, exist_ok=True)
    os.makedirs(compressed_dir, exist_ok=True)

    # 1. Classify original images
    print("\nClassifying RAW device frames...")
    original_results = results_dir / "original.json"
    subprocess.run([
        sys.executable, str(HERE / "batch_classify.py"),
        "--input", str(data_path.resolve()),
        "--settings", str(args.settings.resolve()),
        "--output", str(original_results),
        "--frame-manifest", str(manifest_path.resolve())
    ], check=True)

    # 2. Compress and classify at each quality level
    for i, q in enumerate(qualities, 1):
        print(f"\n[{i}/{len(qualities)}] Processing quality {q}...")
        
        # Compress images
        q_dir = compressed_dir / f"quality_{q}"
        print(f"  Compressing {num_images} images to quality {q}...")
        subprocess.run([
            sys.executable, str(HERE / "compress.py"),
            "--input", str(data_path.resolve()),
            "--output", str(q_dir),
            "--quality", str(q),
            "--frame-manifest", str(manifest_path.resolve())
        ], check=True)
        
        # Classify compressed images
        print(f"  Classifying {num_images} compressed images...")
        subprocess.run([
            sys.executable, str(HERE / "batch_classify.py"),
            "--input", str(q_dir),
            "--settings", str(args.settings.resolve()),
            "--output", str(results_dir / f"quality_{q}.json")
        ], check=True)
        records = json.loads((results_dir / f"quality_{q}.json").read_text(encoding="utf-8"))
        actual = {(str(Path(record["image"]).resolve()), record["true_label"]) for record in records}
        expected = {
            (str((q_dir / path.relative_to(data_path)).with_suffix(".jpg").resolve()), label)
            for path, label in samples
        }
        if len(records) != len(samples) or actual != expected:
            raise ValueError(f"Compressed predictions do not match the dataset at quality {q}")

    # 3. Compute accuracy and generate CSV
    print("\nComputing metrics...")
    with open(base / "metrics.csv", 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(["Quality", "Accuracy"])
        
        # Original images
        print("  Analyzing RAW frame results...")
        acc = float(subprocess.check_output([
            sys.executable, str(HERE / "analyze.py"),
            "--results", str(original_results)
        ], text=True).strip())
        writer.writerow(["original", acc])
        print(f"  RAW frame accuracy: {acc:.4f}")
        
        # Compressed images
        for q in qualities:
            print(f"  Analyzing quality {q} results...")
            acc = float(subprocess.check_output([
                sys.executable, str(HERE / "analyze.py"),
                "--results", str(results_dir / f"quality_{q}.json")
            ], text=True).strip())
            writer.writerow([f"quality_{q}", acc])
            print(f"  Quality {q} accuracy: {acc:.4f}")
    metadata["results_sha256"] = {
        name: hashlib.sha256((results_dir / f"{name}.json").read_bytes()).hexdigest()
        for name in ["original", *(f"quality_{quality}" for quality in qualities)]
    }
    metadata["complete"] = True
    (base / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    
    print(f"\nExperiment complete!")
    print(f"  Results saved to: {base}")
    print(f"  Run 'python {HERE / 'plot_comparison.py'} --output \"{base}\"' to generate the accuracy graph")


if __name__ == "__main__":
    main()
