"""Plot accuracy against transmitted bytes and JPEG quality in separate figures."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter

CLOUD_COLOR = "#0072B2"
CLOUD_RAW_COLOR = "#009E73"
JPEG_AI_COLOR = "#8C564B"
EDGE_COLORS = ("#D55E00", "#CC79A7", "#E69F00", "#000000", "#56B4E9")


def plot_results(
    output: Path,
    show: bool = False,
    *,
    edge_models: list[str] | None = None,
    plot_output: Path | None = None,
) -> Path:
    metrics = pd.read_csv(output / "metrics.csv")
    edge_rows = metrics.loc[metrics["Variant"].str.startswith("edge_")]
    if edge_rows.empty:
        raise ValueError(f"No edge model rows found in {output / 'metrics.csv'}")
    edge_colors = {
        edge["Variant"]: EDGE_COLORS[index % len(EDGE_COLORS)]
        for index, (_, edge) in enumerate(edge_rows.iterrows())
    }
    if edge_models is not None:
        if not edge_models:
            raise ValueError("Select at least one edge model")
        available = set(edge_rows["Model"])
        missing = set(edge_models) - available
        if missing:
            raise ValueError(
                f"Unknown edge models: {', '.join(sorted(missing))}. "
                f"Available models: {', '.join(sorted(available))}"
            )
        edge_rows = edge_rows.loc[edge_rows["Model"].isin(edge_models)]
    raw = metrics.loc[metrics["Variant"] == "cloud_raw"].iloc[0]
    jpeg = metrics.loc[metrics["Variant"].str.startswith("cloud_q")].copy()
    jpeg["Quality"] = jpeg["Quality"].astype(int)
    jpeg = jpeg.sort_values("Quality", ascending=False)
    jpeg_ai = metrics.loc[metrics["Variant"].str.startswith(("jpegai_bpp", "jpegai_q"))].sort_values("MeanBytes")
    metadata_path = output / "metadata.json"
    cloud_name = "ResNet-50"
    if metadata_path.is_file():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("cloud", {}).get("model") == "Keras classifier":
            cloud_name = "Keras classifier"
    plot_output = output if plot_output is None else plot_output
    plot_output.mkdir(parents=True, exist_ok=True)

    bytes_figure, bytes_axis = plt.subplots(figsize=(8, 5))
    quality_figure, quality_axis = plt.subplots(figsize=(8, 5))
    for axis, x_column in ((bytes_axis, "MeanBytes"), (quality_axis, "Quality")):
        axis.plot(
            jpeg[x_column], jpeg["Accuracy"] * 100,
            marker="o", color=CLOUD_COLOR, label=f"Cloud {cloud_name}",
        )
        axis.fill_between(
            jpeg[x_column], jpeg["AccuracyCI95Low"] * 100, jpeg["AccuracyCI95High"] * 100,
            color=CLOUD_COLOR, alpha=0.2,
        )
        if x_column == "MeanBytes" and not jpeg_ai.empty:
            axis.plot(jpeg_ai["MeanBytes"], jpeg_ai["Accuracy"] * 100,
                      marker="o", color=JPEG_AI_COLOR, label=f"JPEG AI, cloud {cloud_name}")
            axis.fill_between(jpeg_ai["MeanBytes"], jpeg_ai["AccuracyCI95Low"] * 100,
                              jpeg_ai["AccuracyCI95High"] * 100, color=JPEG_AI_COLOR, alpha=0.2)
        for _, edge in edge_rows.iterrows():
            axis.axhline(
                edge["Accuracy"] * 100,
                color=edge_colors[edge["Variant"]],
                linestyle="--",
                label=f"Edge {edge['Model']}, RAW frame",
            )
        axis.axhline(
            raw["Accuracy"] * 100,
            color=CLOUD_RAW_COLOR, linestyle=":", label=f"Cloud {cloud_name}, RAW frame",
        )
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
    quality_axis.legend(loc="lower left")
    bytes_path = plot_output / "accuracy_vs_bytes.png"
    quality_path = plot_output / "accuracy_vs_quality.png"
    for figure, path in ((bytes_figure, bytes_path), (quality_figure, quality_path)):
        figure.suptitle(
            "Edge vs cloud accuracy on identical 224x224 device frames\n"
            f"(n={int(edge_rows['Images'].iloc[0])})"
        )
        figure.tight_layout()
        figure.savefig(path, dpi=200)
    if show:
        plt.show()
    plt.close(bytes_figure)
    plt.close(quality_figure)
    return bytes_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Saved comparison run directory")
    parser.add_argument("--edge-model", action="append", dest="edge_models", metavar="NAME",
                        help="Plot only this edge model; repeat to select multiple models")
    parser.add_argument("--plot-output", type=Path,
                        help="Directory for figures; defaults to the metrics directory")
    parser.add_argument("--show", action="store_true")
    arguments = parser.parse_args()
    bytes_path = plot_results(
        arguments.output, arguments.show,
        edge_models=arguments.edge_models, plot_output=arguments.plot_output,
    )
    print(bytes_path)
    print(bytes_path.with_name("accuracy_vs_quality.png"))
