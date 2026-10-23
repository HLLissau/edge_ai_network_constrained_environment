"""
UART Receiver Module

Receives binary records from the ESP32S3 LoRa receiver over UART-over-USB,
validates them against the protocol defined in AGENTS.md, and forwards
them to processing and storage.

The stream is binary (not JSON, not line-delimited). Two record types are
supported, identified by a 2-byte magic:
  - b"LR": inference result or experiment status
  - b"LU": complete RAW/JPEG image followed by JSON measurements
All multi-byte integer fields are unsigned big-endian.
"""

import sys
import os
import re
import struct
import json
import math
import serial
import logging
import secrets
import time
from typing import Dict, Any, Optional

# Handle direct execution vs module import
if __name__ == "__main__" and __package__ is None:
    __package__ = "src"
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from . import processor, storage

logger = logging.getLogger(__name__)

# Protocol constants (see AGENTS.md)
MAGIC_RESULT = b"LR"
MAGIC_IMAGE = b"LU"
PROTOCOL_VERSION = 2
TYPE_RESULT = 1
TYPE_IMAGE = 2
TYPE_START = 5
TYPE_EXPERIMENT_STATUS = 6
EXPERIMENT_STATUSES = {1: "accepted", 2: "complete", 3: "failed", 4: "busy", 5: "unreachable"}
IMAGE_FORMAT_RAW = 1
IMAGE_FORMAT_JPEG = 2
JPEG_QUALITIES = frozenset((100, 90, 80, 70, 60, 50, 40, 30, 20, 10, 8, 6, 4, 2))

# Bytes remaining in each header after the 2-byte magic
RESULT_HEADER_REST_SIZE = 9   # version, type, msg id, frag idx, frag count, payload len
IMAGE_HEADER_REST_SIZE = 18   # version, type, id, dimensions, image format, quality, body and JSON lengths

EXPECTED_IMAGE_WIDTH = 224
EXPECTED_IMAGE_HEIGHT = 224
EXPECTED_RAW_IMAGE_LENGTH = EXPECTED_IMAGE_WIDTH * EXPECTED_IMAGE_HEIGHT * 2
EXPECTED_IMAGE_BODY_LENGTH = EXPECTED_RAW_IMAGE_LENGTH
MAX_IMAGE_BODY_LENGTH = EXPECTED_RAW_IMAGE_LENGTH * 2
MAX_IMAGE_METADATA_LENGTH = 512

MAX_CONFIDENCE = 1000

# At 115200 baud a RAW image record takes ~8.8s; allow extra time for larger JPEGs.
DEFAULT_READ_TIMEOUT = 20.0

# Flush buffered non-protocol bytes as a log line at this size even without a newline.
NOISE_LINE_MAX_LENGTH = 500
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")


