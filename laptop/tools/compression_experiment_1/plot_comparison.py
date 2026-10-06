#!/usr/bin/env python3
"""Generate accuracy comparison plots: line plot and spread plot."""

import argparse
import json
import os
from pathlib import Path

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt


RESULT_DIR = Path("experiments/jpeg_degradation/results")
OUTPUT_DIR = Path("experiments/jpeg_degradation")
EXPERIMENT_2_METRICS = (
    Path(__file__).resolve().parents[1]
    / "compression_experiment_2/experiments/jpeg_degradation/metrics.csv"
)


def calculate_per_class_accuracy(results_path):
    """Calculate per-class accuracy from results JSON."""
    with open(results_path) as f:
        results = json.load(f)
    
    class_counts = {}
    class_correct = {}
    
    for r in results:
        true_label = r["true_label"]
        predicted = r["prediction"]
        
        if true_label not in class_counts:
            class_counts[true_label] = 0
            class_correct[true_label] = 0
        
        class_counts[true_label] += 1
        if true_label == predicted:
            class_correct[true_label] += 1
    
    per_class_acc = {}
    for cls in class_counts:
        per_class_acc[cls] = class_correct[cls] / class_counts[cls]
    
    return per_class_acc


def main(show=False):
    # Read metrics CSV for overall accuracy
    df = pd.read_csv(OUTPUT_DIR / "metrics.csv")
    experiment_2_metrics = pd.read_csv(EXPERIMENT_2_METRICS)
    experiment_2_original = experiment_2_metrics.loc[
        experiment_2_metrics["Quality"] == "original", "Accuracy"
    ].iloc[0]
    
    # Prepare data for plotting
    df["Quality.Label"] = df["Quality"].apply(
        lambda x: "Original" if x == "original" else f"Q{x.replace('quality_', '')}"
    )
    df["Quality.Numeric"] = df["Quality"].apply(
        lambda x: 100 if x == "original" else int(x.replace("quality_", ""))
    )
    
    # Sort by quality descending (Original -> lowest quality left to right)
    df = df.sort_values("Quality.Numeric", ascending=False)
    
    positions = df["Quality.Numeric"]
    
    # ===== PLOT 1: Original Line Plot (Overall Accuracy) =====
    fig1, ax1 = plt.subplots(figsize=(12, 7))
    
    ax1.plot(
        positions,
        df["Accuracy"],
        marker='o',
        linestyle='-',
        linewidth=2,
        markersize=8,
        color='#1f77b4'
    )
    ax1.axhline(
        experiment_2_original,
        color="gray",
        linestyle="--",
        label="Edge device uncompressed accuracy",
    )
    
    ax1.set_xticks(positions)
    ax1.set_xticklabels(df["Quality.Label"], rotation=45, ha='right')
    ax1.invert_xaxis()
    ax1.set_xlabel("JPEG Quality Level", fontsize=12, labelpad=10)
    ax1.set_ylabel("Overall Classification Accuracy", fontsize=12, labelpad=10)
    ax1.set_title(
        "ImageWoof ResNet50: Overall Accuracy vs JPEG Compression\n"
        "(10 ImageWoof dog breeds)",
        fontsize=14,
        pad=20
    )
    ax1.grid(True, alpha=0.3, linestyle='--')
    ax1.set_ylim(0, 1.0)
    ax1.legend()
    plt.tight_layout()
    
    output_path_line = OUTPUT_DIR / "accuracy_line.png"
    fig1.savefig(output_path_line, dpi=300, bbox_inches='tight')
    print(f"Line plot saved to {output_path_line}")
    plt.close(fig1)
    
    # ===== PLOT 2: Mean Accuracy with Best/Worst Spread =====
    
    # Gather per-class accuracies and compute min/max for each quality
    min_acc = []
    max_acc = []
    mean_acc = []
    
    for _, row in df.iterrows():
        quality_file = row["Quality"]
        results_path = RESULT_DIR / f"{quality_file}.json"
        
        if results_path.exists():
            per_class_acc = calculate_per_class_accuracy(results_path)
            acc_values = list(per_class_acc.values())
            
            min_acc.append(min(acc_values))
            max_acc.append(max(acc_values))
            mean_acc.append(np.mean(acc_values))
        else:
            min_acc.append(np.nan)
            max_acc.append(np.nan)
            mean_acc.append(np.nan)
    
    fig2, ax2 = plt.subplots(figsize=(12, 7))
    
    # Plot mean accuracy with error bars for spread (min to max)
    ax2.errorbar(
        positions,
        mean_acc,
        yerr=[
            [mean - min for mean, min in zip(mean_acc, min_acc)],
            [max - mean for max, mean in zip(max_acc, mean_acc)]
        ],
        fmt='o',
        color='#1f77b4',
        ecolor='#1f77b4',
        elinewidth=1.5,
        capsize=5,
        capthick=1.5,
        markersize=8,
        linewidth=2,
        label='Mean ± Best/Worst Class Accuracy'
    )
    
    # Customize plot
    ax2.set_xticks(positions)
    ax2.set_xticklabels(df["Quality.Label"], rotation=45, ha='right')
    ax2.invert_xaxis()
    ax2.set_xlabel("JPEG Quality Level", fontsize=12, labelpad=10)
    ax2.set_ylabel("Accuracy", fontsize=12, labelpad=10)
    ax2.set_title(
        "ImageWoof ResNet50: Mean Accuracy with Best/Worst Class Range\n"
        "(Error bars show spread from worst to best performing class)",
        fontsize=14,
        pad=20
    )
    ax2.grid(True, alpha=0.3, linestyle='--')
    ax2.set_ylim(0, 1.0)
    
    # Add overall accuracy as a separate line for comparison
    ax2.plot(
        positions,
        df["Accuracy"],
        's',
        color='#ff7f0e',
        markersize=6,
        label='Overall Accuracy',
        alpha=0.7
    )
    ax2.axhline(
        experiment_2_original,
        color="gray",
        linestyle="--",
        label="Experiment 2 original overall accuracy",
    )
    ax2.legend(fontsize=10)
    
    plt.tight_layout()
    
    # Save plot
    output_path_spread = OUTPUT_DIR / "accuracy_with_spread.png"
    fig2.savefig(output_path_spread, dpi=300, bbox_inches='tight')
    print(f"Spread plot saved to {output_path_spread}")
    plt.close(fig2)
    
    # Optionally show the plots
    if show:
        plt.show()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate accuracy plots (line + spread).")
    parser.add_argument("--show", action="store_true", help="Display the plots interactively")
    args = parser.parse_args()
    main(show=args.show)
