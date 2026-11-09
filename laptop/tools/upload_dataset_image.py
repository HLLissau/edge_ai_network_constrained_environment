#!/usr/bin/env python3
"""Upload a validation image from the ImageWoof dataset to the edge and record expected label metadata."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.storage import record_upload

IMAGEWOOF_CLASS_NAMES = {
    "n02086240": "Shih-Tzu",
    "n02087394": "Rhodesian Ridgeback",
    "n02088364": "Beagle",
    "n02089973": "English Foxhound",
    "n02093754": "Border Terrier",
    "n02096294": "Australian Terrier",
    "n02099601": "Golden Retriever",
    "n02105641": "Old English Sheepdog",
    "n02111889": "Samoyed",
    "n02115641": "Dingo",
}


def infer_expected_label(image_path: Path) -> tuple[str, int, str]:
    parent = image_path.parent.name
    label = IMAGEWOOF_CLASS_NAMES.get(parent, parent)
    label_index = next((idx for idx, name in enumerate(IMAGEWOOF_CLASS_NAMES.values()) if name == label), -1)
    return label, label_index, str(image_path)


def convert_image_to_rgb565(image_path: Path, output_path: Path | None = None) -> Path:
    """Cover-resize and centre-crop a source image to the 320x240 big-endian RGB565 frame the edge camera produces."""
    width, height = 320, 240
    image = Image.open(image_path).convert("RGB")
    scale = max(width / image.width, height / image.height)
    image = image.resize((round(image.width * scale), round(image.height * scale)), Image.BILINEAR)
    left = round((image.width - width) / 2)
    top = round((image.height - height) / 2)
    rgb = np.asarray(image.crop((left, top, left + width, top + height)), dtype=np.uint8)

    red = (rgb[..., 0].astype(np.uint16) >> 3) & 0x1F
    green = (rgb[..., 1].astype(np.uint16) >> 2) & 0x3F
    blue = (rgb[..., 2].astype(np.uint16) >> 3) & 0x1F
    rgb565 = (red << 11) | (green << 5) | blue

    target = output_path or image_path.with_suffix(".rgb565.raw")
    target.write_bytes(rgb565.astype(">u2").tobytes())
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload a dataset image to the edge and store expected-label metadata.")
    parser.add_argument("image", type=Path, help="Path to a validation image under data/imagewoof2-320/val")
    parser.add_argument("--port", default="COM8", help="Serial port for the upload CDC interface")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate (USB CDC upload ignores it)")
    args = parser.parse_args()

    image_path = args.image.resolve()
    if not image_path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    expected_label, expected_label_index, image_path_str = infer_expected_label(image_path)
    upload_payload = {
        "image_path": image_path_str,
        "image_name": image_path.name,
        "expected_label": expected_label,
        "expected_label_index": expected_label_index,
        "metadata": {
            "source": "imagewoof_val",
            "transfer_method": "usb_cdc",
            "sent_from": str(os.getcwd()),
            "dataset_root": str((ROOT / ".." / "data" / "imagewoof2-320").resolve()),
        },
    }

    record_upload(upload_payload)
    print(json.dumps({
        "status": "upload_logged",
        "image_path": image_path_str,
        "expected_label": expected_label,
        "expected_label_index": expected_label_index,
        "serial_port": args.port,
    }, indent=2))

    raw_path = convert_image_to_rgb565(image_path)
    print(f"Converted image to raw RGB565 payload: {raw_path} ({raw_path.stat().st_size} bytes)")

    script_path = ROOT / "tools" / "upload_image_uart.py"
    if not script_path.exists():
        raise FileNotFoundError(f"Uploader script not found: {script_path}")

    cmd = [sys.executable, str(script_path), args.port, str(raw_path), "--baud", str(args.baud)]
    print("Running upload:", " ".join(cmd))
    os.system(" ".join(cmd))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
