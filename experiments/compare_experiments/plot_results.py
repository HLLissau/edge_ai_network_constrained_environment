"""Plot accuracy and available reconstruction fidelity against achieved bpp."""

from __future__ import annotations

import argparse
import json
import re
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter

CLOUD_COLOR = "#0072B2"
CLOUD_RAW_COLOR = "#009E73"
JPEG_AI_COLOR = "#8C564B"
EDGE_COLORS = ("#D55E00", "#CC79A7", "#E69F00", "#000000", "#56B4E9")
FIDELITY_CAPTION = (
    "How to read: each point is one codec setting, averaged over all images. The x-axis is the achieved "
    "encoded size in bits per pixel (bpp = bytes x 8 / pixels); further left means fewer bits to transmit.\n"
    "Reference: the uncompressed RGB565 frame (16 bpp) expanded to 8-bit RGB, i.e. what the receiver gets "
    "without compression. Compared with itself it scores PSNR = ∞ and SSIM = 1; it is marked in green.\n"
    "PSNR (peak signal-to-noise ratio) = 10·log10(255² / MSE) over all RGB pixels; higher is better. "
    "+6 dB halves the RMS pixel error; good lossy compression typically lands around 30-40 dB.\n"
    "SSIM (structural similarity, 11x11 Gaussian window, averaged over RGB) compares local brightness, "
    "contrast and structure; 1 = identical, lower = more visible distortion."
)


def set_bpp_axis(axis: Axes) -> None:
    axis.set_xscale("log")
    axis.xaxis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5)))
    axis.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:g}"))
    axis.xaxis.set_minor_formatter(NullFormatter())
    axis.set_xlabel("Mean achieved bits per pixel (log scale)")


