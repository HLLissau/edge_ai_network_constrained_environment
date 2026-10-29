"""Shared definition of the 224x224 RGB565 frame seen by both edge and cloud models.

The edge device sends and classifies the central square of its camera view as a
224x224 big-endian RGB565 frame. Dataset images are mapped to the same frame:
aspect-preserving bilinear resize to cover the target, then a centre crop.
"""

from __future__ import annotations

import numpy as np
from PIL import Image


def resize_image_to_cover(image: Image.Image, height: int, width: int) -> Image.Image:
    scale = max(width / image.width, height / image.height)
    resized_size = (round(image.width * scale), round(image.height * scale))
    return image.resize(resized_size, Image.BILINEAR)


def center_crop_image(image: Image.Image, height: int, width: int) -> Image.Image:
    left = round((image.width - width) / 2)
    top = round((image.height - height) / 2)
    return image.crop((left, top, left + width, top + height))


def model_frame(image: Image.Image, height: int, width: int) -> Image.Image:
    return center_crop_image(resize_image_to_cover(image.convert("RGB"), height, width), height, width)


def pack_rgb565_be(rgb: np.ndarray) -> bytes:
    """Pack RGB888 to big-endian RGB565, the byte order of the camera and firmware."""
    rgb = np.asarray(rgb, dtype=np.uint8)
    red = (rgb[..., 0].astype(np.uint16) >> 3) & 0x1F
    green = (rgb[..., 1].astype(np.uint16) >> 2) & 0x3F
    blue = (rgb[..., 2].astype(np.uint16) >> 3) & 0x1F
    return ((red << 11) | (green << 5) | blue).astype(">u2").tobytes()


def unpack_rgb565_be(payload: bytes, height: int, width: int) -> np.ndarray:
    """Expand big-endian RGB565 with bit replication, as the firmware inference preprocessing does."""
    pixels = np.frombuffer(payload, dtype=">u2")
    if pixels.size != height * width:
        raise ValueError(f"Expected {height * width} RGB565 pixels, got {pixels.size}")
    pixels = pixels.reshape(height, width).astype(np.uint16)
    red = (pixels >> 11) & 0x1F
    green = (pixels >> 5) & 0x3F
    blue = pixels & 0x1F
    return np.stack(
        [(red << 3) | (red >> 2), (green << 2) | (green >> 4), (blue << 3) | (blue >> 2)], axis=-1
    ).astype(np.uint8)


def rgb565_round_trip(image: Image.Image) -> Image.Image:
    """Apply the colour precision loss of the device's RGB565 path."""
    array = np.asarray(image.convert("RGB"), dtype=np.uint8)
    return Image.fromarray(unpack_rgb565_be(pack_rgb565_be(array), array.shape[0], array.shape[1]))
