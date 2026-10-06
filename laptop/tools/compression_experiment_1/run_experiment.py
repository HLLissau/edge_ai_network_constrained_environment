#!/usr/bin/env python3
"""Run full JPEG compression degradation experiment."""

import subprocess
import csv
import os
from pathlib import Path

# Configuration - UPDATE THIS TO YOUR IMAGE PATH
DATA_PATH = Path("../../../data/imagewoof2-320/val")

# Experiment directories
BASE = Path("./experiments/jpeg_degradation")
COMPRESSED_DIR = BASE / "compressed"
RESULTS_DIR = BASE / "results"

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
    # Validate data path
    if not DATA_PATH.exists():
        print(f"ERROR: Data path does not exist: {DATA_PATH}")
        print(f"Please update DATA_PATH in {__file__}")
        return
    
    # Count images
    num_images = count_images(DATA_PATH)
    print(f"Found {num_images} images in {DATA_PATH}")
    print(f"This experiment will process: {num_images} original + {len(QUALITIES) * num_images} compressed = {num_images * (len(QUALITIES) + 1)} total images")
    
    # Create directories
    os.makedirs(RESULTS_DIR, exist_ok=True)
    os.makedirs(COMPRESSED_DIR, exist_ok=True)

    # 1. Classify original images
    print(f"\n[1/6] Classifying original images...")
    original_results = RESULTS_DIR / "original.json"
    subprocess.run([
        "python", "batch_classify.py",
        "--input", str(DATA_PATH.resolve()),
        "--output", str(original_results)
    ], check=True)

    # 2. Compress and classify at each quality level
    for i, q in enumerate(QUALITIES, 1):
        print(f"\n[{i+1}/6] Processing quality {q}...")
        
        # Compress images
        q_dir = COMPRESSED_DIR / f"quality_{q}"
        print(f"  Compressing {num_images} images to quality {q}...")
        subprocess.run([
            "python", "compress.py",
            "--input", str(DATA_PATH.resolve()),
            "--output", str(q_dir),
            "--quality", str(q)
        ], check=True)
        
        # Classify compressed images
        print(f"  Classifying {num_images} compressed images...")
        subprocess.run([
            "python", "batch_classify.py",
            "--input", str(q_dir),
            "--output", str(RESULTS_DIR / f"quality_{q}.json")
        ], check=True)

    # 3. Compute accuracy and generate CSV
    print("\n[6/6] Computing metrics...")
    with open(BASE / "metrics.csv", 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(["Quality", "Accuracy"])
        
        # Original images
        print("  Analyzing original results...")
        acc = float(subprocess.check_output([
            "python", "analyze.py",
            "--results", str(original_results)
        ], text=True).strip())
        writer.writerow(["original", acc])
        print(f"  Original accuracy: {acc:.4f}")
        
        # Compressed images
        for q in QUALITIES:
            print(f"  Analyzing quality {q} results...")
            acc = float(subprocess.check_output([
                "python", "analyze.py",
                "--results", str(RESULTS_DIR / f"quality_{q}.json")
            ], text=True).strip())
            writer.writerow([f"quality_{q}", acc])
            print(f"  Quality {q} accuracy: {acc:.4f}")
    
    print(f"\nExperiment complete!")
    print(f"  Results saved to: {BASE}")
    print(f"  Run 'python plot_comparison.py' to generate the accuracy graph")


if __name__ == "__main__":
    main()
