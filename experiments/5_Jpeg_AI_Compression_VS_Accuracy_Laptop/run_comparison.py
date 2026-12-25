"""Compress configured dataset frames with JPEG AI and classify reconstructions on the laptop."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from pathlib import Path
from typing import TypedDict

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "3_Jpge_Edge_VS_Cloud_Accuracy"))
sys.path.insert(0, str(ROOT / "experiments"))

import jpeg_ai_codec  # noqa: E402
import run_experiment as exp3  # noqa: E402
from common.experiment_settings import add_output_arguments, class_names, effective_settings, prepare_output, setting_path  # noqa: E402
from image_metrics import add_fidelity  # noqa: E402
from jpeg_ai_codec import Job, JpegAiCodec  # noqa: E402

OUTPUT_BASE = HERE / "output"
DEFAULT_TARGETS = [4, 8, 16]


class Experiment3Target(TypedDict):
    quality: int
    mean_bpp: float
    target_bpp: float


def bpp_target(value: str) -> int:
    """Parse bits per pixel into the reference encoder's hundredths-of-bpp units."""
    try:
        bpp = Decimal(value)
        scaled = bpp * 100
        if not bpp.is_finite() or scaled < 1 or scaled != scaled.to_integral_value():
            raise ValueError
        return int(scaled)
    except (InvalidOperation, ValueError):
        raise argparse.ArgumentTypeError("Bitrate must be positive and a multiple of 0.01 bpp") from None


