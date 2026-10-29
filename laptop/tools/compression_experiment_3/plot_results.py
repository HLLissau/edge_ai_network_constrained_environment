"""Plot cloud accuracy against transmitted bytes and JPEG quality, with the edge baseline."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter

DEFAULT_OUTPUT = Path(__file__).resolve().parent / "experiments/matched_frames"


def plot_results(output: Path, show: bool = False) -> Path:
    metrics = pd.read_csv(output / "metrics.csv")
    edge = metrics.loc[metrics["Variant"] == "edge_raw"].iloc[0]
    raw = metrics.loc[metrics["Variant"] == "cloud_raw"].iloc[0]
    jpeg = metrics.loc[metrics["Variant"].str.startswith("cloud_q")].copy()
    jpeg["Quality"] = jpeg["Quality"].astype(int)
    jpeg = jpeg.sort_values("Quality", ascending=False)

    figure, (bytes_axis, quality_axis) = plt.subplots(1, 2, figsize=(13, 5))
    for axis, x_column in ((bytes_axis, "MeanBytes"), (quality_axis, "Quality")):
        axis.plot(jpeg[x_column], jpeg["Accuracy"] * 100, marker="o", label="Cloud ResNet-50, jpge JPEG")
        axis.fill_between(
            jpeg[x_column], jpeg["AccuracyCI95Low"] * 100, jpeg["AccuracyCI95High"] * 100, alpha=0.2
        )
        axis.axhline(edge["Accuracy"] * 100, color="tab:red", linestyle="--", label="Edge int8 CNN, RAW frame")
        axis.axhline(raw["Accuracy"] * 100, color="tab:green", linestyle=":", label="Cloud ResNet-50, RAW frame")
        axis.set_ylabel("Top-1 accuracy (%)")
        axis.grid(True, alpha=0.3)
    bytes_axis.set_xscale("log")
    bytes_axis.xaxis.set_major_locator(FixedLocator([1000, 2000, 3000, 5000, 10000, 20000, 50000, 100000]))
    bytes_axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1000:g} k"))
    bytes_axis.xaxis.set_minor_formatter(NullFormatter())
    bytes_axis.set_xlabel("Mean transmitted image bytes (log scale)")
    quality_axis.set_xlabel("JPEG quality")
    quality_axis.invert_xaxis()
    bytes_axis.legend(loc="lower right")
    figure.suptitle(f"Edge vs cloud accuracy on identical 224x224 device frames (n={int(edge['Images'])})")
    figure.tight_layout()
    path = output / "accuracy_vs_bytes.png"
    figure.savefig(path, dpi=200)
    if show:
        plt.show()
    plt.close(figure)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--show", action="store_true")
    arguments = parser.parse_args()
    print(plot_results(arguments.output, arguments.show))
