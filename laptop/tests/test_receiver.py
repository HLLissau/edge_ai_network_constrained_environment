"""
Tests for receiver.py module

Note: These tests mock serial communication.
"""

import struct
import pytest
from unittest.mock import patch, MagicMock
from src.receiver import (
    UARTReceiver,
    IMAGE_HEADER_REST_SIZE,
    RESULT_HEADER_REST_SIZE,
    EXPECTED_IMAGE_BODY_LENGTH,
)
from tests.conftest import (build_result_bytes, build_result_batch_bytes, build_image_bytes,
                            IMAGE_BODY_LENGTH)


@pytest.fixture
def receiver():
    """Create a UARTReceiver instance for testing."""
    return UARTReceiver(port='/dev/ttyUSB0', baudrate=115200)


@pytest.fixture
def mock_serial():
    """Create a mock serial connection."""
    mock = MagicMock()
    mock.is_open = True
    return mock


def _mock_reads(mock_serial, chunks):
    """Configure mock_serial.read(size) to return successive chunks, ignoring the requested size."""
    mock_serial.read.side_effect = list(chunks)


def _mock_record_reads(mock_serial, raw, sizes):
    """
    Configure mock_serial.read so the 2-byte magic is scanned one byte at a time
    (matching UARTReceiver._find_magic), followed by one chunk per size in `sizes`.
    """
    reads = [raw[0:1], raw[1:2]]
    offset = 2
    for size in sizes:
        reads.append(raw[offset:offset + size])
        offset += size
    mock_serial.read.side_effect = reads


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

    def test_receive_message_no_connection(self, receiver):
        """Test receiving when not connected."""
        result = receiver.receive_message()
        assert result is None

    def test_receive_message_no_data(self, receiver, mock_serial):
        """Test receiving when no data available (idle port)."""
        mock_serial.read.return_value = b''
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()
        assert result is None

    def test_receive_message_no_magic_found(self, receiver, mock_serial):
        """Test receiving pure noise with no valid magic anywhere returns None."""
        _mock_reads(mock_serial, [b'X', b'Y', b'Z', b''])
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()
        assert result is None

    def test_receive_message_skips_interleaved_log_noise(self, receiver, mock_serial):
        """Test that ESP-IDF log text sharing the UART is skipped to resync on the next record."""
        noise = b"I (123) STATS: hello\r\n"
        raw = build_result_bytes(message_id=5, label="dog", confidence=800)
        reads = [bytes([b]) for b in noise]
        reads += [raw[0:1], raw[1:2],
                  raw[2:2 + RESULT_HEADER_REST_SIZE],
                  raw[2 + RESULT_HEADER_REST_SIZE:]]
        mock_serial.read.side_effect = reads
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()

        assert result == {
            "record_type": "result",
            "message_id": 5,
            "fragment_index": 0,
            "fragment_count": 1,
            "label": "dog",
            "confidence": 800,
        }

    def test_receive_result_record(self, receiver, mock_serial):
        """Test receiving a valid inference result record."""
        raw = build_result_bytes(message_id=42, label="cat", confidence=987)
        _mock_record_reads(mock_serial, raw, [
            RESULT_HEADER_REST_SIZE,
            len(raw) - 2 - RESULT_HEADER_REST_SIZE,
        ])
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()

        assert result == {
            "record_type": "result",
            "message_id": 42,
            "fragment_index": 0,
            "fragment_count": 1,
            "label": "cat",
            "confidence": 987,
        }

    def test_receive_result_record_incomplete_header(self, receiver, mock_serial):
        """Test receiving a result record with an incomplete header."""
        raw = build_result_bytes()
        _mock_record_reads(mock_serial, raw, [3])  # too short
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()
        assert result is None

    def test_receive_result_record_bad_version(self, receiver, mock_serial):
        """Test receiving a result record with unsupported protocol version."""
        raw = build_result_bytes(version=2)
        _mock_record_reads(mock_serial, raw, [RESULT_HEADER_REST_SIZE])
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()
        assert result is None

    def test_receive_result_record_confidence_out_of_range(self, receiver, mock_serial):
        """Test receiving a result record with confidence > 1000."""
        raw = bytearray(build_result_bytes(label="cat", confidence=1000))
        # overwrite confidence field with an out-of-range value
        raw[-2:] = struct.pack(">H", 1500)
        raw = bytes(raw)
        _mock_record_reads(mock_serial, raw, [
            RESULT_HEADER_REST_SIZE,
            len(raw) - 2 - RESULT_HEADER_REST_SIZE,
        ])
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()
        assert result is None

    def test_receive_result_batch_maps_canonical_imagewoof_classes(self, receiver, mock_serial):
        raw = build_result_batch_bytes(entries=[
            (0x01020304, 0, 812),
            (9, 9, 1000),
        ])
        _mock_record_reads(mock_serial, raw, [
            RESULT_HEADER_REST_SIZE,
            len(raw) - 2 - RESULT_HEADER_REST_SIZE,
        ])
        receiver.serial_conn = mock_serial

        assert receiver.receive_message() == {
            "record_type": "result_batch",
            "message_id": 1,
            "results": [
                {"image_id": 0x01020304, "class_index": 0, "label": "Shih-Tzu", "confidence": 812},
                {"image_id": 9, "class_index": 9, "label": "Dingo", "confidence": 1000},
            ],
        }

    @pytest.mark.parametrize("entries", [
        [(1, 10, 500)],
        [(1, 0, 1001)],
    ])
    def test_receive_result_batch_rejects_invalid_entries(self, receiver, mock_serial, entries):
        raw = build_result_batch_bytes(entries=entries)
        _mock_record_reads(mock_serial, raw, [
            RESULT_HEADER_REST_SIZE,
            len(raw) - 2 - RESULT_HEADER_REST_SIZE,
        ])
        receiver.serial_conn = mock_serial

        assert receiver.receive_message() is None

    def test_receive_image_record(self, receiver, mock_serial):
        """Test receiving a valid complete raw image record."""
        body = bytes(IMAGE_BODY_LENGTH)
        raw = build_image_bytes(message_id=7, body=body)
        _mock_record_reads(mock_serial, raw, [IMAGE_HEADER_REST_SIZE, len(body)])
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()

        assert result["record_type"] == "image"
        assert result["message_id"] == 7
        assert result["width"] == 320
        assert result["height"] == 240
        assert result["pixel_format"] == 1
        assert result["body"] == body

    def test_receive_image_record_wrong_dimensions(self, receiver, mock_serial):
        """Test receiving an image record with unexpected dimensions."""
        raw = build_image_bytes(width=100, height=100, body=bytes(100 * 100 * 2),
                                 body_length=100 * 100 * 2)
        _mock_record_reads(mock_serial, raw, [IMAGE_HEADER_REST_SIZE])
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()
        assert result is None

    def test_receive_image_record_wrong_body_length(self, receiver, mock_serial):
        """Test receiving an image record whose declared body length is unexpected."""
        raw = build_image_bytes(body_length=EXPECTED_IMAGE_BODY_LENGTH - 1)
        _mock_record_reads(mock_serial, raw, [IMAGE_HEADER_REST_SIZE])
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()
        assert result is None

    def test_receive_image_record_incomplete_body(self, receiver, mock_serial):
        """Test receiving an image record where the body read is short."""
        raw = build_image_bytes(body=bytes(IMAGE_BODY_LENGTH))
        _mock_record_reads(mock_serial, raw, [IMAGE_HEADER_REST_SIZE, IMAGE_BODY_LENGTH - 10])
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()
        assert result is None


