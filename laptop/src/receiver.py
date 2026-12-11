"""
UART Receiver Module

Receives binary records from the ESP32S3 LoRa receiver over UART-over-USB,
validates them against the protocol defined in AGENTS.md, and forwards
them to processing and storage.

The stream is binary (not JSON, not line-delimited). Two record types are
supported, identified by a 2-byte magic:
  - b"LR": inference result record (forwarded immediately per LoRa packet)
  - b"LU": complete raw image record (emitted once fully reassembled)
All multi-byte integer fields are unsigned big-endian.
"""

import sys
import os
import re
import struct
import serial
import logging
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
PROTOCOL_VERSION = 1
TYPE_RESULT = 1
TYPE_IMAGE = 2
TYPE_RESULT_BATCH = 8

# Bytes remaining in each header after the 2-byte magic
RESULT_HEADER_REST_SIZE = 9   # version, type, msg id, frag idx, frag count, payload len
IMAGE_HEADER_REST_SIZE = 14   # version, type, msg id, width, height, pixel fmt, reserved, body len

EXPECTED_IMAGE_WIDTH = 320
EXPECTED_IMAGE_HEIGHT = 240
EXPECTED_PIXEL_FORMAT = 1
EXPECTED_IMAGE_BODY_LENGTH = EXPECTED_IMAGE_WIDTH * EXPECTED_IMAGE_HEIGHT * 2

MAX_CONFIDENCE = 1000
MAX_PACKET_SIZE = 255
MAX_PAYLOAD_LENGTH = MAX_PACKET_SIZE - 11
RESULT_BATCH_ENTRY_SIZE = 7
MAX_RESULT_BATCH_COUNT = (MAX_PAYLOAD_LENGTH - 1) // RESULT_BATCH_ENTRY_SIZE
IMAGEWOOF_CLASSES = (
    "Shih-Tzu",
    "Rhodesian Ridgeback",
    "Beagle",
    "English Foxhound",
    "Border Terrier",
    "Australian Terrier",
    "Golden Retriever",
    "Old English Sheepdog",
    "Samoyed",
    "Dingo",
)

# At 115200 baud a full image record takes ~13.3s; keep timeout comfortably above that.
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
                timeout=self.timeout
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
        """Parse an inference result record (magic already consumed)."""
        rest = self._read_exact(RESULT_HEADER_REST_SIZE, "result header")
        if rest is None:
            return None

        version, rtype, message_id, frag_idx, frag_count, payload_len = struct.unpack(">BBHHHB", rest)

        if version != PROTOCOL_VERSION:
            logger.error(f"Unsupported protocol version in result record: {version}")
            return None
        if rtype not in (TYPE_RESULT, TYPE_RESULT_BATCH):
            logger.error(f"Unexpected type in result record: {rtype}")
            return None
        if payload_len > MAX_PAYLOAD_LENGTH:
            logger.error(f"Result payload exceeds LoRa packet limit: {payload_len}")
            return None
        if rtype == TYPE_RESULT_BATCH and (frag_idx != 0 or frag_count != 1):
            logger.error("Result batch must be an unfragmented packet")
            return None

        payload = self._read_exact(payload_len, "result payload")
        if payload is None:
            return None
        if rtype == TYPE_RESULT_BATCH:
            if not payload:
                logger.error("Result batch payload missing count byte")
                return None
            count = payload[0]
            if (not 1 <= count <= MAX_RESULT_BATCH_COUNT or
                    len(payload) != 1 + count * RESULT_BATCH_ENTRY_SIZE):
                logger.error(f"Malformed result batch payload of {len(payload)} bytes")
                return None
            results = []
            for offset in range(1, len(payload), RESULT_BATCH_ENTRY_SIZE):
                image_id, class_index, confidence = struct.unpack_from(">IBH", payload, offset)
                if class_index >= len(IMAGEWOOF_CLASSES):
                    logger.error(f"Invalid ImageWoof class index: {class_index}")
                    return None
                if confidence > MAX_CONFIDENCE:
                    logger.error(f"Confidence out of range: {confidence}")
                    return None
                results.append({
                    "image_id": image_id,
                    "class_index": class_index,
                    "label": IMAGEWOOF_CLASSES[class_index],
                    "confidence": confidence,
                })
            return {"record_type": "result_batch", "message_id": message_id, "results": results}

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

        version, itype, message_id, width, height, pixel_format, _reserved, body_length = \
            struct.unpack(">BBHHHBBI", rest)

        if version != PROTOCOL_VERSION:
            logger.error(f"Unsupported protocol version in image record: {version}")
            return None
        if itype != TYPE_IMAGE:
            logger.error(f"Unexpected type in image record: {itype}")
            return None
        if width != EXPECTED_IMAGE_WIDTH or height != EXPECTED_IMAGE_HEIGHT:
            logger.error(f"Unexpected image dimensions: {width}x{height}")
            return None
        if pixel_format != EXPECTED_PIXEL_FORMAT:
            logger.error(f"Unsupported pixel format: {pixel_format}")
            return None
        if body_length != EXPECTED_IMAGE_BODY_LENGTH:
            logger.error(f"Unexpected image body length: {body_length}")
            return None

        body = self._read_exact(body_length, "image body")
        if body is None:
            return None

        return {
            "record_type": "image",
            "message_id": message_id,
            "width": width,
            "height": height,
            "pixel_format": pixel_format,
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

        try:
            if record["record_type"] == "result":
                storage.store_result(record)
                logger.info(f"Stored result message_id={record['message_id']} "
                            f"label={record['label']} confidence={record['confidence']}")
                return True

            elif record["record_type"] == "result_batch":
                for result in record["results"]:
                    storage.store_result({
                        "record_type": "result",
                        "message_id": result["image_id"],
                        "batch_id": record["message_id"],
                        "fragment_index": 0,
                        "fragment_count": 1,
                        "label": result["label"],
                        "confidence": result["confidence"],
                    })
                logger.info(f"Stored inference result batch message_id={record['message_id']} "
                            f"records={len(record['results'])}")
                return True

            elif record["record_type"] == "image":
                processed = processor.process_image(record)
                storage.store_image(record, processed)
                logger.info(f"Processed and stored image message_id={record['message_id']}")
                return True

            else:
                storage.log_error(record, "Unknown record type")
                return False

        except Exception as e:
            storage.log_error(record, f"Unexpected error: {e}")
            return False


def main() -> int:
    """Main entry point for UART receiver."""
    import os
    from dotenv import load_dotenv
    
    load_dotenv()
    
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
        logger.info("Starting UART receiver... Press Ctrl+C to stop")
        while True:
            receiver.process_incoming()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        receiver.disconnect()

    return 0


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
