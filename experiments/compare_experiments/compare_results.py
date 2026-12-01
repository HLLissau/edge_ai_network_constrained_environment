"""Compare saved Experiment 3 and JPEG AI results on their common images."""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import posixpath
import re
import sys
from pathlib import Path

import pandas as pd
from scipy.stats import binomtest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "3_Jpge_Edge_VS_Cloud_Accuracy"))
sys.path.insert(0, str(ROOT / "experiments"))
from experiment_metrics import summarize  # noqa: E402
from experiment_settings import add_output_arguments, prepare_output  # noqa: E402
from image_metrics import mean_fidelity  # noqa: E402
from imagewoof_resnet50.imagewoof_classes import IMAGEWOOF_CLASSES  # noqa: E402
from plot_results import plot_results  # noqa: E402


def image_key(image: str, dataset: str) -> str:
    """Identify an image relative to its run's recorded dataset root."""
    root = posixpath.normpath(dataset.replace("\\", "/")).rstrip("/")
    path = posixpath.normpath(image.replace("\\", "/"))
    if not path.startswith(root + "/"):
        raise ValueError(f"Image {image!r} is not under dataset {dataset!r}")
    return path[len(root) + 1:]


def load_run(directory: Path, source: str) -> tuple[dict, list[tuple[dict, dict[str, dict]]]]:
    metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
    if not isinstance(metadata.get("dataset"), str) or not metadata["dataset"]:
        raise ValueError(f"{directory}: metadata is missing the dataset root")
    metrics = pd.read_csv(directory / "metrics.csv")
    if not {"Variant", "Model", "Quality", "Images"} <= set(metrics.columns):
        raise ValueError(f"{directory}: metrics.csv is missing required columns")
    variants = []
    for row in metrics.to_dict("records"):
        name = row["Variant"]
        allowed = (r"(?:edge_[A-Za-z0-9_.-]+_raw|edge_raw|cloud_raw|cloud_q\d+)"
                   if source == "experiment3" else r"jpegai_(?:bpp|q)\d+")
        if not isinstance(name, str) or not re.fullmatch(allowed, name):
            continue
        path = directory / "results" / f"{name}.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        indexed = {}
        for record in records:
            key = image_key(record["image"], metadata["dataset"])
            if key in indexed:
                raise ValueError(f"{path}: duplicate image {key}")
            if not isinstance(record.get("size_bytes"), int) or record["size_bytes"] < 0:
                raise ValueError(f"{path}: invalid size for {key}")
            if not isinstance(record.get("true_label"), str) or not isinstance(record.get("prediction"), str):
                raise ValueError(f"{path}: invalid labels for {key}")
            indexed[key] = record
        if not indexed or len(indexed) != int(row["Images"]):
            raise ValueError(f"{path}: record count does not match metrics.csv")
        variants.append((row, indexed))
    names = [row["Variant"] for row, _ in variants]
    if not names or len(names) != len(set(names)):
        raise ValueError(f"{directory}: no supported variants or duplicate variant names")
    if source == "experiment3" and (
        "cloud_raw" not in names or not any(name.startswith("edge_") for name in names)
        or not any(name.startswith("cloud_q") for name in names)
    ):
        raise ValueError(f"{directory}: expected edge, raw cloud and jpge variants")
    return metadata, variants


