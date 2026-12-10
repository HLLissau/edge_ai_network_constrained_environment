"""Shared device-frame and JPEG sweep definitions for Experiments 1 and 3."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ImageWoofTraining"))
from frames import model_frame, pack_rgb565_be  # noqa: E402

FRAME_SIZE = 224
QUALITIES = [100, 95, 90, 80, 70, 60, 50, 40, 30, 20, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2]


def make_frame(path: Path) -> bytes:
    with Image.open(path) as image:
        return pack_rgb565_be(np.asarray(model_frame(image, FRAME_SIZE, FRAME_SIZE), dtype=np.uint8))


def receiver_rgb(frame: bytes) -> np.ndarray:
    pixels = np.frombuffer(frame, dtype=">u2").reshape(FRAME_SIZE, FRAME_SIZE).astype(np.uint32)
    red = ((pixels >> 11) & 0x1F) * 255 // 31
    green = ((pixels >> 5) & 0x3F) * 255 // 63
    blue = (pixels & 0x1F) * 255 // 31
    return np.stack([red, green, blue], axis=-1).astype(np.uint8)