def load_experiment3_targets(path: Path) -> list[Experiment3Target]:
    """Read jpge mean bitrates, rounding to the JPEG AI encoder's 0.01-bpp steps."""
    targets: list[Experiment3Target] = []
    seen_qualities: set[int] = set()
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        if "Variant" not in fields or not ({"MeanBpp", "MeanBytes"} & fields):
            raise ValueError(f"{path}: expected Variant and MeanBpp or MeanBytes columns")
        for row in reader:
            match = re.fullmatch(r"cloud_q(\d+)", row.get("Variant") or "")
            if not match:
                continue
            quality = int(match.group(1))
            if quality in seen_qualities:
                raise ValueError(f"{path}: duplicate jpge quality {quality}")
            seen_qualities.add(quality)
            field = "MeanBpp" if "MeanBpp" in fields else "MeanBytes"
            try:
                value = Decimal(row[field])
                if not value.is_finite() or value <= 0:
                    raise ValueError
                mean_bpp = value if field == "MeanBpp" else value * 8 / (exp3.FRAME_SIZE * exp3.FRAME_SIZE)
                target = mean_bpp.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
                if target < Decimal("0.01"):
                    raise ValueError
            except (InvalidOperation, ValueError, TypeError) as error:
                raise ValueError(f"{path}: invalid {field} for cloud_q{quality}") from error
            targets.append({"quality": quality, "mean_bpp": float(mean_bpp), "target_bpp": float(target)})
    if not targets:
        raise ValueError(f"{path}: no jpge cloud_q<quality> rows found")
    return targets


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    add_output_arguments(parser)
    bitrate = parser.add_mutually_exclusive_group()
    bitrate.add_argument("--jpeg-ai-bpp", type=bpp_target, nargs="+",
                         metavar="BPP", help="Target bitrates in bits per pixel (default: 0.04 0.08 0.16)")
    bitrate.add_argument("--experiment3-metrics", type=Path, metavar="CSV",
                         help="Use rounded mean jpge bitrates from Experiment 3's metrics.csv")
    parser.add_argument("--limit-per-class", type=exp3.positive_integer,
                        help="Use at most this many images per class, as in Experiment 3")
    parser.add_argument("--batch-size", type=exp3.positive_integer, default=64)
    parser.add_argument("--jpeg-ai-parallel", type=exp3.positive_integer, default=8)
    parser.add_argument("--jpeg-ai-repo", type=Path, default=jpeg_ai_codec.DEFAULT_REPO)
    parser.add_argument("--jpeg-ai-image", default=jpeg_ai_codec.DEFAULT_IMAGE)
    parser.add_argument("--jpeg-ai-cache", type=Path, metavar="DIR",
                        help="JPEG AI work directory to reuse, e.g. another run's jpeg_ai folder "
                             "(default: OUTPUT/jpeg_ai)")
    args = parser.parse_args(argv)

    settings = effective_settings(args.settings)
    names = class_names(settings)
    args.input = args.input or setting_path(settings["dataset"])
    experiment3_targets = load_experiment3_targets(args.experiment3_metrics) if args.experiment3_metrics else None
    if experiment3_targets is not None:
        targets = sorted({bpp_target(str(item["target_bpp"])) for item in experiment3_targets})
        if len(targets) < len(experiment3_targets):
            print("Some jpge qualities round to the same JPEG AI target; each target runs once.", flush=True)
    else:
        targets = sorted(set(args.jpeg_ai_bpp if args.jpeg_ai_bpp is not None else DEFAULT_TARGETS))

    samples = exp3.discover_samples(args.input.resolve(), settings)
    if args.limit_per_class is not None:
        selected, counts = [], Counter()
        for path, label in samples:
            if counts[label] < args.limit_per_class:
                selected.append((path, label))
                counts[label] += 1
        samples = selected

    frames = [exp3.make_frame(path) for path, _ in samples]
    keys = [f"{path.parent.name}_{path.stem}_{hashlib.sha256(frame).hexdigest()}"
            for (path, _), frame in zip(samples, frames)]
    if len(set(keys)) != len(keys):
        raise ValueError("Image names and frames must be unique within each class")
    sources = {key: exp3.receiver_rgb(frame) for key, frame in zip(keys, frames)}
    jobs = [Job(f"bpp{target}/{key}", key, target) for target in targets for key in keys]

    cloud = exp3.CloudModel(args.batch_size, settings)
    args.output = prepare_output(args, OUTPUT_BASE)
    results_dir = args.output / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    cache = (args.jpeg_ai_cache or args.output / "jpeg_ai").resolve()
    codec = JpegAiCodec(cache, args.jpeg_ai_repo, args.jpeg_ai_image, args.jpeg_ai_parallel)
    codec.ensure(sources, jobs)
    jobs_by_name = {job.name: job for job in jobs}
    metrics = []
    for target in targets:
        name = f"jpegai_bpp{target}"
        group = [codec.load(jobs_by_name[f"bpp{target}/{key}"]) for key in keys]
        predictions = cloud.predict(result.reconstruction for result in group)
        if len(predictions) != len(samples):
            raise ValueError("Laptop prediction count does not match the input image count")
        records = exp3.records_for(samples, predictions, [result.bits_bytes for result in group], names)
        fidelity = add_fidelity(records, (sources[key] for key in keys), (result.reconstruction for result in group))
        del group
        (results_dir / f"{name}.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
        metric = exp3.summarize(name, "cloud", target / 100, records)
        metric["MeanBpp"] = metric["MeanBytes"] * 8 / (exp3.FRAME_SIZE * exp3.FRAME_SIZE)
        metric.update(fidelity)
        metrics.append(metric)
        print(f"  {name}: accuracy {metric['Accuracy']:.4f}, achieved {metric['MeanBpp']:.4f} bpp, "
              f"PSNR {metric['MeanPSNR']:.2f} dB, SSIM {metric['MeanSSIM']:.4f}", flush=True)

    with (args.output / "metrics.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(metrics[0]))
        writer.writeheader()
        writer.writerows(metrics)

    import tensorflow as tf

    metadata = {
        "dataset": str(args.input.resolve()),
        "images": len(samples),
        "qualities": [target / 100 for target in targets],
        "quality_units": "target bits per pixel",
        "limit_per_class": args.limit_per_class,
        "frame": {
            "definition": "aspect-preserving bilinear cover resize + centre crop (ImageWoofTraining/frames.py)",
            "width": exp3.FRAME_SIZE, "height": exp3.FRAME_SIZE,
            "format": "RGB565 big-endian", "raw_bytes": exp3.FRAME_SIZE * exp3.FRAME_SIZE * 2,
        },
        "cloud": {
            **cloud.identity,
            "tensorflow": tf.__version__,
        },
        "jpeg_ai": {
            "reference_software": "https://gitlab.com/wg1/jpeg-ai/jpeg-ai-reference-software",
            "repository": str(args.jpeg_ai_repo.resolve()),
            "docker_image": args.jpeg_ai_image,
            "profile": "simple (cfg/tools_off.json + cfg/profiles/simple.json)",
            "device": "CPU",
            "parallel_processes": args.jpeg_ai_parallel,
            "work_dir": str(cache),
        },
        "fragment_payload_bytes": exp3.FRAGMENT_PAYLOAD,
    }
    if experiment3_targets is not None:
        metadata["jpeg_ai"]["experiment3_metrics"] = str(args.experiment3_metrics.resolve())
        metadata["jpeg_ai"]["experiment3_targets"] = experiment3_targets
    (args.output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Experiment complete: {args.output.resolve()}")


if __name__ == "__main__":
    main()
