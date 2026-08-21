"""
Tests for receiver.py module

Note: These tests mock serial communication.
"""

import pytest
import json
from unittest.mock import patch, MagicMock, call
from src.receiver import UARTReceiver, main, RESULTS_SCHEMA, RAWDATA_SCHEMA


@pytest.fixture
def receiver():
    """Create a UARTReceiver instance for testing."""
    return UARTReceiver(port='/dev/ttyUSB0', baudrate=115200)


@pytest.fixture
def mock_serial():
    """Create a mock serial connection."""
    mock = MagicMock()
    mock.is_open = True
    mock.readline.return_value = b'{"timestamp": "2024-01-01", "result": {"Name": "test", "accuracy": 0.9}}\n'
    return mock


class TestUARTReceiver:
    """Tests for UARTReceiver class."""
    
    def test_init(self, receiver):
        """Test UARTReceiver initialization."""
        assert receiver.port == '/dev/ttyUSB0'
        assert receiver.baudrate == 115200
        assert receiver.serial_conn is None
    
    @patch('src.receiver.serial.Serial')
    def test_connect_success(self, mock_serial_class, receiver):
        """Test successful serial connection."""
        mock_serial = MagicMock()
        mock_serial_class.return_value = mock_serial
        
        result = receiver.connect()
        
        assert result is True
        assert receiver.serial_conn == mock_serial
        mock_serial_class.assert_called_once()
    
    @patch('src.receiver.serial.Serial')
    def test_connect_failure(self, mock_serial_class, receiver):
        """Test failed serial connection."""
        import serial
        mock_serial_class.side_effect = serial.SerialException("Port not found")
        
        result = receiver.connect()
        
        assert result is False
        assert receiver.serial_conn is None
    
    def test_disconnect(self, receiver, mock_serial):
        """Test closing serial connection."""
        receiver.serial_conn = mock_serial
        receiver.disconnect()
        mock_serial.close.assert_called_once()
    
    def test_disconnect_no_connection(self, receiver):
        """Test disconnecting when no connection exists."""
        receiver.disconnect()  # Should not raise error
    
    def test_receive_message_success(self, receiver, mock_serial):
        """Test receiving a message successfully."""
        receiver.serial_conn = mock_serial
        
        result = receiver.receive_message()
        
        assert result == '{"timestamp": "2024-01-01", "result": {"Name": "test", "accuracy": 0.9}}'
    
    def test_receive_message_no_connection(self, receiver):
        """Test receiving when not connected."""
        result = receiver.receive_message()
        assert result is None
    
    def test_receive_message_empty(self, receiver, mock_serial):
        """Test receiving when no data available."""
        mock_serial.readline.return_value = b''
        receiver.serial_conn = mock_serial
        
        result = receiver.receive_message()
        assert result is None
    
    def test_receive_message_exception(self, receiver, mock_serial):
        """Test receiving when serial read raises exception."""
        import serial
        mock_serial.readline.side_effect = serial.SerialException("Read error")
        receiver.serial_conn = mock_serial
        
        result = receiver.receive_message()
        assert result is None
    
    @patch('src.receiver.storage.store_results')
    def test_process_results_message(self, mock_store, receiver, mock_serial):
        """Test processing a results message."""
        mock_serial.readline.return_value = b'{"timestamp": "2024-01-01", "result": {"Name": "model1", "accuracy": 0.95}}\n'
        receiver.serial_conn = mock_serial
        
        result = receiver.process_incoming()
        
        assert result is True
        mock_store.assert_called_once()
    
    @patch('src.receiver.storage.log_error')
    def test_process_invalid_json(self, mock_log, receiver, mock_serial):
        """Test processing invalid JSON."""
        mock_serial.readline.return_value = b'not valid json'
        receiver.serial_conn = mock_serial
        
        result = receiver.process_incoming()
        
        assert result is False
        mock_log.assert_called_once()
    
    @patch('src.receiver.storage.log_error')
    def test_process_unknown_message_type(self, mock_log, receiver, mock_serial):
        """Test processing message with unknown type."""
        mock_serial.readline.return_value = b'{"timestamp": "2024-01-01", "unknown": "data"}'
        receiver.serial_conn = mock_serial
        
        result = receiver.process_incoming()
        
        assert result is False
        mock_log.assert_called_once()