class UARTReceiver:
    """Handles UART communication with the ESP32S3 receiver."""

    def __init__(self, port: str = '/dev/ttyUSB0', baudrate: int = 115200,
                 timeout: float = DEFAULT_READ_TIMEOUT):
        """
        Initialize UART receiver.

        Args:
            port: Serial port device path
            baudrate: Baud rate for UART communication
            timeout: Read timeout in seconds
        """
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.serial_conn = None
        logger.info(f"UARTReceiver initialized for port {port} at {baudrate} baud")

    def connect(self) -> bool:
        """Establish serial connection. Returns True if successful."""
        try:
            self.serial_conn = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=self.timeout,
                write_timeout=self.timeout,
            )
            logger.info(f"Connected to {self.port}")
            return True
        except serial.SerialException as e:
            logger.error(f"Failed to connect to {self.port}: {e}")
            return False

    def disconnect(self):
        """Close serial connection."""
        if self.serial_conn and self.serial_conn.is_open:
            self.serial_conn.close()
            logger.info("Serial connection closed")

    def _read_exact(self, size: int, context: str = "") -> Optional[bytes]:
        """
        Read exactly `size` bytes from the serial connection.
        Returns None if the port is idle (no data) or the read was incomplete.
        """
        if size == 0:
            return b""
        data = self.serial_conn.read(size)
        if len(data) == 0:
            return None
        if len(data) != size:
            logger.error(f"Incomplete serial read{(' for ' + context) if context else ''}: "
                         f"expected {size} bytes, got {len(data)}")
            return None
        logger.debug(f"RX {context or 'bytes'} ({len(data)}B): {data[:64]!r}{'...' if len(data) > 64 else ''}")
        return data

    def _find_magic(self) -> Optional[bytes]:
        """
        Scan the stream byte-by-byte for a valid record magic (b"LR" or b"LU").

        The ESP32S3 receiver shares its UART with esp_log console output, so
        arbitrary human-readable log text can appear between records; those
        bytes are buffered and logged as whole lines (at DEBUG) rather than
        treated as framing errors.
        """
        prev_byte = b""
        noise = bytearray()
        while True:
            byte = self.serial_conn.read(1)
            if len(byte) == 0:
                self._flush_noise(noise)
                return None  # no more data available right now

            if prev_byte == b"L" and byte in (b"R", b"U"):
                self._flush_noise(noise)
                return prev_byte + byte

            if byte == b"L":
                prev_byte = byte
                continue

            noise.extend(prev_byte)
            noise.extend(byte)
            prev_byte = b""

            if byte == b"\n" or len(noise) >= NOISE_LINE_MAX_LENGTH:
                self._flush_noise(noise)

    @staticmethod
    def _flush_noise(noise: bytearray) -> None:
        """Log buffered non-protocol bytes as one readable, ANSI-stripped line."""
        if not noise:
            return
        text = _ANSI_ESCAPE_RE.sub("", noise.decode("utf-8", errors="replace")).strip("\r\n")
        if text:
            logger.debug(f"RX (non-protocol): {text}")
        noise.clear()

    def receive_message(self) -> Optional[Dict[str, Any]]:
        """
        Read and parse a single record from the UART stream.
        Returns a parsed record dict, or None if no record is available or it was invalid.
        """
        if not self.serial_conn or not self.serial_conn.is_open:
            logger.warning("Serial connection not open")
            return None

        try:
            magic = self._find_magic()
            if magic is None:
                return None

            if magic == MAGIC_RESULT:
                return self._read_result_record()
            else:
                return self._read_image_record()
        except Exception as e:
            logger.error(f"Error reading from serial: {e}")
            return None

    def _read_result_record(self) -> Optional[Dict[str, Any]]:
        """Parse an inference result or experiment status (magic already consumed)."""
        rest = self._read_exact(RESULT_HEADER_REST_SIZE, "result header")
        if rest is None:
            return None

        version, rtype, message_id, frag_idx, frag_count, payload_len = struct.unpack(">BBHHHB", rest)

        if version != PROTOCOL_VERSION:
            logger.error(f"Unsupported protocol version in result record: {version}")
            return None
        if rtype not in (TYPE_RESULT, TYPE_EXPERIMENT_STATUS):
            logger.error(f"Unexpected type in result record: {rtype}")
            return None

        payload = self._read_exact(payload_len, "result payload")
        if payload is None:
            return None
        if rtype == TYPE_EXPERIMENT_STATUS:
            if frag_idx != 0 or frag_count != 1 or len(payload) != 1 or payload[0] not in EXPERIMENT_STATUSES:
                logger.error("Invalid experiment status record")
                return None
            return {
                "record_type": "experiment_status",
                "message_id": message_id,
                "status": EXPERIMENT_STATUSES[payload[0]],
            }
        if len(payload) < 1:
            logger.error("Result payload missing label length byte")
            return None

        label_len = payload[0]
        if len(payload) != 1 + label_len + 2:
            logger.error(f"Result payload length mismatch: declared {payload_len}, "
                         f"label_len={label_len}")
            return None

        try:
            label = payload[1:1 + label_len].decode("utf-8")
        except UnicodeDecodeError as e:
            logger.error(f"Invalid UTF-8 label in result record: {e}")
            return None

        confidence = struct.unpack(">H", payload[1 + label_len:1 + label_len + 2])[0]
        if confidence > MAX_CONFIDENCE:
            logger.error(f"Confidence out of range: {confidence}")
            return None

        return {
            "record_type": "result",
            "message_id": message_id,
            "fragment_index": frag_idx,
            "fragment_count": frag_count,
            "label": label,
            "confidence": confidence,
        }

    def _read_image_record(self) -> Optional[Dict[str, Any]]:
        """Parse a complete raw image record (magic already consumed)."""
        rest = self._read_exact(IMAGE_HEADER_REST_SIZE, "image header")
        if rest is None:
            return None

        version, itype, message_id, width, height, image_format, jpeg_quality, body_length, metadata_length = \
            struct.unpack(">BBHHHBBII", rest)

        if version != PROTOCOL_VERSION:
            logger.error(f"Unsupported protocol version in image record: {version}")
            return None
        if itype != TYPE_IMAGE:
            logger.error(f"Unexpected type in image record: {itype}")
            return None
        if width != EXPECTED_IMAGE_WIDTH or height != EXPECTED_IMAGE_HEIGHT:
            logger.error(f"Unexpected image dimensions: {width}x{height}")
            return None
        if image_format not in (IMAGE_FORMAT_RAW, IMAGE_FORMAT_JPEG):
            logger.error(f"Unsupported image format: {image_format}")
            return None
        if image_format == IMAGE_FORMAT_RAW and (
                body_length != EXPECTED_RAW_IMAGE_LENGTH or jpeg_quality != 0):
            logger.error(f"Invalid raw image size or quality: {body_length}, {jpeg_quality}")
            return None
        if image_format == IMAGE_FORMAT_JPEG and jpeg_quality not in JPEG_QUALITIES:
            logger.error(f"Unsupported JPEG quality: {jpeg_quality}")
            return None
        if body_length == 0 or body_length > MAX_IMAGE_BODY_LENGTH:
            logger.error(f"Unexpected image body length: {body_length}")
            return None
        if metadata_length == 0 or metadata_length > MAX_IMAGE_METADATA_LENGTH:
            logger.error(f"Unexpected image metadata length: {metadata_length}")
            return None

        body = self._read_exact(body_length, "image body")
        if body is None:
            return None
        metadata_bytes = self._read_exact(metadata_length, "image metadata JSON")
        if metadata_bytes is None:
            return None

        try:
            metadata = json.loads(metadata_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            logger.error(f"Invalid image metadata JSON: {e}")
            return None
        expected_image_type = "RAW" if image_format == IMAGE_FORMAT_RAW else "JPEG"
        expected_quality = None if image_format == IMAGE_FORMAT_RAW else jpeg_quality
        expected_ratio = EXPECTED_RAW_IMAGE_LENGTH / body_length
        if not isinstance(metadata, dict):
            logger.error("Image metadata JSON must be an object")
            return None
        if (type(metadata.get("image_number")) is not int or metadata["image_number"] != message_id or
                type(metadata.get("image_size_bytes")) is not int or metadata["image_size_bytes"] != body_length or
                metadata.get("image_type") != expected_image_type or
                metadata.get("jpeg_quality") != expected_quality or
                type(metadata.get("raw_size_bytes")) is not int or metadata["raw_size_bytes"] != EXPECTED_RAW_IMAGE_LENGTH or
                type(metadata.get("transfer_duration_ms")) is not int or
                metadata["transfer_duration_ms"] < 0 or
                type(metadata.get("sender_elapsed_ms")) is not int or
                metadata["sender_elapsed_ms"] < 0 or
                not isinstance(metadata.get("compression_ratio"), (int, float)) or
                not math.isfinite(metadata["compression_ratio"]) or
                not math.isclose(metadata["compression_ratio"], expected_ratio, rel_tol=1e-5)):
            logger.error("Image metadata does not match the image header or has invalid measurements")
            return None

        retry_fields = ("data_retries", "data_ack_timeouts", "ack_timeout_ms", "expected_retry_delay_ms")
        if any(field in metadata for field in retry_fields):
            if (any(type(metadata.get(field)) is not int for field in retry_fields) or
                    not 0 <= metadata["data_ack_timeouts"] <= metadata["data_retries"] <= 65535 or
                    not 0 < metadata["ack_timeout_ms"] <= 4294967295 or
                    metadata["expected_retry_delay_ms"] !=
                    metadata["data_ack_timeouts"] * metadata["ack_timeout_ms"]):
                logger.error("Invalid or inconsistent image retry measurements")
                return None
        else:
            logger.warning("Image %s has no retry measurements (legacy firmware)", message_id)

        return {
            "record_type": "image",
            "message_id": message_id,
            "width": width,
            "height": height,
            "pixel_format": image_format,
            "image_type": expected_image_type,
            "jpeg_quality": expected_quality,
            "metadata": metadata,
            "body": body,
        }

    def process_incoming(self) -> bool:
        """
        Main processing loop: receive, process, store.
        Returns True if a record was processed successfully.
        """
        record = self.receive_message()
        if record is None:
            return False
        return self._process_record(record)

    def _process_record(self, record: Dict[str, Any]) -> bool:
        try:
            if record["record_type"] == "result":
                if not storage.store_result(record):
                    logger.error(f"Failed to store result message_id={record['message_id']}")
                    return False
                logger.info(f"Stored result message_id={record['message_id']} "
                            f"label={record['label']} confidence={record['confidence']}")
                return True

            elif record["record_type"] == "image":
                processed = processor.process_image(record)
                if not storage.store_image(record, processed):
                    logger.error(f"Failed to store image message_id={record['message_id']}")
                    return False
                if processed.get("status") != "processed":
                    logger.error(f"Image processing failed for message_id={record['message_id']}: {processed.get('error')}")
                    return False
                logger.info(f"Processed and stored image message_id={record['message_id']}")
                return True

            elif record["record_type"] == "experiment_status":
                logger.info(f"Experiment {record['message_id']}: {record['status']}")
                return True

            else:
                storage.log_error(record, "Unknown record type")
                return False

        except Exception as e:
            storage.log_error(record, f"Unexpected error: {e}")
            return False

    def run_experiment(self, timeout: float = 43200.0) -> bool:
        """Start one capture and wait until all variants are stored and the edge reports completion."""
        if not math.isfinite(timeout) or timeout <= 0:
            logger.error("Experiment timeout must be a positive, finite number")
            return False
        if not self.serial_conn or not self.serial_conn.is_open:
            logger.error("Cannot start experiment without an open serial connection")
            return False
        database = storage.get_storage()
        if database.connection is None or database.connection.closed:
            logger.error("Cannot start experiment without a database connection")
            return False

        command_id = secrets.randbelow(65536)
        packet = MAGIC_RESULT + struct.pack(">BBHHHB", PROTOCOL_VERSION, TYPE_START, command_id, 0, 1, 0)
        try:
            if self.serial_conn.write(packet) != len(packet):
                logger.error("Incomplete serial write for START command")
                return False
            self.serial_conn.flush()
        except serial.SerialException as e:
            logger.error(f"Failed to send START command: {e}")
            return False

        logger.info(f"Sent START {command_id}; waiting for all 15 image variants")
        deadline = time.monotonic() + timeout
        variants = set()
        stored_image_ids = set()
        records_ok = True
        while time.monotonic() < deadline:
            record = self.receive_message()
            if record is None:
                continue
            if record["record_type"] == "experiment_status":
                if record["message_id"] != command_id:
                    logger.warning(f"Ignoring status for another experiment: {record['message_id']}")
                    continue
                status = record["status"]
                logger.info(f"Experiment {command_id}: {status}")
                if status == "accepted":
                    continue
                if status != "complete":
                    logger.error(f"Experiment {command_id} ended with status: {status}")
                    return False
                expected_variants = {("RAW", None)} | {("JPEG", quality) for quality in JPEG_QUALITIES}
                if not records_ok or variants != expected_variants or len(stored_image_ids) != 15:
                    logger.error(f"Experiment {command_id} completed but not all 15 variants were processed and stored")
                    return False
                logger.info(f"Experiment {command_id} complete: all 15 variants saved to PostgreSQL")
                return True
            if not self._process_record(record):
                records_ok = False
            elif record["record_type"] == "image":
                variants.add((record["image_type"], record["jpeg_quality"]))
                stored_image_ids.add(record["message_id"])

        logger.error(f"Timed out waiting for experiment {command_id}; the edge may still be running")
        return False


def main() -> int:
    """Main entry point for UART receiver."""
    import os
    import argparse
    from dotenv import load_dotenv
    
    load_dotenv()
    parser = argparse.ArgumentParser(description="Receive LoRa images or start one complete image experiment.")
    parser.add_argument("--start", action="store_true", help="Capture once, send all 15 variants, and exit on completion.")
    parser.add_argument("--experiment-timeout", type=float, default=43200.0, help="Maximum run duration in seconds (default: 43200, allowing for SF12 duty-cycle pacing).")
    args = parser.parse_args()
    
    # Configure logging; set LOG_LEVEL=DEBUG to see resync/discard activity on the wire.
    logging.basicConfig(
        level=getattr(logging, os.getenv('LOG_LEVEL', 'INFO').upper(), logging.INFO),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    port = os.getenv('SERIAL_PORT', '/dev/ttyUSB0')
    baudrate = int(os.getenv('SERIAL_BAUD', '115200'))
    
    receiver = UARTReceiver(port=port, baudrate=baudrate)
    
    if not receiver.connect():
        logger.error("Failed to connect to serial port. Exiting.")
        return 1
    
    try:
        if args.start:
            return 0 if receiver.run_experiment(timeout=args.experiment_timeout) else 1
        logger.info("Starting UART receiver... Press Ctrl+C to stop")
        while True:
            receiver.process_incoming()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        return 130
    finally:
        receiver.disconnect()


def create_receiver(port: str = None, baudrate: int = None) -> UARTReceiver:
    """
    Factory function to create a UARTReceiver with environment configuration.
    Useful for testing and dependency injection.
    
    Args:
        port: Serial port (defaults to SERIAL_PORT env or /dev/ttyUSB0)
        baudrate: Baud rate (defaults to SERIAL_BAUD env or 115200)
    
    Returns:
        Configured UARTReceiver instance
    """
    import os
    from dotenv import load_dotenv
    
    load_dotenv()
    
    if port is None:
        port = os.getenv('SERIAL_PORT', '/dev/ttyUSB0')
    if baudrate is None:
        baudrate = int(os.getenv('SERIAL_BAUD', '115200'))
    
    return UARTReceiver(port=port, baudrate=baudrate)


if __name__ == "__main__":
    sys.exit(main())
