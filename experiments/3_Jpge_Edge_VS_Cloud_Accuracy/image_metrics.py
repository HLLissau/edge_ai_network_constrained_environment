"""Full-reference image quality metrics (numpy/scipy only)."""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np
from scipy.ndimage import gaussian_filter

SSIM_SIGMA = 1.5
SSIM_K1, SSIM_K2 = 0.01, 0.03


def psnr(reference: np.ndarray, test: np.ndarray) -> float:
    """PSNR in dB over all channels of two uint8 images; infinite for identical images."""
    error = np.mean((reference.astype(np.float64) - test.astype(np.float64)) ** 2)
    return float("inf") if error == 0 else float(10.0 * np.log10(255.0 ** 2 / error))


def ssim(reference: np.ndarray, test: np.ndarray) -> float:
    """Mean SSIM (Wang et al. 2004: 11x11 Gaussian window, sigma 1.5) averaged over colour channels."""
    reference = reference.astype(np.float64)
    test = test.astype(np.float64)
    c1, c2 = (SSIM_K1 * 255.0) ** 2, (SSIM_K2 * 255.0) ** 2

    def blur(image: np.ndarray) -> np.ndarray:
        return gaussian_filter(image, SSIM_SIGMA, truncate=3.5, mode="reflect")

    scores = []
    for channel in range(reference.shape[-1]):
        x, y = reference[..., channel], test[..., channel]
        mean_x, mean_y = blur(x), blur(y)
        var_x = blur(x * x) - mean_x ** 2
        var_y = blur(y * y) - mean_y ** 2
        covariance = blur(x * y) - mean_x * mean_y
        local = ((2 * mean_x * mean_y + c1) * (2 * covariance + c2)) / (
            (mean_x ** 2 + mean_y ** 2 + c1) * (var_x + var_y + c2)
        )
        scores.append(local.mean())
    return float(np.mean(scores))


def add_fidelity(records: list[dict], references: Iterable[np.ndarray], images: Iterable[np.ndarray]) -> dict:
    """Store per-image PSNR/SSIM in `records` and return MeanPSNR (finite values only) and MeanSSIM."""
    pairs = list(zip(references, images))
    if len(pairs) != len(records):
        raise ValueError("Reference and image counts must match the records")
    for record, (reference, image) in zip(records, pairs):
        if reference.shape != image.shape:
            raise ValueError(f"Shape mismatch {reference.shape} vs {image.shape}")
        value = psnr(reference, image)
        record["psnr"] = value if math.isfinite(value) else None
        record["ssim"] = ssim(reference, image)
    return mean_fidelity(records)


def mean_fidelity(records: list[dict]) -> dict:
    finite = [record["psnr"] for record in records if record.get("psnr") is not None]
    return {
        "MeanPSNR": float(np.mean(finite)) if finite else math.nan,
        "MeanSSIM": float(np.mean([record["ssim"] for record in records])),
    }