class TestValidation:
    """Tests for message validation."""
    
    def test_validate_results_message(self, receiver):
        """Test validating a results message."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "result": {
                "Name": "test_model",
                "accuracy": 0.95
            }
        }
        result = receiver._validate_message(message, RESULTS_SCHEMA)
        assert result is True
    
    def test_validate_results_missing_field(self, receiver):
        """Test validating results with missing field."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "result": {
                "Name": "test_model"
                # Missing accuracy
            }
        }
        result = receiver._validate_message(message, RESULTS_SCHEMA)
        assert result is False
    
    def test_validate_rawdata_message(self, receiver):
        """Test validating a rawData message."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "bitstring": "10101010",
            "sizeOfBitstring": 8
        }
        result = receiver._validate_message(message, RAWDATA_SCHEMA)
        assert result is True
    
    def test_validate_rawdata_too_large(self, receiver):
        """Test validating rawData with oversized bitstring."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "bitstring": "1" * 1025,
            "sizeOfBitstring": 1025
        }
        result = receiver._validate_message(message, RAWDATA_SCHEMA)
        assert result is False
    
    def test_validate_rawdata_size_mismatch(self, receiver):
        """Test validating rawData with size mismatch."""
        message = {
            "timestamp": "2024-01-01T12:00:00",
            "bitstring": "10101010",  # 8 bits
            "sizeOfBitstring": 10  # Claims 10
        }
        result = receiver._validate_message(message, RAWDATA_SCHEMA)
        assert result is False


class TestErrorLogging:
    """Tests for error logging paths."""
    
    @patch('src.receiver.storage.log_error')
    def test_process_results_invalid_schema(self, mock_log, receiver, mock_serial):
        """Test processing results with invalid schema logs error."""
        mock_serial.readline.return_value = b'{"timestamp": "2024-01-01", "result": {"Name": "test"}}'
        receiver.serial_conn = mock_serial
        
        result = receiver.process_incoming()
        
        assert result is False
        mock_log.assert_called_once()
    
    @patch('src.receiver.processor.process_rawdata')
    @patch('src.receiver.storage.store_rawdata')
    def test_process_rawdata_success(self, mock_store, mock_process, receiver, mock_serial):
        """Test processing rawData successfully."""
        mock_serial.readline.return_value = b'{"timestamp": "2024-01-01", "bitstring": "1010", "sizeOfBitstring": 4}'
        receiver.serial_conn = mock_serial
        mock_process.return_value = {"status": "processed"}
        
        result = receiver.process_incoming()
        
        assert result is True
        mock_store.assert_called_once()
        mock_process.assert_called_once()
    
    @patch('src.receiver.storage.log_error')
    def test_process_rawdata_invalid_schema(self, mock_log, receiver, mock_serial):
        """Test processing rawData with invalid schema logs error."""
        mock_serial.readline.return_value = b'{"timestamp": "2024-01-01", "bitstring": "1" * 1025, "sizeOfBitstring": 1025}'
        receiver.serial_conn = mock_serial
        
        result = receiver.process_incoming()
        
        assert result is False
        mock_log.assert_called_once()


class TestSchemas:
    """Tests for message schemas."""
    
    def test_results_schema_structure(self):
        """Test that RESULTS_SCHEMA has expected structure."""
        assert RESULTS_SCHEMA["type"] == "object"
        assert "timestamp" in RESULTS_SCHEMA["properties"]
        assert "result" in RESULTS_SCHEMA["properties"]
        assert "Name" in RESULTS_SCHEMA["properties"]["result"]["properties"]
        assert "accuracy" in RESULTS_SCHEMA["properties"]["result"]["properties"]
    
    def test_rawdata_schema_structure(self):
        """Test that RAWDATA_SCHEMA has expected structure."""
        assert RAWDATA_SCHEMA["type"] == "object"
        assert "timestamp" in RAWDATA_SCHEMA["properties"]
        assert "bitstring" in RAWDATA_SCHEMA["properties"]
        assert "sizeOfBitstring" in RAWDATA_SCHEMA["properties"]


class TestMain:
    """Tests for main entry point and factory function."""
    
    @patch('src.receiver.UARTReceiver')
    def test_create_receiver_override(self, mock_receiver):
        """Test create_receiver with override parameters."""
        from src.receiver import create_receiver
        
        mock_instance = MagicMock()
        mock_receiver.return_value = mock_instance
        
        receiver = create_receiver(port='/dev/ttyUSB1', baudrate=57600)
        
        mock_receiver.assert_called_once_with(port='/dev/ttyUSB1', baudrate=57600)
        assert receiver == mock_instance