def plot_results(
    output: Path,
    show: bool = False,
    *,
    edge_models: list[str] | None = None,
    plot_output: Path | None = None,
    max_bpp: float | None = None,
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
    metadata_path = output / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.is_file() else {}
    if "frame" not in metadata:
        warnings.warn(
            f"{metadata_path}: missing frame dimensions; using the legacy 224x224 frame",
            UserWarning, stacklevel=2,
        )
    frame = metadata.get("frame", {"width": 224, "height": 224})
    if not isinstance(frame, dict) or any(
        type(frame.get(key)) is not int or frame[key] <= 0 for key in ("width", "height")
    ):
        raise ValueError(f"{metadata_path}: frame width and height must be positive integers")
    width, height = frame["width"], frame["height"]
    metrics["MeanBpp"] = metrics["MeanBytes"] * 8 / (width * height)
    compressed = metrics.loc[metrics["Variant"].str.startswith(("cloud_q", "jpegai_bpp", "jpegai_q"))]
    if not np.isfinite(compressed["MeanBpp"]).all() or (compressed["MeanBpp"] <= 0).any():
        raise ValueError(f"{output / 'metrics.csv'}: encoded image sizes must be finite and positive")
    if max_bpp is not None:
        if not max_bpp > 0:
            raise ValueError("max_bpp must be positive")
        metrics = metrics.drop(compressed.index[compressed["MeanBpp"] > max_bpp])
        compressed = compressed.loc[compressed["MeanBpp"] <= max_bpp]
        if compressed.empty:
            raise ValueError(f"No compressed variants at or below {max_bpp:g} bpp")
    has_fidelity = {"MeanPSNR", "MeanSSIM"} <= set(metrics.columns)
    if has_fidelity and compressed[["MeanPSNR", "MeanSSIM"]].isna().any().any():
        raise ValueError(f"{output / 'metrics.csv'}: missing reconstruction fidelity values")
    jpeg = metrics.loc[metrics["Variant"].str.startswith("cloud_q")].copy()
    jpeg["Quality"] = jpeg["Quality"].astype(int)
    jpeg = jpeg.sort_values("Quality", ascending=False)
    jpeg_ai = metrics.loc[metrics["Variant"].str.startswith(("jpegai_bpp", "jpegai_q"))].sort_values("MeanBpp")
    fixed_ai = (
        jpeg_ai.loc[jpeg_ai["Variant"].str.startswith("jpegai_bpp")]
        if jpeg_ai["Variant"].str.startswith("jpegai_q").any() else jpeg_ai.iloc[:0]
    )
    raw = metrics.loc[metrics["Variant"] == "cloud_raw"].iloc[0]
    cloud_model = metadata.get("cloud", {}).get("model", "")
    architecture = re.match(r"Keras (\w+) ImageNet", cloud_model)
    cloud_name = "ResNet-50"
    if cloud_model == "Keras classifier":
        cloud_name = "Keras classifier"
    elif architecture and architecture.group(1) != "ResNet50":
        cloud_name = architecture.group(1)
    plot_output = output if plot_output is None else plot_output
    plot_output.mkdir(parents=True, exist_ok=True)

    bpp_figure, bpp_axis = plt.subplots(figsize=(8, 5))
    quality_figure, quality_axis = plt.subplots(figsize=(8, 5))
    for axis, x_column in ((bpp_axis, "MeanBpp"), (quality_axis, "Quality")):
        axis.plot(
            jpeg[x_column], jpeg["Accuracy"] * 100,
            marker="o", color=CLOUD_COLOR, label=f"Cloud {cloud_name}",
        )
        axis.fill_between(
            jpeg[x_column], jpeg["AccuracyCI95Low"] * 100, jpeg["AccuracyCI95High"] * 100,
            color=CLOUD_COLOR, alpha=0.2,
        )
        if x_column == "MeanBpp" and not jpeg_ai.empty:
            axis.plot(jpeg_ai["MeanBpp"], jpeg_ai["Accuracy"] * 100,
                      marker="o", color=JPEG_AI_COLOR, label=f"JPEG AI, cloud {cloud_name}")
            axis.fill_between(jpeg_ai["MeanBpp"], jpeg_ai["AccuracyCI95Low"] * 100,
                              jpeg_ai["AccuracyCI95High"] * 100, color=JPEG_AI_COLOR, alpha=0.2)
            if not fixed_ai.empty:
                axis.plot(fixed_ai["MeanBpp"], fixed_ai["Accuracy"] * 100, "s",
                          color=JPEG_AI_COLOR, fillstyle="none", label="JPEG AI, fixed target bpp")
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
    set_bpp_axis(bpp_axis)
    quality_axis.set_xlabel("JPEG quality")
    quality_axis.invert_xaxis()
    bpp_axis.legend(loc="lower right")
    quality_axis.legend(loc="lower left")
    bpp_path = plot_output / "accuracy_vs_bpp.png"
    quality_path = plot_output / "accuracy_vs_quality.png"
    figures = [(bpp_figure, bpp_path), (quality_figure, quality_path)]
    bpp_limit = "" if max_bpp is None else f", compressed variants ≤ {max_bpp:g} bpp"
    for figure, _ in figures:
        figure.suptitle(
            f"Edge vs cloud accuracy on identical {width}x{height} device frames\n"
            f"(n={int(edge_rows['Images'].iloc[0])}{bpp_limit})"
        )
    if has_fidelity:
        fidelity_figure, axes = plt.subplots(1, 2, figsize=(11, 6.2))
        raw_bpp = raw["MeanBpp"]
        for axis, column, label in zip(axes, ("MeanPSNR", "MeanSSIM"), ("PSNR (dB)", "SSIM")):
            if max_bpp is None:
                axis.axvline(raw_bpp, color=CLOUD_RAW_COLOR, linestyle=":",
                             label=f"RAW frame, {raw_bpp:g} bpp (reference)")
            for data, color, codec in ((jpeg, CLOUD_COLOR, "jpge"), (jpeg_ai, JPEG_AI_COLOR, "JPEG AI")):
                if not data.empty:
                    ordered = data.sort_values("MeanBpp")
                    axis.plot(ordered["MeanBpp"], ordered[column], "o-", color=color, label=codec)
            if not fixed_ai.empty:
                axis.plot(fixed_ai["MeanBpp"], fixed_ai[column], "s",
                          color=JPEG_AI_COLOR, fillstyle="none", label="JPEG AI, fixed target bpp")
            set_bpp_axis(axis)
            axis.set_ylabel(label)
            axis.grid(True, alpha=0.3)
        if max_bpp is None:
            axes[0].annotate("PSNR = ∞\n(no error)", xy=(raw_bpp, 1), xycoords=("data", "axes fraction"),
                             xytext=(-6, -6), textcoords="offset points", ha="right", va="top",
                             color=CLOUD_RAW_COLOR)
            axes[1].plot(raw_bpp, 1.0, "*", markersize=12, color=CLOUD_RAW_COLOR,
                         label="RAW frame, SSIM = 1")
        else:
            axes[0].annotate(f"RAW frame ({raw_bpp:g} bpp, off-axis): PSNR = ∞", xy=(0.02, 0.98),
                             xycoords="axes fraction", ha="left", va="top", color=CLOUD_RAW_COLOR)
            axes[1].axhline(1.0, color=CLOUD_RAW_COLOR, linestyle=":",
                            label=f"RAW frame ({raw_bpp:g} bpp, off-axis): SSIM = 1")
        for axis in axes:
            axis.legend(loc="lower right", fontsize="small")
        fidelity_figure.suptitle(
            f"Reconstruction fidelity against the uncompressed {width}x{height} receiver frame "
            f"(mean of n={int(raw['Images'])} images{bpp_limit})"
        )
        fidelity_figure.text(0.015, 0.02, FIDELITY_CAPTION, ha="left", va="bottom",
                             fontsize=8.5, wrap=True)
        figures.append((fidelity_figure, plot_output / "fidelity_vs_bpp.png"))
    for figure, path in figures:
        figure.tight_layout(rect=(0, 0.19, 1, 1) if path.name == "fidelity_vs_bpp.png" else None)
        figure.savefig(path, dpi=200)
    if show:
        plt.show()
    for figure, _ in figures:
        plt.close(figure)
    return bpp_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Saved comparison run directory")
    parser.add_argument("--edge-model", action="append", dest="edge_models", metavar="NAME",
                        help="Plot only this edge model; repeat to select multiple models")
    parser.add_argument("--plot-output", type=Path,
                        help="Directory for figures; defaults to the metrics directory")
    parser.add_argument("--max-bpp", type=float, metavar="BPP",
                        help="Plot only compressed variants at or below this achieved bpp")
    parser.add_argument("--show", action="store_true")
    arguments = parser.parse_args()
    bpp_path = plot_results(
        arguments.output, arguments.show,
        edge_models=arguments.edge_models, plot_output=arguments.plot_output, max_bpp=arguments.max_bpp,
    )
    print(bpp_path)
    print(bpp_path.with_name("accuracy_vs_quality.png"))
