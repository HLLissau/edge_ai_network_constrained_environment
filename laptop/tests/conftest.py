"""
Pytest fixtures for laptop component tests
"""

import pytest
from unittest.mock import MagicMock


@pytest.fixture
def sample_results_message():
    """Sample results message for testing."""
    return {
        "timestamp": "2024-01-01T12:00:00",
        "result": {
            "Name": "model_v1",
            "accuracy": 0.95
        }
    }


@pytest.fixture
def sample_rawdata_message():
    """Sample rawData message for testing."""
    return {
        "timestamp": "2024-01-01T12:00:00",
        "bitstring": "101010101010",
        "sizeOfBitstring": 12
    }


@pytest.fixture
def sample_rawdata_max_size():
    """Sample rawData message with maximum bitstring size (1024)."""
    return {
        "timestamp": "2024-01-01T12:00:00",
        "bitstring": "1" * 1024,
        "sizeOfBitstring": 1024
    }


@pytest.fixture
def sample_processed_data():
    """Sample processed data from processor."""
    return {
        "status": "processed",
        "original_size": 12,
        "bitstring_hash": 123456789,
        "processing_time_ms": 10
    }


@pytest.fixture
def mock_serial_connection():
    """Mock serial connection for testing."""
    mock = MagicMock()
    mock.is_open = True
    return mock
