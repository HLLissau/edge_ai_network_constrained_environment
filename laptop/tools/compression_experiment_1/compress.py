#!/usr/bin/env python3
import os
from pathlib import Path
from PIL import Image

def compress_dataset(input_dir, output_dir, quality):
    os.makedirs(output_dir, exist_ok=True)
    total = 0
    for root, _, files in os.walk(input_dir):
        for file in files:
            img_path = Path(root) / file
            if img_path.suffix.lower() in ('.jpg', '.jpeg', '.png'):
                relative = Path(root).relative_to(input_dir)
                out_path = Path(output_dir) / relative / file
                os.makedirs(out_path.parent, exist_ok=True)
                with Image.open(img_path) as img:
                    img.convert("RGB").save(
                        out_path.with_suffix('.jpg'),
                        "JPEG",
                        quality=quality,
                        optimize=True
                    )
                total += 1
                if total % 100 == 0:
                    print(f"  Compressed {total} images...")
    print(f"  Total compressed: {total} images")

if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description="Compress images to JPEG with specified quality.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--quality", type=int, required=True)
    args = parser.parse_args()
    print(f"Compressing images from {args.input} to {args.output} at quality {args.quality}...")
    compress_dataset(args.input, args.output, args.quality)
    print(f"Compressed images saved to {args.output}")
