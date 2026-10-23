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
    JPEG_QUALITIES,
)
from tests.conftest import build_result_bytes, build_image_bytes, IMAGE_BODY_LENGTH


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


def _mock_image_record_reads(mock_serial, raw, body_size):
    """Configure reads for the image header, image body, and its JSON trailer."""
    metadata_size = struct.unpack(">I", raw[16:20])[0]
    _mock_record_reads(mock_serial, raw, [IMAGE_HEADER_REST_SIZE, body_size, metadata_size])

def _status_bytes(command_id=42, status=1):
    return b"LR" + struct.pack(">BBHHHB", 2, 6, command_id, 0, 1, 1) + bytes([status])


@pytest.mark.parametrize("retries,timeouts", [(0, 0), (1, 1), (2, 1), (65535, 65535)])
def test_receive_retry_measurements(receiver, mock_serial, sample_image_message, retries, timeouts):
    metadata = dict(sample_image_message["metadata"], data_retries=retries,
                    data_ack_timeouts=timeouts, ack_timeout_ms=5000,
                    expected_retry_delay_ms=timeouts * 5000)
    raw = build_image_bytes(metadata=metadata)
    _mock_image_record_reads(mock_serial, raw, IMAGE_BODY_LENGTH)
    receiver.serial_conn = mock_serial
    record = receiver.receive_message()
    assert record is not None
    assert record["metadata"] == metadata


@pytest.mark.parametrize("changes", [
    {"data_retries": -1}, {"data_retries": True}, {"data_retries": 65536},
    {"data_ack_timeouts": 1}, {"ack_timeout_ms": 0}, {"ack_timeout_ms": 1.5},
    {"expected_retry_delay_ms": 5000}, {"data_ack_timeouts": None},
    {"ack_timeout_ms": 4294967296},
])
def test_reject_invalid_retry_measurements(receiver, mock_serial, sample_image_message, changes, caplog):
    metadata = dict(sample_image_message["metadata"], **changes)
    raw = build_image_bytes(metadata=metadata)
    _mock_image_record_reads(mock_serial, raw, IMAGE_BODY_LENGTH)
    receiver.serial_conn = mock_serial
    assert receiver.receive_message() is None
    assert "Invalid or inconsistent image retry measurements" in caplog.text


@pytest.mark.parametrize("legacy", [True, False])
def test_legacy_or_partial_retry_metrics(receiver, mock_serial, sample_image_message, caplog, legacy):
    metadata = sample_image_message["metadata"].copy()
    del metadata["data_retries"]
    if legacy:
        for field in ("data_ack_timeouts", "ack_timeout_ms", "expected_retry_delay_ms"):
            del metadata[field]
    raw = build_image_bytes(metadata=metadata)
    _mock_image_record_reads(mock_serial, raw, IMAGE_BODY_LENGTH)
    receiver.serial_conn = mock_serial
    record = receiver.receive_message()
    if legacy:
        assert record is not None
        assert "data_retries" not in record["metadata"]
        assert "legacy firmware" in caplog.text
    else:
        assert record is None
        assert "Invalid or inconsistent image retry measurements" in caplog.text


