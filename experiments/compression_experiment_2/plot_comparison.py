"""Plot accuracy and class spread against numeric JPEG quality."""

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

BASE = Path(__file__).resolve().parent / "experiments/jpeg_degradation"
EDGE_BASELINES = [
    ("Custom CNN", 0.734),
    ("MobileNetV2-0.5", 0.888),
    ("MobileNetV4-small", 0.908),
]


def plot_results(output_dir: Path = BASE, show: bool = False):
    metrics = pd.read_csv(output_dir / "metrics.csv")
    compressed = metrics.loc[metrics["Quality"] != "original"].copy()
    compressed["Q"] = compressed["Quality"].str.removeprefix("quality_").astype(int)
    compressed = compressed.sort_values("Q", ascending=False)
    positions = compressed["Q"].to_numpy()
    for spread, filename in [(False, "accuracy_line.png"), (True, "accuracy_with_spread.png")]:
        figure, axis = plt.subplots(figsize=(12, 7))
        overall = compressed["Accuracy"].to_numpy()
        if spread:
            means = compressed["MeanClassAccuracy"].to_numpy()
            axis.errorbar(
                positions, means,
                yerr=[means - compressed["WorstClassAccuracy"].to_numpy(),
                      compressed["BestClassAccuracy"].to_numpy() - means],
                fmt="o", capsize=5, label="Mean and best/worst class range",
            )
            axis.plot(positions, overall, "s", label="Overall accuracy")
        else:
            axis.plot(positions, overall, "o-", label="Overall accuracy")
        for model, accuracy in EDGE_BASELINES:
            axis.axhline(accuracy, linestyle="--", label=f"Edge {model} ({accuracy:.1%})")
        axis.set_xticks(positions)
        axis.set_xticklabels([f"Q{quality}" for quality in positions], rotation=45, ha="right")
        axis.invert_xaxis()
        axis.set_ylim(0, 1)
        axis.set_xlabel("JPEG Quality")
        axis.set_ylabel("Classification Accuracy")
        axis.set_title("ImageWoof Embedded CNN: JPEG Compression" + (" and Class Spread" if spread else ""))
        axis.grid(True, alpha=0.3, linestyle="--")
        axis.legend()
        figure.tight_layout()
        figure.savefig(output_dir / filename, dpi=200, bbox_inches="tight")
        if not show:
            plt.close(figure)
    if show:
        plt.show()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=BASE)
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    plot_results(args.output, args.show)