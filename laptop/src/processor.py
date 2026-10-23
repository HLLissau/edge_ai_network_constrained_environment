"""
Raw Image Processing Pipeline

Processes complete raw image records (protocol type "LU", see AGENTS.md)
before storage.
For PoC: validation, RGB565 -> PNG conversion, and a dev-inspection copy on disk.
For full project: will include AI inference with better models.
"""

import io
import logging
import struct
import zlib
from pathlib import Path
from typing import Dict, Any

from PIL import Image

logger = logging.getLogger(__name__)

EXPECTED_PIXEL_FORMAT = 1
BYTES_PER_PIXEL = 2  # RGB565

# Directory where a copy of each received image is written for manual inspection during development.
IMAGES_DIR = Path(__file__).resolve().parent.parent / "images"


def _rgb565_to_rgb_bytes(body: bytes) -> bytes:
    """Convert big-endian RGB565 pixel data to 8-bit-per-channel RGB bytes."""
    pixel_count = len(body) // 2
    pixels = struct.unpack(f">{pixel_count}H", body)
    rgb = bytearray(pixel_count * 3)
    for i, pixel in enumerate(pixels):
        r5 = (pixel >> 11) & 0x1F
        g6 = (pixel >> 5) & 0x3F
        b5 = pixel & 0x1F
        idx = i * 3
        rgb[idx] = (r5 * 255) // 31
        rgb[idx + 1] = (g6 * 255) // 63
        rgb[idx + 2] = (b5 * 255) // 31
    return bytes(rgb)


def _encode_png(body: bytes, width: int, height: int) -> bytes:
    """Encode raw RGB565 image data as PNG bytes."""
    rgb_bytes = _rgb565_to_rgb_bytes(body)
    image = Image.frombytes("RGB", (width, height), rgb_bytes)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class ImageProcessor:
    """Processes raw images reassembled from LoRa fragments."""

    def __init__(self):
        """Initialize the image processor."""
        logger.info("ImageProcessor initialized")

    def process_image(self, message: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process an image record.

        Args:
            message: image record with width, height, pixel_format, body

        Returns:
            Processed metadata to be stored alongside the original record
        """
        try:
            body = message.get("body", b"")
            width = message.get("width", 0)
            height = message.get("height", 0)
            image_type = message.get("image_type", "RAW")

            if not body:
                logger.warning("Empty image body in message")
                return {"status": "invalid", "error": "empty body"}

            if image_type == "RAW":
                if message.get("pixel_format", EXPECTED_PIXEL_FORMAT) != EXPECTED_PIXEL_FORMAT:
                    logger.warning("Unsupported raw pixel format")
                    return {"status": "invalid", "error": "unsupported pixel format"}

                expected_length = width * height * BYTES_PER_PIXEL
                if len(body) != expected_length:
                    logger.warning(f"Body length mismatch: {len(body)} != {expected_length}")
                    return {"status": "invalid", "error": "body length mismatch"}
                png_bytes = _encode_png(body, width, height)
            elif image_type == "JPEG":
                with Image.open(io.BytesIO(body)) as source_image:
                    if source_image.format != "JPEG" or source_image.size != (width, height):
                        logger.warning("JPEG format or dimensions do not match the image header")
                        return {"status": "invalid", "error": "JPEG format or dimensions mismatch"}
                    converted = source_image.convert("RGB")
                    buffer = io.BytesIO()
                    converted.save(buffer, format="PNG")
                    png_bytes = buffer.getvalue()
            else:
                logger.warning(f"Unsupported image type: {image_type}")
                return {"status": "invalid", "error": "unsupported image type"}

            self._save_dev_copy(message.get("message_id"), png_bytes)

            processed = {
                "status": "processed",
                "body_length": len(body),
                "checksum": zlib.crc32(body),
                "png_bytes": png_bytes,
            }

            logger.info(f"Processed image: {width}x{height}, {len(body)} bytes")
            return processed

        except Exception as e:
            logger.error(f"Error processing image: {e}")
            return {"status": "error", "error": str(e)}

    def _save_dev_copy(self, message_id: Any, png_bytes: bytes) -> None:
        """Write a copy of the decoded image to IMAGES_DIR for manual inspection."""
        try:
            IMAGES_DIR.mkdir(parents=True, exist_ok=True)
            path = IMAGES_DIR / f"image_{message_id}.png"
            path.write_bytes(png_bytes)
            logger.info(f"Saved dev image copy to {path}")
        except OSError as e:
            logger.warning(f"Failed to save dev image copy: {e}")


def process_image(message: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convenience function to process a single image record.

    Args:
        message: image record

    Returns:
        Processed metadata
    """
    processor = ImageProcessor()
    return processor.process_image(message)
