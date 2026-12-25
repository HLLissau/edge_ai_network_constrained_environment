"""Calculate PSNR/SSIM after an Experiment 3 run, without running inference."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

SSIM_SIGMA = 1.5
SSIM_K1, SSIM_K2 = 0.01, 0.03


def decode_jpeg(data: bytes) -> np.ndarray:
    with Image.open(io.BytesIO(data)) as image:
        array = np.asarray(image.convert("RGB"), dtype=np.uint8)
    if array.shape != (224, 224, 3):
        raise ValueError(f"Unexpected decoded JPEG shape {array.shape}")
    return array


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


def main() -> None:
    from run_experiment import load_predictions
    from common.edge_frames import make_frame, receiver_rgb

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Completed Experiment 3 run directory")
    args = parser.parse_args()
    run = args.source.resolve()
    metadata = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
    source = Path(metadata["experiment2"])
    source_metadata = json.loads((source / "metadata.json").read_text(encoding="utf-8"))
    if source_metadata.get("pipeline") != "rgb565_jpge_v1" or source_metadata.get("complete") is not True:
        raise ValueError(f"Not a completed device-frame Experiment 2 run: {source}")
    manifest_data = (source / "frames.json").read_bytes()
    if hashlib.sha256(manifest_data).hexdigest() != source_metadata["frames_sha256"]:
        raise ValueError("Experiment 2 frame manifest has changed")
    manifest = {Path(row["image"]).resolve(): row for row in json.loads(manifest_data)}
    raw = json.loads((run / "results" / "cloud_raw.json").read_text(encoding="utf-8"))
    if not raw or len(raw) != metadata["images"]:
        raise ValueError("Experiment 3 frame count does not match its metadata")
    references = {}
    for row in raw:
        path = Path(row["image"]).resolve()
        item = manifest.get(path)
        if item is None or item["label"] != row["true_label"] or path in references:
            raise ValueError(f"Missing, duplicate or mismatched frame: {path}")
        frame = make_frame(path)
        if hashlib.sha256(frame).hexdigest() != item["frame_sha256"]:
            raise ValueError(f"Frame differs from Experiment 2: {path}")
        references[path] = receiver_rgb(frame)
    with (run / "metrics.csv").open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        metrics: list[dict[str, str | float]] = [dict(row) for row in reader]
        fieldnames = list(reader.fieldnames or [])
    for name in ("MeanPSNR", "MeanSSIM"):
        if name not in fieldnames:
            fieldnames.append(name)
    dataset = Path(metadata["dataset"])
    for quality in metadata["qualities"]:
        variant = f"cloud_q{quality}"
        matching = [row for row in metrics if row["Variant"] == variant]
        if len(matching) != 1:
            raise ValueError(f"Expected exactly one {variant} row in metrics.csv")
        print(f"Calculating PSNR/SSIM for JPEG quality {quality}...", flush=True)
        result_path = run / "results" / f"{variant}.json"
        records = json.loads(result_path.read_text(encoding="utf-8"))
        paths = [Path(row["image"]).resolve() for row in records]
        if len(paths) != len(references) or set(paths) != set(references):
            raise ValueError(f"{variant} images differ from cloud_raw")
        labels = [row["true_label"] for row in records]
        jpeg_paths = [source / "compressed" / f"quality_{quality}"
                      / path.relative_to(dataset).with_suffix(".jpg") for path in paths]
        _, digests = load_predictions(
            source / "results" / f"quality_{quality}.json", jpeg_paths, labels,
            source_metadata["cloud"]["class_names"], True,
            source_metadata["results_sha256"][f"quality_{quality}"])
        encoded = [path.read_bytes() for path in jpeg_paths]
        for path, data, digest in zip(jpeg_paths, encoded, digests):
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"JPEG differs from the classified image: {path}")
        matching[0].update(add_fidelity(records, (references[path] for path in paths),
                                       (decode_jpeg(data) for data in encoded)))
        result_path.write_text(json.dumps(records, indent=1), encoding="utf-8")
    with (run / "metrics.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(metrics)
    metadata["cloud"]["fidelity_decoder"] = f"Pillow {Image.__version__}"
    (run / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Image-quality metrics saved: {run}", flush=True)


if __name__ == "__main__":
    main()
