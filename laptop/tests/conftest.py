"""
Pytest fixtures for laptop component tests
"""

import struct
import pytest
from unittest.mock import MagicMock

IMAGE_WIDTH = 320
IMAGE_HEIGHT = 240
IMAGE_BODY_LENGTH = IMAGE_WIDTH * IMAGE_HEIGHT * 2


def build_result_bytes(message_id=1, label="cat", confidence=987,
                        fragment_index=0, fragment_count=1, version=1, rtype=1):
    """Build raw bytes for an "LR" inference result record."""
    label_bytes = label.encode("utf-8")
    payload = bytes([len(label_bytes)]) + label_bytes + struct.pack(">H", confidence)
    header = b"LR" + struct.pack(">BBHHHB", version, rtype, message_id,
                                  fragment_index, fragment_count, len(payload))
    return header + payload


def build_result_batch_bytes(message_id=1, entries=None, fragment_index=0, fragment_count=1,
                             version=1, rtype=8):
    """Build raw bytes for an LR type-8 ImageWoof inference result batch."""
    if entries is None:
        entries = [(0x01020304, 1, 873)]
    payload = bytes([len(entries)]) + b"".join(struct.pack(">IBH", *entry) for entry in entries)
    header = b"LR" + struct.pack(">BBHHHB", version, rtype, message_id,
                                  fragment_index, fragment_count, len(payload))
    return header + payload


def build_image_bytes(message_id=1, body=None, width=IMAGE_WIDTH, height=IMAGE_HEIGHT,
                       pixel_format=1, reserved=0, version=1, itype=2, body_length=None):
    """Build raw bytes for an "LU" complete raw image record."""
    if body is None:
        body = bytes(IMAGE_BODY_LENGTH)
    if body_length is None:
        body_length = len(body)
    header = b"LU" + struct.pack(">BBHHHBBI", version, itype, message_id,
                                  width, height, pixel_format, reserved, body_length)
    return header + body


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

