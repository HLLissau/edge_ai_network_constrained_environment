"""Host client for the usb_infer firmware (firmware/edge/apps/usb_infer).

The laptop uploads one 224x224 big-endian RGB565 frame over USB CDC; the board
preprocesses it, runs the model and answers with a fixed-size binary record.
All integers are little-endian.

Requests
  IMG1: magic[4] | seq u32 | payload_len u32 | payload_crc32 u32, then payload_len bytes
  INF1: magic[4] | seq u32
Responses
  RES1: magic | seq u32 | status u8 | top_class u8 | reserved u16 |
        preprocess_us u32 | invoke_us u32 | float32 scores[10]
  NFO1: magic | seq u32 | frame_bytes u32 | model_bytes u32 | model_crc32 u32 |
        num_classes u8 | 3 pad bytes
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

FRAME_BYTES = 224 * 224 * 2
NUM_CLASSES = 10

FRAME_MAGIC = b"IMG1"
INFO_MAGIC = b"INF1"
RESULT_MAGIC = b"RES1"
DEVICE_INFO_MAGIC = b"NFO1"

FRAME_HEADER = struct.Struct("<4sIII")
INFO_REQUEST = struct.Struct("<4sI")
RESULT = struct.Struct("<4sIBBHII10f")
DEVICE_INFO = struct.Struct("<4sIIIIB3x")

STATUS_OK = 0
STATUS_BAD_LENGTH = 1
STATUS_BAD_CRC = 2
STATUS_INFERENCE_FAILED = 3
STATUS_NAMES = {
    STATUS_OK: "ok",
    STATUS_BAD_LENGTH: "bad length",
    STATUS_BAD_CRC: "bad crc",
    STATUS_INFERENCE_FAILED: "inference failed",
}
RETRYABLE_STATUSES = {STATUS_BAD_LENGTH, STATUS_BAD_CRC}

WRITE_CHUNK = 4096


class EdgeDeviceError(RuntimeError):
    pass


@dataclass(frozen=True)
class DeviceInfo:
    frame_bytes: int
    model_bytes: int
    model_crc32: int
    num_classes: int


@dataclass(frozen=True)
class DeviceResult:
    seq: int
    status: int
    top_class: int
    preprocess_us: int
    invoke_us: int
    scores: tuple[float, ...]


def encode_frame_request(seq: int, frame: bytes) -> bytes:
    if len(frame) != FRAME_BYTES:
        raise ValueError(f"Frame must be {FRAME_BYTES} bytes, got {len(frame)}")
    return FRAME_HEADER.pack(FRAME_MAGIC, seq, len(frame), zlib.crc32(frame)) + frame


def encode_info_request(seq: int) -> bytes:
    return INFO_REQUEST.pack(INFO_MAGIC, seq)


def parse_result(data: bytes) -> DeviceResult:
    magic, seq, status, top_class, _, preprocess_us, invoke_us, *scores = RESULT.unpack(data)
    if magic != RESULT_MAGIC:
        raise EdgeDeviceError(f"Unexpected result magic {magic!r}")
    return DeviceResult(seq, status, top_class, preprocess_us, invoke_us, tuple(scores))


def parse_info(data: bytes) -> tuple[int, DeviceInfo]:
    magic, seq, frame_bytes, model_bytes, model_crc32, num_classes = DEVICE_INFO.unpack(data)
    if magic != DEVICE_INFO_MAGIC:
        raise EdgeDeviceError(f"Unexpected info magic {magic!r}")
    return seq, DeviceInfo(frame_bytes, model_bytes, model_crc32, num_classes)


def model_identity(model_path: Path) -> tuple[int, int]:
    """Size and zlib CRC-32 of a .tflite file, as the firmware reports for the embedded model."""
    data = Path(model_path).read_bytes()
    return len(data), zlib.crc32(data)


def matches_model(info: DeviceInfo, model_path: Path) -> bool:
    return (info.model_bytes, info.model_crc32) == model_identity(model_path)


class EdgeDevice:
    """Request/response client; `port` is a serial port name or an already-open serial-like object."""

    def __init__(self, port, baudrate: int = 115200, timeout: float = 15.0, attempts: int = 3):
        if isinstance(port, str):
            import serial

            port = serial.Serial(port, baudrate, timeout=timeout, write_timeout=timeout)
        self.serial = port
        self.attempts = attempts
        self.seq = 0

    def close(self) -> None:
        self.serial.close()

    def __enter__(self) -> "EdgeDevice":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def info(self) -> DeviceInfo:
        seq = self._next_seq()
        for attempt in range(self.attempts):
            self._flush_input()
            self.serial.write(encode_info_request(seq))
            try:
                reply = self._read_record(DEVICE_INFO_MAGIC, DEVICE_INFO.size, seq)
            except EdgeDeviceError:
                if attempt + 1 == self.attempts:
                    raise
                continue
            return parse_info(reply)[1]
        raise AssertionError("unreachable")

    def infer(self, frame: bytes) -> DeviceResult:
        seq = self._next_seq()
        request = encode_frame_request(seq, frame)
        last_error = "no attempt made"
        for _ in range(self.attempts):
            self._flush_input()
            for start in range(0, len(request), WRITE_CHUNK):
                self.serial.write(request[start:start + WRITE_CHUNK])
            try:
                result = parse_result(self._read_record(RESULT_MAGIC, RESULT.size, seq))
            except EdgeDeviceError as error:
                last_error = str(error)
                continue
            if result.status == STATUS_OK:
                return result
            last_error = f"device status {result.status} ({STATUS_NAMES.get(result.status, 'unknown')})"
            if result.status not in RETRYABLE_STATUSES:
                break
        raise EdgeDeviceError(f"Inference failed after {self.attempts} attempts: {last_error}")

    def _next_seq(self) -> int:
        self.seq = (self.seq + 1) & 0xFFFFFFFF
        return self.seq

    def _flush_input(self) -> None:
        reset = getattr(self.serial, "reset_input_buffer", None)
        if reset is not None:
            reset()

    def _read_exact(self, count: int) -> bytes:
        data = self.serial.read(count)
        if len(data) != count:
            raise EdgeDeviceError(f"Timed out waiting for {count} bytes from the device (got {len(data)})")
        return data

    def _read_record(self, magic: bytes, size: int, seq: int) -> bytes:
        """Scan the stream for `magic` (the CDC may carry stray bytes), then read the fixed-size record."""
        window = b""
        while True:
            window = (window + self._read_exact(1))[-len(magic):]
            if window != magic:
                continue
            record = magic + self._read_exact(size - len(magic))
            if struct.unpack_from("<I", record, len(magic))[0] == seq:
                return record
            window = b""