@pytest.fixture
def experiment_images():
    variants = [("RAW", None)] + [("JPEG", quality) for quality in sorted(JPEG_QUALITIES)]
    return [
        {"record_type": "image", "message_id": index + 1, "image_type": image_type, "jpeg_quality": quality}
        for index, (image_type, quality) in enumerate(variants)
    ]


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
        raw = build_result_bytes(version=3)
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

    def test_receive_image_record(self, receiver, mock_serial):
        """Test receiving a valid complete raw image record."""
        body = bytes(IMAGE_BODY_LENGTH)
        raw = build_image_bytes(message_id=7, body=body)
        _mock_image_record_reads(mock_serial, raw, len(body))
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()

        assert result["record_type"] == "image"
        assert result["message_id"] == 7
        assert result["width"] == 224
        assert result["height"] == 224
        assert result["metadata"]["raw_size_bytes"] == 100352
        assert result["pixel_format"] == 1
        assert result["image_type"] == "RAW"
        assert result["metadata"]["transfer_duration_ms"] == 1200
        assert result["body"] == body

    def test_receive_jpeg_record_and_measurements(self, receiver, mock_serial):
        """Test parsing JPEG metadata and variable-length image bytes."""
        body = b"jpeg-data"
        raw = build_image_bytes(message_id=8, body=body, image_type="JPEG", jpeg_quality=90)
        _mock_image_record_reads(mock_serial, raw, len(body))
        receiver.serial_conn = mock_serial

        result = receiver.receive_message()

        assert result["image_type"] == "JPEG"
        assert result["jpeg_quality"] == 90
        assert result["metadata"]["image_size_bytes"] == len(body)
        assert result["body"] == body

    def test_receive_image_rejects_inconsistent_metadata(self, receiver, mock_serial):
        """Reject a validly framed image if its JSON metadata disagrees with the header."""
        raw = build_image_bytes(metadata={"image_number": 99})
        _mock_image_record_reads(mock_serial, raw, IMAGE_BODY_LENGTH)
        receiver.serial_conn = mock_serial

        assert receiver.receive_message() is None

    @pytest.mark.parametrize("width,height", [(100, 100), (320, 240)])
    def test_receive_image_record_wrong_dimensions(self, receiver, mock_serial, width, height):
        """Test receiving an image record with unexpected dimensions."""
        raw = build_image_bytes(width=width, height=height, body=bytes(width * height * 2),
                                 body_length=width * height * 2)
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

    @patch('src.receiver.storage.store_result', return_value=False)
    def test_process_result_storage_failure(self, mock_store, receiver, mock_serial):
        """Report persistence failures instead of treating records as stored."""
        raw = build_result_bytes(message_id=3)
        _mock_record_reads(mock_serial, raw, [
            RESULT_HEADER_REST_SIZE,
            len(raw) - 2 - RESULT_HEADER_REST_SIZE,
        ])
        receiver.serial_conn = mock_serial

        assert receiver.process_incoming() is False
        mock_store.assert_called_once()

    @patch('src.receiver.storage.store_image')
    @patch('src.receiver.processor.process_image')
    def test_process_image_message(self, mock_process, mock_store, receiver, mock_serial):
        """Test processing an image record end-to-end."""
        body = bytes(IMAGE_BODY_LENGTH)
        raw = build_image_bytes(message_id=2, body=body)
        _mock_image_record_reads(mock_serial, raw, len(body))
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


