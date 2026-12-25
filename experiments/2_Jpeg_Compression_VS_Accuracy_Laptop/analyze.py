#!/usr/bin/env python3
import json
from pathlib import Path

def calculate_accuracy(results_path):
    with open(results_path) as f:
        results = json.load(f)
    if not results:
        return 0.0
    correct = sum(1 for r in results if r["true_label"] == r["prediction"])
    accuracy = correct / len(results)
    return accuracy

if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description="Calculate accuracy from results JSON.")
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    acc = calculate_accuracy(args.results)
    print(f"{acc:.4f}")
