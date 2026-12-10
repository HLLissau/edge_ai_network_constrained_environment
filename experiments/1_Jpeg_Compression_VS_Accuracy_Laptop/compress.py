#!/usr/bin/env python3
import os
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.append(str(ROOT / "experiments" / "3_Jpge_Edge_VS_Cloud_Accuracy"))
from edge_frames import FRAME_SIZE, make_frame  # noqa: E402
import jpge_codec  # noqa: E402


def compress_dataset(input_dir, output_dir, quality, frame_manifest=None):
    expected = None
    if frame_manifest is not None:
        expected = {item["image"]: item["frame_sha256"] for item in
                    json.loads(Path(frame_manifest).read_text(encoding="utf-8"))}
    os.makedirs(output_dir, exist_ok=True)
    total = 0
    destinations = set()
    seen_sources = set()
    for root, _, files in os.walk(input_dir):
        for file in files:
            img_path = Path(root) / file
            if img_path.suffix.lower() in ('.jpg', '.jpeg', '.png'):
                if expected is not None and str(img_path.resolve()) not in expected:
                    continue
                relative = Path(root).relative_to(input_dir)
                out_path = (Path(output_dir) / relative / file).with_suffix('.jpg')
                if out_path in destinations:
                    raise ValueError(f"Multiple input images map to {out_path}")
                destinations.add(out_path)
                os.makedirs(out_path.parent, exist_ok=True)
                frame = make_frame(img_path)
                seen_sources.add(str(img_path.resolve()))
                if expected is not None and expected.get(str(img_path.resolve())) != hashlib.sha256(frame).hexdigest():
                    raise ValueError(f"Frame changed since the experiment started: {img_path}")
                out_path.write_bytes(jpge_codec.encode_rgb565_be(frame, FRAME_SIZE, FRAME_SIZE, quality))
                total += 1
                if total % 100 == 0:
                    print(f"  Compressed {total} images...")
    if expected is not None and seen_sources != set(expected):
        raise ValueError(f"Dataset images differ from the frame manifest: {input_dir}")
    print(f"  Total compressed: {total} images")

if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description="Compress images to JPEG with specified quality.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--quality", type=int, required=True)
    parser.add_argument("--frame-manifest", type=Path)
    args = parser.parse_args()
    print(f"Compressing images from {args.input} to {args.output} at quality {args.quality}...")
    compress_dataset(args.input, args.output, args.quality, args.frame_manifest)
    print(f"Compressed images saved to {args.output}")
