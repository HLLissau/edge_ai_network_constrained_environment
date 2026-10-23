"""
Pytest fixtures for laptop component tests
"""

import struct
import json
import pytest
from unittest.mock import MagicMock

IMAGE_WIDTH = 224
IMAGE_HEIGHT = 224
IMAGE_BODY_LENGTH = IMAGE_WIDTH * IMAGE_HEIGHT * 2
PROTOCOL_VERSION = 2


def build_result_bytes(message_id=1, label="cat", confidence=987,
                        fragment_index=0, fragment_count=1, version=PROTOCOL_VERSION, rtype=1):
    """Build raw bytes for an "LR" inference result record."""
    label_bytes = label.encode("utf-8")
    payload = bytes([len(label_bytes)]) + label_bytes + struct.pack(">H", confidence)
    header = b"LR" + struct.pack(">BBHHHB", version, rtype, message_id,
                                  fragment_index, fragment_count, len(payload))
    return header + payload


def build_image_bytes(message_id=1, body=None, width=IMAGE_WIDTH, height=IMAGE_HEIGHT,
                       pixel_format=1, reserved=0, version=PROTOCOL_VERSION, itype=2, body_length=None,
                       image_type="RAW", jpeg_quality=None, metadata=None):
    """Build an "LU" image record and its trailing JSON measurement object."""
    if body is None:
        body = bytes(IMAGE_BODY_LENGTH)
    if body_length is None:
        body_length = len(body)
    image_format = 1 if image_type == "RAW" else 2
    quality = 0 if image_type == "RAW" else (90 if jpeg_quality is None else jpeg_quality)
    metadata = metadata or {
        "image_number": message_id,
        "image_size_bytes": body_length,
        "transfer_duration_ms": 1200,
        "image_type": image_type,
        "jpeg_quality": None if image_type == "RAW" else quality,
        "compression_ratio": IMAGE_BODY_LENGTH / body_length,
        "raw_size_bytes": IMAGE_BODY_LENGTH,
        "sender_elapsed_ms": 1300,
        "data_retries": 0,
        "data_ack_timeouts": 0,
        "ack_timeout_ms": 5000,
        "expected_retry_delay_ms": 0,
    }
    metadata_bytes = json.dumps(metadata, separators=(",", ":")).encode("utf-8")
    header = b"LU" + struct.pack(">BBHHHBBII", version, itype, message_id,
                                  width, height, image_format, quality, body_length, len(metadata_bytes))
    return header + body + metadata_bytes


@pytest.fixture
def sample_result_message():
    """Sample parsed inference result record for testing."""
    return {
        "record_type": "result",
        "message_id": 1,
        "fragment_index": 0,
        "fragment_count": 1,
        "label": "cat",
        "confidence": 987,
    }


@pytest.fixture
def sample_image_message():
    """Sample parsed raw image record for testing."""
    return {
        "record_type": "image",
        "message_id": 1,
        "width": IMAGE_WIDTH,
        "height": IMAGE_HEIGHT,
        "pixel_format": 1,
        "image_type": "RAW",
        "jpeg_quality": None,
        "metadata": {
            "image_number": 1,
            "image_size_bytes": IMAGE_BODY_LENGTH,
            "transfer_duration_ms": 1200,
            "image_type": "RAW",
            "jpeg_quality": None,
            "compression_ratio": 1.0,
            "raw_size_bytes": IMAGE_BODY_LENGTH,
            "sender_elapsed_ms": 1300,
            "data_retries": 0,
            "data_ack_timeouts": 0,
            "ack_timeout_ms": 5000,
            "expected_retry_delay_ms": 0,
        },
        "body": bytes(IMAGE_BODY_LENGTH),
    }


@pytest.fixture
def sample_processed_image():
    """Sample processed data from processor."""
    return {
        "status": "processed",
        "body_length": IMAGE_BODY_LENGTH,
        "checksum": 123456789,
    }


@pytest.fixture
def mock_serial_connection():
    """Mock serial connection for testing."""
    mock = MagicMock()
    mock.is_open = True
    return mock
