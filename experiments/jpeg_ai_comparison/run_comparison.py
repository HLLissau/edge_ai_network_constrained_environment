"""Compress ImageWoof frames with JPEG AI and classify reconstructions on the laptop."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "compression_experiment_3"))

import jpeg_ai_codec  # noqa: E402
import run_experiment as exp3  # noqa: E402
from jpeg_ai_codec import Job, JpegAiCodec  # noqa: E402

DEFAULT_OUTPUT = HERE / "output" / "jpeg_ai"
DEFAULT_TARGETS = [4, 8, 16]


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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=exp3.DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--jpeg-ai-bpp", type=bpp_target, nargs="+", default=DEFAULT_TARGETS,
                        metavar="BPP", help="Target bitrates in bits per pixel (default: 0.04 0.08 0.16)")
    parser.add_argument("--limit-per-class", type=exp3.positive_integer,
                        help="Use at most this many images per class, as in Experiment 3")
    parser.add_argument("--batch-size", type=exp3.positive_integer, default=64)
    parser.add_argument("--jpeg-ai-parallel", type=exp3.positive_integer, default=8)
    parser.add_argument("--jpeg-ai-repo", type=Path, default=jpeg_ai_codec.DEFAULT_REPO)
    parser.add_argument("--jpeg-ai-image", default=jpeg_ai_codec.DEFAULT_IMAGE)
    args = parser.parse_args(argv)

    samples = exp3.discover_samples(args.input.resolve())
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
    targets = sorted(set(args.jpeg_ai_bpp))
    jobs = [Job(f"bpp{target}/{key}", key, target) for target in targets for key in keys]

    results_dir = args.output / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    codec = JpegAiCodec(args.output / "jpeg_ai", args.jpeg_ai_repo, args.jpeg_ai_image, args.jpeg_ai_parallel)
    results = codec.run(sources, jobs)
    cloud = exp3.CloudModel(args.batch_size)
    metrics = []
    for target in targets:
        name = f"jpegai_bpp{target}"
        group = [results[f"bpp{target}/{key}"] for key in keys]
        predictions = cloud.predict(result.reconstruction for result in group)
        if len(predictions) != len(samples):
            raise ValueError("Laptop prediction count does not match the input image count")
        records = exp3.records_for(samples, predictions, [result.bits_bytes for result in group])
        (results_dir / f"{name}.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
        metric = exp3.summarize(name, "cloud", target / 100, records)
        metrics.append(metric)
        print(f"  {name}: accuracy {metric['Accuracy']:.4f}, mean bytes {metric['MeanBytes']:.0f}", flush=True)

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
            "model": "Keras ResNet50 ImageNet weights, output restricted to the 10 ImageWoof classes",
            "tensorflow": tf.__version__,
        },
        "jpeg_ai": {
            "reference_software": "https://gitlab.com/wg1/jpeg-ai/jpeg-ai-reference-software",
            "repository": str(args.jpeg_ai_repo.resolve()),
            "docker_image": args.jpeg_ai_image,
            "profile": "simple (cfg/tools_off.json + cfg/profiles/simple.json)",
            "device": "CPU",
            "parallel_processes": args.jpeg_ai_parallel,
        },
        "fragment_payload_bytes": exp3.FRAGMENT_PAYLOAD,
    }
    (args.output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Experiment complete: {args.output.resolve()}")


if __name__ == "__main__":
    main()
