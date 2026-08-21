"""
Tests for processor.py module
"""

import pytest
from unittest.mock import patch, MagicMock
from src.processor import DataProcessor, process_rawdata


@pytest.fixture
def processor():
    """Create a DataProcessor instance for testing."""
    return DataProcessor()


class TestDataProcessor:
    """Tests for DataProcessor class."""
    
    def test_process_valid_rawdata(self, processor):
        """Test processing valid rawData message."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "bitstring": "10101010",
            "sizeOfBitstring": 8
        }
        result = processor.process_rawdata(message)
        
        assert result["status"] == "processed"
        assert result["original_size"] == 8
        assert "bitstring_hash" in result
        assert "processing_time_ms" in result
    
    def test_process_empty_bitstring(self, processor):
        """Test processing message with empty bitstring."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "bitstring": "",
            "sizeOfBitstring": 0
        }
        result = processor.process_rawdata(message)
        
        assert result["status"] == "invalid"
        assert result["error"] == "empty bitstring"
    
    def test_process_bitstring_too_large(self, processor):
        """Test processing message with bitstring > 1024 bits."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "bitstring": "1" * 1025,  # 1025 bits - exceeds limit
            "sizeOfBitstring": 1025
        }
        result = processor.process_rawdata(message)
        
        assert result["status"] == "invalid"
        assert result["error"] == "bitstring too large"
    
    def test_process_size_mismatch(self, processor):
        """Test processing message with size mismatch."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "bitstring": "10101010",  # 8 bits
            "sizeOfBitstring": 10  # But claims 10
        }
        result = processor.process_rawdata(message)
        
        assert result["status"] == "invalid"
        assert result["error"] == "size mismatch"
    
    def test_process_missing_fields(self, processor):
        """Test processing message with missing required fields."""
        message = {
            "timestamp": "2024-01-01T12:00:00"
            # Missing bitstring and sizeOfBitstring
        }
        result = processor.process_rawdata(message)
        
        assert result["status"] == "invalid"
        # Will fail on bitstring access
    
    def test_process_max_size_boundary(self, processor):
        """Test processing message with exactly 1024 bits."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "bitstring": "1" * 1024,
            "sizeOfBitstring": 1024
        }
        result = processor.process_rawdata(message)
        
        assert result["status"] == "processed"
        assert result["original_size"] == 1024
    
    def test_process_missing_bitstring_key(self, processor):
        """Test processing message with missing bitstring key."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "sizeOfBitstring": 8
        }
        result = processor.process_rawdata(message)
        
        assert result["status"] == "invalid"
        assert result["error"] == "empty bitstring"
    
    def test_process_missing_all_fields(self, processor):
        """Test processing empty message."""
        message = {}
        result = processor.process_rawdata(message)
        
        assert result["status"] == "invalid"


class TestProcessRawdataFunction:
    """Tests for the convenience function."""
    
    @patch('src.processor.DataProcessor')
    def test_process_rawdata_function(self, mock_processor):
        """Test that convenience function creates processor and calls process_rawdata."""
        mock_instance = MagicMock()
        mock_processor.return_value = mock_instance
        mock_instance.process_rawdata.return_value = {"status": "processed"}
        
        message = {"timestamp": "test", "bitstring": "1010", "sizeOfBitstring": 4}
        result = process_rawdata(message)
        
        mock_processor.assert_called_once()
        mock_instance.process_rawdata.assert_called_once_with(message)
        assert result == {"status": "processed"}
