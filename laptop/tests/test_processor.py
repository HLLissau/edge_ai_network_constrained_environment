"""
Tests for processor.py module
"""

import pytest
import io
from PIL import Image
from unittest.mock import patch, MagicMock
import src.processor as processor_module
from src.processor import ImageProcessor, process_image

WIDTH = 224
HEIGHT = 224
BODY_LENGTH = WIDTH * HEIGHT * 2


@pytest.fixture
def processor(tmp_path, monkeypatch):
    """Create an ImageProcessor instance for testing, redirecting dev-copy output to a temp dir."""
    monkeypatch.setattr(processor_module, "IMAGES_DIR", tmp_path)
    return ImageProcessor()


class TestImageProcessor:
    """Tests for ImageProcessor class."""

    def test_process_valid_image(self, processor, tmp_path):
        """Test processing a valid image record."""
        message = {
            "message_id": 1,
            "width": WIDTH,
            "height": HEIGHT,
            "pixel_format": 1,
            "body": bytes(BODY_LENGTH),
        }
        result = processor.process_image(message)

        assert result["status"] == "processed"
        assert result["body_length"] == BODY_LENGTH
        assert "checksum" in result
        assert result["png_bytes"].startswith(b"\x89PNG")
        assert Image.open(io.BytesIO(result["png_bytes"])).size == (224, 224)
        assert (tmp_path / "image_1.png").read_bytes() == result["png_bytes"]

    def test_process_valid_jpeg(self, processor, tmp_path):
        """Decode and preserve a JPEG image through the image processor."""
        source = Image.new("RGB", (WIDTH, HEIGHT), color=(30, 80, 140))
        encoded = io.BytesIO()
        source.save(encoded, format="JPEG", quality=90)
        body = encoded.getvalue()
        result = processor.process_image({
            "message_id": 9,
            "width": WIDTH,
            "height": HEIGHT,
            "image_type": "JPEG",
            "jpeg_quality": 90,
            "body": body,
        })

        assert result["status"] == "processed"
        assert result["body_length"] == len(body)
        assert result["png_bytes"].startswith(b"\x89PNG")
        assert Image.open(io.BytesIO(result["png_bytes"])).size == (224, 224)
        assert (tmp_path / "image_9.png").read_bytes() == result["png_bytes"]

    def test_process_empty_body(self, processor):
        """Test processing message with empty body."""
        message = {
            "width": WIDTH,
            "height": HEIGHT,
            "pixel_format": 1,
            "body": b"",
        }
        result = processor.process_image(message)

        assert result["status"] == "invalid"
        assert result["error"] == "empty body"

    def test_process_unsupported_pixel_format(self, processor):
        """Test processing message with unsupported pixel format."""
        message = {
            "width": WIDTH,
            "height": HEIGHT,
            "pixel_format": 2,
            "body": bytes(BODY_LENGTH),
        }
        result = processor.process_image(message)

        assert result["status"] == "invalid"
        assert result["error"] == "unsupported pixel format"

    def test_process_body_length_mismatch(self, processor):
        """Test processing message with body length not matching width*height*2."""
        message = {
            "width": WIDTH,
            "height": HEIGHT,
            "pixel_format": 1,
            "body": bytes(BODY_LENGTH - 1),
        }
        result = processor.process_image(message)

        assert result["status"] == "invalid"
        assert result["error"] == "body length mismatch"

    def test_process_missing_fields(self, processor):
        """Test processing message with missing required fields."""
        message = {}
        result = processor.process_image(message)

        assert result["status"] == "invalid"
        assert result["error"] == "empty body"


class TestProcessImageFunction:
    """Tests for the convenience function."""

    @patch('src.processor.ImageProcessor')
    def test_process_image_function(self, mock_processor):
        """Test that convenience function creates processor and calls process_image."""
        mock_instance = MagicMock()
        mock_processor.return_value = mock_instance
        mock_instance.process_image.return_value = {"status": "processed"}

        message = {"width": WIDTH, "height": HEIGHT, "pixel_format": 1, "body": bytes(BODY_LENGTH)}
        result = process_image(message)

        mock_processor.assert_called_once()
        mock_instance.process_image.assert_called_once_with(message)
        assert result == {"status": "processed"}
