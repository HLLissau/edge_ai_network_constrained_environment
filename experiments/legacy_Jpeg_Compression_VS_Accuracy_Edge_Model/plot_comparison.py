"""Plot accuracy and class spread against numeric JPEG quality."""

import argparse
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments"))
from experiment_settings import DEFAULT_SETTINGS, class_names, effective_settings, setting_path  # noqa: E402

EDGE_BASELINES = [
    ("Custom CNN", 0.734),
    ("MobileNetV2-0.5", 0.888),
    ("MobileNetV4-small", 0.908),
]


def plot_results(output_dir: Path, show: bool = False):
    baselines = EDGE_BASELINES
    metadata_path = output_dir / "metadata.json"
    if metadata_path.is_file():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        defaults = effective_settings(DEFAULT_SETTINGS)
        if (metadata.get("input") != str(setting_path(defaults["dataset"])) or
                metadata.get("images") != 3929 or metadata.get("class_names") != class_names(defaults)):
            baselines = []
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
        for model, accuracy in baselines:
            axis.axhline(accuracy, linestyle="--", label=f"Edge {model} ({accuracy:.1%})")
        axis.set_xticks(positions)
        axis.set_xticklabels([f"Q{quality}" for quality in positions], rotation=45, ha="right")
        axis.invert_xaxis()
        axis.set_ylim(0, 1)
        axis.set_xlabel("JPEG Quality")
        axis.set_ylabel("Classification Accuracy")
        axis.set_title("Embedded classifier: JPEG Compression" + (" and Class Spread" if spread else ""))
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
    parser.add_argument("--output", type=Path, required=True, help="Saved experiment run directory")
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    plot_results(args.output, args.show)