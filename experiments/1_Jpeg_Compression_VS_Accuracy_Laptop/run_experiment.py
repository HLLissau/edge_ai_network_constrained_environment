#!/usr/bin/env python3
"""Run full JPEG compression degradation experiment."""

import argparse
import csv
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from experiment_settings import add_output_arguments, prepare_output  # noqa: E402

DATA_PATH = ROOT / "data/imagewoof2-320/val"
OUTPUT_BASE = HERE / "experiments"

# JPEG quality levels to test
QUALITIES = [95, 90, 80, 70, 60, 50,40,30,20, 15, 10,9,8,7,6,5,4,3,2]


def count_images(directory):
    """Count image files in directory."""
    count = 0
    for root, _, files in os.walk(directory):
        for file in files:
            if Path(file).suffix.lower() in ('.jpg', '.jpeg', '.png'):
                count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_output_arguments(parser)
    args = parser.parse_args()
    # Validate data path
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Data path does not exist: {DATA_PATH}")
    
    # Count images
    num_images = count_images(DATA_PATH)
    print(f"Found {num_images} images in {DATA_PATH}")
    print(f"This experiment will process: {num_images} original + {len(QUALITIES) * num_images} compressed = {num_images * (len(QUALITIES) + 1)} total images")
    
    # Create directories
    base = prepare_output(args, OUTPUT_BASE)
    results_dir = base / "results"
    compressed_dir = base / "compressed"
    os.makedirs(results_dir, exist_ok=True)
    os.makedirs(compressed_dir, exist_ok=True)

    # 1. Classify original images
    print(f"\n[1/6] Classifying original images...")
    original_results = results_dir / "original.json"
    subprocess.run([
        sys.executable, str(HERE / "batch_classify.py"),
        "--input", str(DATA_PATH.resolve()),
        "--output", str(original_results)
    ], check=True)

    # 2. Compress and classify at each quality level
    for i, q in enumerate(QUALITIES, 1):
        print(f"\n[{i+1}/6] Processing quality {q}...")
        
        # Compress images
        q_dir = compressed_dir / f"quality_{q}"
        print(f"  Compressing {num_images} images to quality {q}...")
        subprocess.run([
            sys.executable, str(HERE / "compress.py"),
            "--input", str(DATA_PATH.resolve()),
            "--output", str(q_dir),
            "--quality", str(q)
        ], check=True)
        
        # Classify compressed images
        print(f"  Classifying {num_images} compressed images...")
        subprocess.run([
            sys.executable, str(HERE / "batch_classify.py"),
            "--input", str(q_dir),
            "--output", str(results_dir / f"quality_{q}.json")
        ], check=True)

    # 3. Compute accuracy and generate CSV
    print("\n[6/6] Computing metrics...")
    with open(base / "metrics.csv", 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(["Quality", "Accuracy"])
        
        # Original images
        print("  Analyzing original results...")
        acc = float(subprocess.check_output([
            sys.executable, str(HERE / "analyze.py"),
            "--results", str(original_results)
        ], text=True).strip())
        writer.writerow(["original", acc])
        print(f"  Original accuracy: {acc:.4f}")
        
        # Compressed images
        for q in QUALITIES:
            print(f"  Analyzing quality {q} results...")
            acc = float(subprocess.check_output([
                sys.executable, str(HERE / "analyze.py"),
                "--results", str(results_dir / f"quality_{q}.json")
            ], text=True).strip())
            writer.writerow([f"quality_{q}", acc])
            print(f"  Quality {q} accuracy: {acc:.4f}")
    
    print(f"\nExperiment complete!")
    print(f"  Results saved to: {base}")
    print(f"  Run 'python {HERE / 'plot_comparison.py'} --output \"{base}\"' to generate the accuracy graph")


if __name__ == "__main__":
    main()