class TestProcessIncoming:
    """Tests for process_incoming orchestration."""

    @patch('src.receiver.storage.store_result')
    def test_process_result_batch_stores_individual_entries(self, mock_store, receiver, mock_serial):
        raw = build_result_batch_bytes(message_id=7, entries=[
            (0x01020304, 0, 900),
            (5, 9, 800),
        ])
        _mock_record_reads(mock_serial, raw, [
            RESULT_HEADER_REST_SIZE,
            len(raw) - 2 - RESULT_HEADER_REST_SIZE,
        ])
        receiver.serial_conn = mock_serial

        assert receiver.process_incoming() is True
        assert [call.args[0] for call in mock_store.call_args_list] == [
            {"record_type": "result", "message_id": 0x01020304, "batch_id": 7,
             "fragment_index": 0, "fragment_count": 1, "label": "Shih-Tzu", "confidence": 900},
            {"record_type": "result", "message_id": 5, "batch_id": 7,
             "fragment_index": 0, "fragment_count": 1, "label": "Dingo", "confidence": 800},
        ]

    @patch('src.receiver.storage.store_result')
    def test_process_result_message(self, mock_store, receiver, mock_serial):
        """Test processing a result record end-to-end."""
        raw = build_result_bytes(message_id=1, label="cat", confidence=900)
        _mock_record_reads(mock_serial, raw, [
            RESULT_HEADER_REST_SIZE,
            len(raw) - 2 - RESULT_HEADER_REST_SIZE,
        ])
        receiver.serial_conn = mock_serial

        result = receiver.process_incoming()

        assert result is True
        mock_store.assert_called_once()

    @patch('src.receiver.storage.store_image')
    @patch('src.receiver.processor.process_image')
    def test_process_image_message(self, mock_process, mock_store, receiver, mock_serial):
        """Test processing an image record end-to-end."""
        body = bytes(IMAGE_BODY_LENGTH)
        raw = build_image_bytes(message_id=2, body=body)
        _mock_record_reads(mock_serial, raw, [IMAGE_HEADER_REST_SIZE, len(body)])
        receiver.serial_conn = mock_serial
        mock_process.return_value = {"status": "processed"}

        result = receiver.process_incoming()

        assert result is True
        mock_process.assert_called_once()
        mock_store.assert_called_once()

    def test_process_incoming_no_data(self, receiver, mock_serial):
        """Test process_incoming when no record is available."""
        mock_serial.read.return_value = b''
        receiver.serial_conn = mock_serial

        result = receiver.process_incoming()
        assert result is False

    @patch('src.receiver.storage.log_error')
    @patch('src.receiver.storage.store_result')
    def test_process_incoming_handles_storage_exception(self, mock_store, mock_log, receiver, mock_serial):
        """Test that exceptions during storage are logged as errors."""
        raw = build_result_bytes()
        _mock_record_reads(mock_serial, raw, [
            RESULT_HEADER_REST_SIZE,
            len(raw) - 2 - RESULT_HEADER_REST_SIZE,
        ])
        receiver.serial_conn = mock_serial
        mock_store.side_effect = RuntimeError("db down")

        result = receiver.process_incoming()

        assert result is False
        mock_log.assert_called_once()


class TestMain:
    """Tests for factory function."""

    @patch('src.receiver.UARTReceiver')
    def test_create_receiver_override(self, mock_receiver):
        """Test create_receiver with override parameters."""
        from src.receiver import create_receiver

        mock_instance = MagicMock()
        mock_receiver.return_value = mock_instance

        receiver = create_receiver(port='/dev/ttyUSB1', baudrate=57600)

        mock_receiver.assert_called_once_with(port='/dev/ttyUSB1', baudrate=57600)
        assert receiver == mock_instance

