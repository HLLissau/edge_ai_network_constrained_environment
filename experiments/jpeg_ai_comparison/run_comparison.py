"""Three-way comparison of how an ESP32-S3 can get a classification to the receiver over LoRa.

Arm 1  edge inference on the uncompressed 224x224 RGB565 frame (on a usb_infer board with --edge-device,
       otherwise desktop TFLite emulation); only the tiny result packet is sent.
Arm 2  capture -> firmware jpge JPEG at several qualities -> cloud ResNet-50 (Experiment 3).
Arm 3  capture -> JPEG AI (reference software, Docker, CPU, Simple profile) -> cloud ResNet-50.

JPEG AI cannot run on the ESP32-S3: arm 3 is a laptop emulation of what a hypothetical device-side encoder would
send. It is run at the byte size of every image's jpge JPEG (paired comparison) and at fixed low bitrates below
what jpge can reach. Every variant reports accuracy, bytes, LoRa time-on-air and PSNR/SSIM.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import platform
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for path in (HERE, ROOT / "experiments/compression_experiment_3"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import jpeg_ai_codec  # noqa: E402
import lora_toa  # noqa: E402
import run_experiment as exp3  # noqa: E402
from image_metrics import psnr, ssim  # noqa: E402
from jpeg_ai_codec import Job, JpegAiCodec  # noqa: E402

DEFAULT_OUTPUT = HERE / "output/poc"
QUALITIES = [50, 30, 20, 15, 10, 7, 5, 3]
JPEG_AI_BPP = [0.04, 0.08, 0.16]  # roughly 250 B, 500 B and 1 kB per 224x224 frame: below jpge's floor
SPREADING_FACTORS = (7, 12)
CAVEATS = [
    "JPEG AI runs on the laptop (Docker, CPU); the ESP32-S3 cannot run it, so arm 3 shows what a hypothetical "
    "device-side encoder would transmit, not a realisable system.",
    "Time-on-air counts only image-data fragments (arm 1: the single result packet); handshake, ACKs and "
    "retransmissions are excluded. The wall-clock figure applies the firmware's 9 % duty cycle.",
    "Cloud variants have no downlink; arm 1 needs none either, so uplink bytes are the fair comparison.",
    "JPEG AI is bitrate-matched by the reference software's own rate control, so achieved bytes deviate from the "
    "target; plots and tables use the achieved bytes.",
    "Small proof-of-concept subset: read the Wilson intervals and paired McNemar p-values, not point accuracies.",
]


def select_subset(samples: list[tuple[Path, str]], count: int | None) -> list[tuple[Path, str]]:
    """Deterministic class-stratified subset: the first `count // 10` images (by path) of every class."""
    if count is None:
        return list(samples)
    by_label: dict[str, list] = {label: [] for label in exp3.BREEDS}
    for sample in samples:
        by_label[sample[1]].append(sample)
    base, extra = divmod(count, len(by_label))
    selected = []
    for index, label in enumerate(exp3.BREEDS):
        quota = base + (1 if index < extra else 0)
        if len(by_label[label]) < quota:
            raise ValueError(f"Class {label} has {len(by_label[label])} images, {quota} requested")
        selected.extend(by_label[label][:quota])
    return sorted(selected, key=lambda sample: sample[0])


def source_key(path: Path) -> str:
    return f"{path.parent.name}_{path.stem}"


def mean_timing(values) -> float:
    """Mean of the valid (positive) timings; the reference timer can report a missing one (NaN)."""
    valid = [value for value in values if not np.isnan(value)]
    return float(np.mean(valid)) if valid else float("nan")


def bpp_to_target(bpp: float) -> int:
    return max(1, round(bpp * 100))


def build_jobs(keys: list[str], jpge_sizes: dict[int, list[int]], fixed_targets: list[int]) -> list[Job]:
    """JPEG AI jobs: one per image at the byte size of its jpge JPEG for each quality, plus fixed bitrates."""
    jobs = []
    for quality, sizes in jpge_sizes.items():
        jobs.extend(Job(f"q{quality}/{key}", key, jpeg_ai_codec.target_bpp_x100(size)) for key, size in zip(keys, sizes))
    for target in fixed_targets:
        jobs.extend(Job(f"bpp{target}/{key}", key, target) for key in keys)
    return jobs


def airtime_metrics(records: list[dict], *, result_only: bool) -> dict:
    """Mean per-image LoRa time-on-air and duty-cycle-limited transfer time at SF7 and SF12."""
    metric = {}
    for sf in SPREADING_FACTORS:
        if result_only:
            seconds = [lora_toa.packet_airtime_us(sf, record["size_bytes"]) / 1e6 for record in records]
        else:
            seconds = [lora_toa.image_airtime_s(record["size_bytes"], sf) for record in records]
        mean = float(np.mean(seconds))
        metric[f"MeanAirtimeSF{sf}_s"] = mean
        metric[f"MeanDutyCycleSF{sf}_s"] = lora_toa.duty_cycle_transfer_s(mean)
    return metric


def quality_metrics(references: list[np.ndarray], decoded: list[np.ndarray]) -> tuple[dict, list[tuple[float, float]]]:
    scores = [(psnr(reference, image), ssim(reference, image)) for reference, image in zip(references, decoded)]
    finite = [value for value, _ in scores if math.isfinite(value)]
    return {
        "MeanPSNR": float(np.mean(finite)) if finite else math.nan,
        "MeanSSIM": float(np.mean([value for _, value in scores])),
    }, scores


def paired_counts(records_a: list[dict], records_b: list[dict]) -> tuple[int, int, float]:
    """Images only `a` classifies correctly, only `b` does, and the exact McNemar p-value."""
    only_a = only_b = 0
    for a, b in zip(records_a, records_b):
        a_ok, b_ok = a["prediction"] == a["true_label"], b["prediction"] == b["true_label"]
        only_a += a_ok and not b_ok
        only_b += b_ok and not a_ok
    return only_a, only_b, exp3.mcnemar_exact(only_a, only_b)


def annotate_records(records: list[dict], scores: list[tuple[float, float]]) -> None:
    for record, (psnr_db, ssim_value) in zip(records, scores):
        record["psnr"] = psnr_db if math.isfinite(psnr_db) else None
        record["ssim"] = ssim_value


def git_commit(repository: Path) -> str:
    try:
        completed = subprocess.run(["git", "-C", str(repository), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30)
        return completed.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def docker_image_id(docker: str, image: str) -> str:
    try:
        completed = subprocess.run([docker, "image", "inspect", "--format", "{{.Id}}", image], capture_output=True, text=True, timeout=60)
        return completed.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def parse_arguments(argv: list[str] | None) -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, default=exp3.DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--num-images", type=exp3.positive_integer, default=100,
                        help="Class-stratified subset size (default 100 = 10 per class)")
    parser.add_argument("--all-images", action="store_true", help="Use the whole input set instead of --num-images")
    exp3.add_edge_arguments(parser)
    parser.add_argument("--qualities", type=int, nargs="+", default=QUALITIES, help="jpge qualities (2-100)")
    parser.add_argument("--jpeg-ai-bpp", type=float, nargs="*", default=JPEG_AI_BPP,
                        help="Extra fixed JPEG AI targets in bits per pixel (default 0.04 0.08 0.16)")
    parser.add_argument("--skip-jpeg-ai", action="store_true", help="Run only arms 1 and 2")
    parser.add_argument("--jpeg-ai-parallel", type=exp3.positive_integer, default=8,
                        help="Concurrent JPEG AI encode/decode processes (about 0.4 GB RAM and 1 core each)")
    parser.add_argument("--jpeg-ai-repo", type=Path, default=jpeg_ai_codec.DEFAULT_REPO)
    parser.add_argument("--jpeg-ai-image", default=jpeg_ai_codec.DEFAULT_IMAGE)
    parser.add_argument("--batch-size", type=exp3.positive_integer, default=64)
    args = parser.parse_args(argv)
    if any(quality < 2 or quality > 100 for quality in args.qualities):
        parser.error("JPEG qualities must be between 2 and 100 (firmware limit)")
    if any(bpp <= 0 for bpp in args.jpeg_ai_bpp):
        parser.error("--jpeg-ai-bpp values must be positive")
    return parser, args


def main(argv: list[str] | None = None) -> None:
    parser, args = parse_arguments(argv)
    edge_models = exp3.resolve_edge_models(parser, args)
    qualities = sorted(set(args.qualities), reverse=True)
    fixed_targets = sorted({bpp_to_target(bpp) for bpp in args.jpeg_ai_bpp})
    output = args.output
    results_dir = output / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    samples = select_subset(exp3.discover_samples(args.input.resolve()), None if args.all_images else args.num_images)
    keys = [source_key(path) for path, _ in samples]
    if len(set(keys)) != len(keys):
        raise ValueError("Image names are not unique across class folders")
    print(f"{len(samples)} images, {len(set(label for _, label in samples))} classes", flush=True)
    frames = [exp3.make_frame(path) for path, _ in samples]
    references = [exp3.receiver_rgb(frame) for frame in frames]

    metrics: list[dict] = []
    edge_predictions: dict[str, list[str]] = {}
    edge_metadata = []

    # Arm 1: edge inference on the uncompressed frame; the transmitted payload is the result packet.
    for spec in edge_models:
        run = exp3.run_edge_model(spec, frames, args.edge_device, args.threads)
        edge_predictions[spec.slug] = [label for label, _ in run.predictions]
        sizes = [lora_toa.result_packet_bytes(label) for label, _ in run.predictions]
        records = exp3.records_for(samples, run.predictions, sizes)
        variant = "edge_raw" if spec.slug == "edge" else f"edge_{spec.slug}_raw"
        metric = exp3.summarize(variant, spec.name, None, records, {})
        exp3.annotate_edge_run(run, records, metric)
        metric.update(Arm="1_edge_raw", Codec="none (result packet only)", **airtime_metrics(records, result_only=True))
        (results_dir / f"{variant}.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
        metrics.append(metric)
        edge_metadata.append(run.metadata)

    cloud = exp3.CloudModel(args.batch_size)

    def cloud_variant(name: str, quality, records: list[dict], **extra) -> dict:
        (results_dir / f"{name}.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
        metric = exp3.summarize(name, "cloud", quality, records, edge_predictions)
        metric.update(extra)
        print(f"  {name}: accuracy {metric['Accuracy']:.3f}, mean bytes {metric['MeanBytes']:.0f}", flush=True)
        metrics.append(metric)
        return metric

    print("Cloud model on RAW frames...", flush=True)
    raw_records = exp3.records_for(samples, cloud.predict(iter(references)), [len(frame) for frame in frames])
    cloud_variant("cloud_raw", None, raw_records, Arm="ref_cloud_raw", Codec="none (RGB565 frame)",
                  **airtime_metrics(raw_records, result_only=False))

    # Arm 2: jpge at each quality.
    jpge_records: dict[int, list[dict]] = {}
    jpge_sizes: dict[int, list[int]] = {}
    for quality in qualities:
        print(f"Cloud model on jpge quality {quality}...", flush=True)
        encoded = [exp3.jpge_codec.encode_rgb565_be(frame, exp3.FRAME_SIZE, exp3.FRAME_SIZE, quality) for frame in frames]
        decoded = [exp3.decode_jpeg(data) for data in encoded]
        sizes = [len(data) for data in encoded]
        records = exp3.records_for(samples, cloud.predict(iter(decoded)), sizes)
        summary, scores = quality_metrics(references, decoded)
        annotate_records(records, scores)
        cloud_variant(f"cloud_q{quality}", quality, records, Arm="2_cloud_jpeg", Codec="jpge (firmware)",
                      Setting=f"quality {quality}", **summary, **airtime_metrics(records, result_only=False))
        jpge_records[quality], jpge_sizes[quality] = records, sizes
        del decoded

    # Arm 3: JPEG AI at each image's jpge size and at fixed low bitrates.
    jpeg_ai_metadata = {"skipped": True}
    if not args.skip_jpeg_ai:
        codec = JpegAiCodec(output / "jpeg_ai", args.jpeg_ai_repo, args.jpeg_ai_image, args.jpeg_ai_parallel)
        jobs = build_jobs(keys, jpge_sizes, fixed_targets)
        results = codec.run(dict(zip(keys, references)), jobs)
        groups = [(f"jpegai_q{q}", f"q{q}", q, None) for q in qualities] + [
            (f"jpegai_bpp{t}", f"bpp{t}", None, t) for t in fixed_targets
        ]
        for name, prefix, quality, target in groups:
            group = [results[f"{prefix}/{key}"] for key in keys]
            decoded = [result.reconstruction for result in group]
            sizes = [result.bits_bytes for result in group]
            records = exp3.records_for(samples, cloud.predict(iter(decoded)), sizes)
            summary, scores = quality_metrics(references, decoded)
            annotate_records(records, scores)
            extra = {}
            for record, result in zip(records, group):
                record["encode_s"] = None if np.isnan(result.encode_s) else result.encode_s
                record["decode_s"] = None if np.isnan(result.decode_s) else result.decode_s
            if quality is not None:
                matched = jpge_sizes[quality]
                for record, size in zip(records, matched):
                    record["matched_jpge_bytes"] = size
                only_ai, only_jpeg, p_value = paired_counts(records, jpge_records[quality])
                extra.update(
                    Setting=f"matched to jpge q{quality}", MatchedJpgeVariant=f"cloud_q{quality}",
                    MeanSizeRatioToJpge=float(np.mean([r.bits_bytes / m for r, m in zip(group, matched)])),
                    PairedOnlyJpegAiCorrect=only_ai, PairedOnlyJpegCorrect=only_jpeg, PairedMcNemarPValue=p_value,
                )
            else:
                extra.update(Setting=f"fixed {target / 100:g} bpp", TargetBpp=target / 100)
            cloud_variant(
                name, quality, records, Arm="3_cloud_jpeg_ai", Codec="JPEG AI (simple profile, CPU)",
                MeanEncodeS=mean_timing(r.encode_s for r in group), MeanDecodeS=mean_timing(r.decode_s for r in group),
                **extra, **summary, **airtime_metrics(records, result_only=False),
            )
        jpeg_ai_metadata = {
            "skipped": False,
            "reference_software": "https://gitlab.com/wg1/jpeg-ai/jpeg-ai-reference-software",
            "commit": git_commit(args.jpeg_ai_repo),
            "docker_image": args.jpeg_ai_image,
            "docker_image_id": docker_image_id(codec.docker, args.jpeg_ai_image),
            "profile": "simple (cfg/tools_off.json + cfg/profiles/simple.json)",
            "bitrate_control": "--set_target_bpp (units of 0.01 bits per pixel), per-image target",
            "device": "CPU", "parallel_processes": args.jpeg_ai_parallel,
            "jobs_with_invalid_timing": sum(1 for r in results.values() if np.isnan(r.encode_s) or np.isnan(r.decode_s)),
            "fixed_targets_bpp": [target / 100 for target in fixed_targets],
        }

    with (output / "metrics.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(dict.fromkeys(key for metric in metrics for key in metric)))
        writer.writeheader()
        writer.writerows(metrics)

    import tensorflow as tf

    metadata = {
        "dataset": str(args.input.resolve()),
        "images": len(samples),
        "selection": "all images" if args.all_images else f"first {args.num_images} images, class-stratified, sorted by path",
        "jpge_qualities": qualities,
        "frame": {
            "definition": "aspect-preserving bilinear cover resize + centre crop (ImageWoofTraining/frames.py)",
            "width": exp3.FRAME_SIZE, "height": exp3.FRAME_SIZE, "format": "RGB565 big-endian",
            "raw_bytes": exp3.FRAME_SIZE * exp3.FRAME_SIZE * 2,
            "quality_reference": "receiver RGB888 expansion of the frame (value * 255 // max)",
        },
        "edge_models": edge_metadata,
        "cloud": {
            "model": "Keras ResNet50 ImageNet weights, output restricted to the 10 ImageWoof classes",
            "jpeg_encoder": "firmware jpge (esp32-camera to_jpg.cpp path), H2V2, RGB565 zero-fill expansion",
            "jpge_source_digest": exp3.jpge_codec.source_digest(),
            "tensorflow": tf.__version__,
        },
        "jpeg_ai": jpeg_ai_metadata,
        "lora": {
            "bandwidth_hz": lora_toa.BANDWIDTH_HZ, "coding_rate": "4/5", "preamble_symbols": lora_toa.PREAMBLE_SYMBOLS,
            "crc": True, "explicit_header": True, "spreading_factors": list(SPREADING_FACTORS),
            "max_packet_bytes": lora_toa.MAX_PACKET_BYTES, "header_bytes": lora_toa.HEADER_BYTES,
            "fragment_payload_bytes": lora_toa.FRAGMENT_PAYLOAD, "duty_cycle": lora_toa.DUTY_CYCLE,
            "source": "firmware/common/lora_profile/include/lora_profile.h",
        },
        "host": {"platform": platform.platform(), "processor": platform.processor(), "cpu_count": os.cpu_count()},
        "caveats": CAVEATS,
    }
    (output / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    from plot_jpeg_ai import plot_comparison

    plot_comparison(output)
    print(f"Comparison complete: {output.resolve()}")


if __name__ == "__main__":
    main()