def compare(experiment3: Path, jpeg_ai: Path, output: Path, show: bool = False) -> None:
    if output.resolve() in {experiment3.resolve(), jpeg_ai.resolve()}:
        raise ValueError("Comparison output must be separate from input experiment directories")
    meta3, variants3 = load_run(experiment3, "experiment3")
    meta_ai, variants_ai = load_run(jpeg_ai, "jpeg_ai")
    for field in ("width", "height", "format", "definition"):
        left, right = meta3.get("frame", {}).get(field), meta_ai.get("frame", {}).get(field)
        if left is None or left != right:
            raise ValueError(f"Incompatible frame {field}: {left!r} versus {right!r}")
    if any(type(meta3["frame"][key]) is not int or meta3["frame"][key] <= 0
           for key in ("width", "height")):
        raise ValueError("Frame width and height must be positive integers")
    model3 = meta3.get("cloud", {}).get("model")
    model_ai = meta_ai.get("cloud", {}).get("model")
    if not model3 or model3 != model_ai:
        raise ValueError("Incompatible or missing cloud model metadata")
    cloud3, cloud_ai = meta3["cloud"], meta_ai["cloud"]
    identity_fields = ("class_names", "imagenet_indices", "model_sha256", "preprocessing", "output")
    identity3 = {key: cloud3[key] for key in identity_fields if key in cloud3}
    identity_ai = {key: cloud_ai[key] for key in identity_fields if key in cloud_ai}
    if model3 == "Keras classifier" and (
        set(identity3) != {"class_names", "model_sha256", "preprocessing", "output"} or
        set(identity_ai) != {"class_names", "model_sha256", "preprocessing", "output"}
    ):
        raise ValueError("Missing custom cloud model identity or class order")
    if model3 == "Keras classifier":
        for identity in (identity3, identity_ai):
            names, digest = identity["class_names"], identity["model_sha256"]
            if (not isinstance(names, list) or not names or
                    any(not isinstance(name, str) or not name for name in names) or
                    len(names) != len(set(names)) or not isinstance(digest, str) or
                    not re.fullmatch(r"[a-f0-9]{64}", digest) or
                    identity["preprocessing"] not in ("resnet50", "unit_range", "none") or
                    identity["output"] not in ("logits", "probabilities")):
                raise ValueError("Invalid custom cloud model identity")
    if identity3 != identity_ai:
        legacy_identity = {
            "class_names": [name for _, _, name in IMAGEWOOF_CLASSES],
            "imagenet_indices": [index for index, _, _ in IMAGEWOOF_CLASSES],
        }
        legacy_model = "Keras ResNet50 ImageNet weights, output restricted to the 10 ImageWoof classes"
        if not (model3 == legacy_model and {bool(identity3), bool(identity_ai)} == {False, True}
                and (identity3 or identity_ai) == legacy_identity):
            raise ValueError("Incompatible cloud model identity or class order")

    variants = [("experiment3", row, records) for row, records in variants3]
    variants += [("jpeg_ai", row, records) for row, records in variants_ai]
    common = set.intersection(*(set(records) for _, _, records in variants))
    if not common:
        raise ValueError("No common images across all variants")
    keys = sorted(common)
    for key in keys:
        labels = {records[key]["true_label"] for _, _, records in variants}
        if len(labels) != 1:
            raise ValueError(f"Conflicting ground-truth labels for {key}")
    if any(len(records) != len(common) for _, _, records in variants):
        print(f"Using {len(common)} common images; other images were excluded.", flush=True)

    combined = []
    has_fidelity = all(
        "ssim" in records[key]
        for _, row, records in variants if row["Variant"].startswith(("cloud_q", "jpegai_"))
        for key in keys
    )
    for source, row, records in variants:
        quality = None if pd.isna(row["Quality"]) else row["Quality"]
        if source == "jpeg_ai" and row["Variant"].startswith("jpegai_bpp") and quality is None:
            quality = int(row["Variant"].removeprefix("jpegai_bpp")) / 100
        metric = summarize(row["Variant"], row["Model"], quality, [records[key] for key in keys])
        metric["MeanBpp"] = (
            metric["MeanBytes"] * 8 / (meta3["frame"]["width"] * meta3["frame"]["height"])
            if row["Variant"].startswith(("cloud_", "jpegai_")) else ""
        )
        if has_fidelity and row["Variant"].startswith(("cloud_q", "jpegai_")):
            metric.update(mean_fidelity([records[key] for key in keys]))
        metric["Source"] = source
        metric["QualityUnits"] = (
            "target bpp" if row["Variant"].startswith("jpegai_bpp") else
            "matched jpge quality (per-image target)" if source == "jpeg_ai" else
            "jpge quality" if row["Variant"].startswith("cloud_q") else ""
        )
        if isinstance(row.get("Backend"), str):
            metric["Backend"] = row["Backend"]
        combined.append(metric)

    paired = []
    for (source_a, row_a, records_a), (source_b, row_b, records_b) in itertools.combinations(variants, 2):
        only_a = sum(records_a[key]["prediction"] == records_a[key]["true_label"]
                     and records_b[key]["prediction"] != records_b[key]["true_label"] for key in keys)
        only_b = sum(records_b[key]["prediction"] == records_b[key]["true_label"]
                     and records_a[key]["prediction"] != records_a[key]["true_label"] for key in keys)
        discordant = only_a + only_b
        paired.append({
            "SourceA": source_a, "VariantA": row_a["Variant"], "SourceB": source_b, "VariantB": row_b["Variant"],
            "Images": len(keys), "OnlyACorrect": only_a, "OnlyBCorrect": only_b,
            "McNemarPValue": float(binomtest(only_a, discordant, 0.5).pvalue) if discordant else 1.0,
        })

    output.mkdir(parents=True, exist_ok=True)
    with (output / "metrics.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(dict.fromkeys(k for row in combined for k in row)))
        writer.writeheader()
        writer.writerows(combined)
    with (output / "paired_statistics.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(paired[0]))
        writer.writeheader()
        writer.writerows(paired)
    metadata = {
        "experiment3": str(experiment3.resolve()), "jpeg_ai": str(jpeg_ai.resolve()),
        "cloud": cloud3,
        "frame": meta3["frame"],
        "matched_images": len(keys),
        "input_counts": {f"{source}:{row['Variant']}": len(records) for source, row, records in variants},
        "image_matching": "dataset-relative paths; identical image content is assumed",
        "multiple_comparisons_correction": "none",
    }
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    plot_results(output, show=show)
    print(f"Comparison complete: {output.resolve()}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment3", type=Path, required=True, help="Experiment 3 output directory")
    parser.add_argument("--jpeg-ai", type=Path, required=True, help="JPEG AI output directory")
    add_output_arguments(parser)
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args(argv)
    if args.output is not None and args.output.resolve() in {args.experiment3.resolve(), args.jpeg_ai.resolve()}:
        parser.error("Comparison output must be separate from input experiment directories")
    args.output = prepare_output(args, HERE / "output")
    compare(args.experiment3, args.jpeg_ai, args.output, args.show)


if __name__ == "__main__":
    main()
