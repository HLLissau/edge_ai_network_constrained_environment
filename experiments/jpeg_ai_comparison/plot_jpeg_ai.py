"""Plots for the jpge vs JPEG AI vs on-device comparison (reads metrics.csv written by run_comparison.py)."""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import FuncFormatter, NullFormatter

DEFAULT_OUTPUT = Path(__file__).resolve().parent / "output/poc"
JPEG_COLOR = "#0072B2"
JPEG_AI_COLOR = "#D55E00"
RAW_COLOR = "#009E73"
EDGE_COLORS = ("#000000", "#CC79A7", "#E69F00", "#56B4E9", "#F0E442")


def _rows(metrics: pd.DataFrame, arm: str) -> pd.DataFrame:
    if "Arm" not in metrics:
        return metrics.iloc[0:0]
    return metrics.loc[metrics["Arm"] == arm]


def _split_jpeg_ai(metrics: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    jpeg_ai = _rows(metrics, "3_cloud_jpeg_ai")
    fixed = jpeg_ai.loc[jpeg_ai["Variant"].str.contains("_bpp")]
    return jpeg_ai, fixed


def _format_bytes(axis) -> None:
    axis.set_xscale("log")
    axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1000:g} k" if value >= 1000 else f"{value:g}"))
    axis.xaxis.set_minor_formatter(NullFormatter())


def _format_seconds(axis) -> None:
    axis.set_xscale("log")
    axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}"))
    axis.xaxis.set_minor_formatter(NullFormatter())


def _curve(axis, frame: pd.DataFrame, x: str, y: str, color: str, label: str, marker: str, *, band: bool = False) -> None:
    frame = frame.sort_values(x)
    if frame.empty:
        return
    scale = 100 if y == "Accuracy" else 1
    axis.plot(frame[x], frame[y] * scale, marker=marker, color=color, label=label)
    if band:
        axis.fill_between(frame[x], frame["AccuracyCI95Low"] * 100, frame["AccuracyCI95High"] * 100, color=color, alpha=0.15)


def _accuracy_axis(axis, metrics: pd.DataFrame, x: str) -> None:
    jpeg = _rows(metrics, "2_cloud_jpeg")
    jpeg_ai, fixed = _split_jpeg_ai(metrics)
    _curve(axis, jpeg, x, "Accuracy", JPEG_COLOR, "Cloud ResNet-50 on jpge JPEG", "o", band=True)
    _curve(axis, jpeg_ai, x, "Accuracy", JPEG_AI_COLOR, "Cloud ResNet-50 on JPEG AI", "o", band=True)
    if not fixed.empty:
        axis.scatter(fixed[x], fixed["Accuracy"] * 100, marker="s", s=70, facecolors="none", edgecolors=JPEG_AI_COLOR,
                     zorder=3, label="JPEG AI, fixed bpp")
    raw = metrics.loc[metrics["Variant"] == "cloud_raw"]
    if not raw.empty:
        axis.scatter(raw[x], raw["Accuracy"] * 100, marker="*", s=160, color=RAW_COLOR, zorder=3, label="Cloud ResNet-50, RAW frame")
    for index, (_, edge) in enumerate(_rows(metrics, "1_edge_raw").iterrows()):
        name = "model" if edge["Model"] == "edge" else edge["Model"]
        label = f"Edge {name} on RAW frame" + (" (device)" if edge.get("Backend") == "device" else " (emulated)")
        axis.axhline(edge["Accuracy"] * 100, color=EDGE_COLORS[index % len(EDGE_COLORS)], linestyle="--", label=label)
    axis.set_ylabel("Top-1 accuracy (%)")
    axis.grid(True, alpha=0.3)


def _title(metrics: pd.DataFrame) -> str:
    return f"jpge vs JPEG AI vs on-device inference, 224x224 frames (n={int(metrics['Images'].iloc[0])})"


def plot_comparison(output: Path, show: bool = False) -> list[Path]:
    metrics = pd.read_csv(output / "metrics.csv")
    if _rows(metrics, "1_edge_raw").empty:
        raise ValueError(f"No edge rows found in {output / 'metrics.csv'}")
    paths = []

    figure, axis = plt.subplots(figsize=(9, 5.5))
    _accuracy_axis(axis, metrics, "MeanBytes")
    _format_bytes(axis)
    axis.set_xlabel("Mean transmitted image bytes (log scale)")
    axis.legend(loc="lower right", fontsize=8)
    figure.suptitle(_title(metrics))
    figure.tight_layout()
    paths.append(output / "accuracy_vs_bytes.png")
    figure.savefig(paths[-1], dpi=200)
    plt.close(figure)

    figure, axes = plt.subplots(1, 2, figsize=(13, 5.5), sharey=True)
    for axis, sf in zip(axes, (7, 12)):
        _accuracy_axis(axis, metrics, f"MeanAirtimeSF{sf}_s")
        _format_seconds(axis)
        axis.set_xlabel(f"Mean LoRa time on air per image, SF{sf} (s, log scale)")
        axis.set_title(f"SF{sf}, 500 kHz, CR 4/5")
    axes[0].legend(loc="lower right", fontsize=8)
    figure.suptitle(_title(metrics))
    figure.tight_layout()
    paths.append(output / "accuracy_vs_airtime.png")
    figure.savefig(paths[-1], dpi=200)
    plt.close(figure)

    jpeg, (jpeg_ai, fixed) = _rows(metrics, "2_cloud_jpeg"), _split_jpeg_ai(metrics)
    figure, axes = plt.subplots(1, 2, figsize=(13, 5))
    for axis, column, label in zip(axes, ("MeanPSNR", "MeanSSIM"), ("PSNR (dB)", "SSIM")):
        _curve(axis, jpeg, "MeanBytes", column, JPEG_COLOR, "jpge", "o")
        _curve(axis, jpeg_ai, "MeanBytes", column, JPEG_AI_COLOR, "JPEG AI", "o")
        if not fixed.empty:
            axis.scatter(fixed["MeanBytes"], fixed[column], marker="s", s=70, facecolors="none", edgecolors=JPEG_AI_COLOR,
                         zorder=3, label="JPEG AI, fixed bpp")
        _format_bytes(axis)
        axis.set_xlabel("Mean transmitted image bytes (log scale)")
        axis.set_ylabel(label)
        axis.grid(True, alpha=0.3)
    axes[0].legend(loc="lower right", fontsize=8)
    figure.suptitle("Reconstruction fidelity against the receiver's RGB888 frame")
    figure.tight_layout()
    paths.append(output / "fidelity_vs_bytes.png")
    figure.savefig(paths[-1], dpi=200)
    if show:
        plt.show()
    plt.close(figure)
    return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--show", action="store_true")
    arguments = parser.parse_args()
    for plot_path in plot_comparison(arguments.output, arguments.show):
        print(plot_path)