class TestExperimentControl:
    @pytest.fixture
    def experiment_receiver(self, receiver, mock_serial):
        receiver.serial_conn = mock_serial
        mock_serial.write.return_value = 11
        with patch("src.receiver.storage.get_storage") as get_storage, \
             patch("src.receiver.secrets.randbelow", return_value=42):
            get_storage.return_value.connection.closed = False
            yield receiver

    @pytest.mark.parametrize("code,status", [
        (1, "accepted"), (2, "complete"), (3, "failed"), (4, "busy"), (5, "unreachable"),
    ])
    def test_parse_status(self, receiver, mock_serial, code, status):
        raw = _status_bytes(status=code)
        _mock_record_reads(mock_serial, raw, [RESULT_HEADER_REST_SIZE, 1])
        receiver.serial_conn = mock_serial
        assert receiver.receive_message() == {
            "record_type": "experiment_status", "message_id": 42, "status": status,
        }

    @pytest.mark.parametrize("code", [0, 6, 255])
    def test_reject_invalid_status(self, receiver, mock_serial, code):
        _mock_record_reads(mock_serial, _status_bytes(status=code), [RESULT_HEADER_REST_SIZE, 1])
        receiver.serial_conn = mock_serial
        assert receiver.receive_message() is None

    def test_complete_run_stores_all_variants(self, experiment_receiver, experiment_images):
        statuses = [
            {"record_type": "experiment_status", "message_id": 99, "status": "complete"},
            {"record_type": "experiment_status", "message_id": 42, "status": "accepted"},
            None,
            *experiment_images,
            {"record_type": "experiment_status", "message_id": 42, "status": "complete"},
        ]
        with patch.object(experiment_receiver, "receive_message", side_effect=statuses), \
             patch("src.receiver.processor.process_image", return_value={"status": "processed"}), \
             patch("src.receiver.storage.store_image", return_value=True) as store_image:
            assert experiment_receiver.run_experiment()
        assert store_image.call_count == 15
        experiment_receiver.serial_conn.write.assert_called_once_with(
            b"LR" + struct.pack(">BBHHHB", 2, 5, 42, 0, 1, 0)
        )

    @pytest.mark.parametrize("status", ["failed", "busy", "unreachable", "complete"])
    def test_terminal_failure_or_missing_images(self, experiment_receiver, status):
        with patch.object(experiment_receiver, "receive_message", return_value={
            "record_type": "experiment_status", "message_id": 42, "status": status,
        }):
            assert experiment_receiver.run_experiment() is False

    def test_storage_failure_prevents_success(self, experiment_receiver, experiment_images):
        complete = {"record_type": "experiment_status", "message_id": 42, "status": "complete"}
        with patch.object(experiment_receiver, "receive_message", side_effect=[*experiment_images, complete]), \
             patch("src.receiver.processor.process_image", return_value={"status": "processed"}), \
             patch("src.receiver.storage.store_image", side_effect=[False] + [True] * 14) as store_image:
            assert experiment_receiver.run_experiment() is False
        assert store_image.call_count == 15

    def test_duplicate_images_do_not_mask_missing_variant(self, experiment_receiver, experiment_images):
        experiment_images[-1] = {**experiment_images[0], "message_id": 15}
        complete = {"record_type": "experiment_status", "message_id": 42, "status": "complete"}
        with patch.object(experiment_receiver, "receive_message", side_effect=[*experiment_images, complete]), \
             patch("src.receiver.processor.process_image", return_value={"status": "processed"}), \
             patch("src.receiver.storage.store_image", return_value=True):
            assert experiment_receiver.run_experiment() is False

    def test_invalid_processing_prevents_success(self, experiment_receiver, experiment_images):
        complete = {"record_type": "experiment_status", "message_id": 42, "status": "complete"}
        with patch.object(experiment_receiver, "receive_message", side_effect=[*experiment_images, complete]), \
             patch("src.receiver.processor.process_image", return_value={"status": "invalid", "error": "bad JPEG"}), \
             patch("src.receiver.storage.store_image", return_value=True) as store_image:
            assert experiment_receiver.run_experiment() is False
        assert store_image.call_count == 15

    @pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
    def test_invalid_timeout(self, experiment_receiver, timeout):
        assert experiment_receiver.run_experiment(timeout) is False
        experiment_receiver.serial_conn.write.assert_not_called()

    def test_timeout(self, experiment_receiver):
        with patch("src.receiver.time.monotonic", side_effect=[0, 43201]):
            assert experiment_receiver.run_experiment() is False

    def test_closed_database_prevents_start(self, experiment_receiver):
        with patch("src.receiver.storage.get_storage") as get_storage:
            get_storage.return_value.connection.closed = True
            assert experiment_receiver.run_experiment() is False
        experiment_receiver.serial_conn.write.assert_not_called()

    def test_partial_write(self, experiment_receiver):
        experiment_receiver.serial_conn.write.return_value = 5
        assert experiment_receiver.run_experiment() is False

    def test_serial_write_error(self, experiment_receiver):
        import serial
        experiment_receiver.serial_conn.write.side_effect = serial.SerialException("USB disconnected")
        assert experiment_receiver.run_experiment() is False

    def test_no_serial_connection(self, receiver):
        assert receiver.run_experiment() is False

    def test_passive_receiver_logs_status(self, receiver):
        with patch.object(receiver, "receive_message", return_value={
            "record_type": "experiment_status", "message_id": 42, "status": "complete",
        }):
            assert receiver.process_incoming() is True

    @pytest.mark.parametrize("success,exit_code", [(True, 0), (False, 1)])
    def test_cli_starts_once_and_disconnects(self, success, exit_code):
        from src.receiver import main
        with patch("sys.argv", ["receiver", "--start"]), \
             patch("src.receiver.UARTReceiver") as receiver_class:
            instance = receiver_class.return_value
            instance.connect.return_value = True
            instance.run_experiment.return_value = success
            assert main() == exit_code
            instance.run_experiment.assert_called_once_with(timeout=43200.0)
            instance.disconnect.assert_called_once()
