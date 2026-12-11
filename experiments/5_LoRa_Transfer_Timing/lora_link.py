"""Wire formats and serial readers for the LoRa transfer-timing experiment.

Edge board (firmware/edge/apps/lora_experiment, USB CDC port 1), little-endian:
  laptop -> edge  IMG1: "IMG1" | seq u32 | len u32 | crc32 u32 | 224x224 RGB565 big-endian frame
  edge -> laptop  UPL1: "UPL1" | seq u32 | status u8 | variant_count u8 | reserved u16
                  LOC1: "LOC1" | seq u32 | result_id u16 | status u8 | class_index u8 |
                        confidence_per_mille u16 | retries u8 | ack_timeouts u8 | preprocess_us u32 |
                        invoke_us u32 | initial_wait_us u32 | airtime_us u32 | duty_wait_us u32 |
                        ack_wait_us u32 | total_us u32 | capture_us u32 | resize_us u32
                        (capture/resize are NOT_MEASURED = 0xFFFFFFFF without a camera)
                  VAR1: "VAR1" | seq u32 | image_id u16 | format u8 | quality u8 | status u8 |
                        reserved[3] | image_size u32 | encode_us u32 | edge_total_ms u32
                  END1: "END1" | seq u32 | status u8 | delivered u8 | reserved u16 | total_ms u32
  See firmware/edge/apps/lora_experiment/components/lora_exp_upload/include/upload_protocol.h.

Bridge board (firmware/receiver/apps/bridge_v2, USB CDC port 1), big-endian:
  LR packet : "LR" | ver u8 | type u8 | id u16 | frag u16 | frag_count u16 | payload_len u8 | payload
              (type 1 = legacy inference result: label_len u8 | label | confidence_per_mille u16;
               type 8 = result batch: count u8 | N * (image_id u32 | class_index u8 |
                       confidence_per_mille u16);
               type 7 = forward report: forward_us u32 | forwarded_bytes u32)
  LU image  : "LU" | ver u8 | type u8 | id u16 | width u16 | height u16 | format u8 | quality u8 |
              image_size u32 | json_size u32, then the image bytes and the JSON measurements.
  See firmware/common/message_experiment/include/message_protocol.h.
"""

from __future__ import annotations

import json
import logging
import queue
import struct
import threading
import time
import zlib
from dataclasses import dataclass

FRAME_BYTES = 224 * 224 * 2
WRITE_CHUNK = 4096

FRAME_HEADER = struct.Struct("<4sIII")
ACCEPT = struct.Struct("<4sIBBH")
LOCAL = struct.Struct("<4sIHBBHBBIIIIIIIII")
NOT_MEASURED = 0xFFFFFFFF
VARIANT = struct.Struct("<4sIHBBB3xIII")
END = struct.Struct("<4sIBBHI")
EDGE_RECORDS = {b"UPL1": ACCEPT, b"LOC1": LOCAL, b"VAR1": VARIANT, b"END1": END}

UPLOAD_OK = 0
UPLOAD_BAD_LENGTH = 1
UPLOAD_BAD_CRC = 2
UPLOAD_FAILED = 3
UPLOAD_BUSY = 4

VARIANT_STATUS = {0: "delivered", 1: "encode_failed", 2: "lora_failed"}
LOCAL_STATUS = {0: "delivered", 1: "inference_failed", 2: "lora_failed"}
FORMAT_RAW = 1
FORMAT_JPEG = 2

PROTOCOL_VERSION = 2
LR_HEADER = struct.Struct(">2sBBHHHB")
LU_HEADER = struct.Struct(">2sBBHHHBBII")
TYPE_RESULT, TYPE_IMAGE, TYPE_ACK, TYPE_METADATA, TYPE_START, TYPE_STATUS, TYPE_FORWARD = range(1, 8)
TYPE_RESULT_BATCH = 8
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
MAX_PACKET_BYTES = 255
MAX_LR_PAYLOAD = MAX_PACKET_BYTES - LR_HEADER.size
RESULT_BATCH_ENTRY = struct.Struct(">IBH")
MAX_RESULT_BATCH_COUNT = (MAX_LR_PAYLOAD - 1) // RESULT_BATCH_ENTRY.size
MAX_IMAGE_BYTES = FRAME_BYTES
MAX_JSON_BYTES = 1024

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Accept:
    seq: int
    status: int
    variant_count: int


@dataclass(frozen=True)
class LocalReport:
    seq: int
    result_id: int
    status: int
    class_index: int
    confidence_per_mille: int
    retries: int
    ack_timeouts: int
    preprocess_us: int
    invoke_us: int
    initial_wait_us: int
    airtime_us: int
    duty_wait_us: int
    ack_wait_us: int
    total_us: int
    capture_us: int
    resize_us: int


@dataclass(frozen=True)
class VariantReport:
    seq: int
    image_id: int
    image_format: int
    quality: int
    status: int
    image_size: int
    encode_us: int
    edge_total_ms: int


@dataclass(frozen=True)
class SweepEnd:
    seq: int
    status: int
    delivered: int
    total_ms: int


@dataclass(frozen=True)
class ReceivedImage:
    image_id: int
    image_format: int
    quality: int
    data: bytes
    measurements: dict


@dataclass(frozen=True)
class ForwardReport:
    image_id: int
    forward_us: int
    forwarded_bytes: int


@dataclass(frozen=True)
class BridgePacket:
    """Any other LR packet the bridge forwards (inference results, experiment status)."""
    packet_type: int
    message_id: int
    payload: bytes


@dataclass(frozen=True)
class InferenceResult:
    image_id: int
    class_index: int
    label: str
    confidence_per_mille: int


@dataclass(frozen=True)
class InferenceResultBatch:
    message_id: int
    results: tuple[InferenceResult, ...]
    packet_type: int = TYPE_RESULT_BATCH


def decode_result(payload: bytes) -> tuple[str, int]:
    """(label, confidence_per_mille) from an inference result payload."""
    if not payload or len(payload) != payload[0] + 3:
        raise ValueError(f"Malformed result payload of {len(payload)} bytes")
    label = payload[1:1 + payload[0]].decode("utf-8")
    return label, struct.unpack(">H", payload[-2:])[0]


def decode_result_batch(payload: bytes) -> tuple[InferenceResult, ...]:
    """Decode type-8 entries using the canonical ImageWoof model class order."""
    if not payload:
        raise ValueError("Missing result batch count")
    count = payload[0]
    if not 1 <= count <= MAX_RESULT_BATCH_COUNT or len(payload) != 1 + count * RESULT_BATCH_ENTRY.size:
        raise ValueError(f"Malformed result batch payload of {len(payload)} bytes")
    results = []
    for offset in range(1, len(payload), RESULT_BATCH_ENTRY.size):
        image_id, class_index, confidence = RESULT_BATCH_ENTRY.unpack_from(payload, offset)
        if class_index >= len(IMAGEWOOF_CLASSES):
            raise ValueError(f"Invalid ImageWoof class index {class_index}")
        if confidence > 1000:
            raise ValueError(f"Confidence out of range: {confidence}")
        results.append(InferenceResult(image_id, class_index, IMAGEWOOF_CLASSES[class_index], confidence))
    return tuple(results)


def encode_frame_request(seq: int, frame: bytes) -> bytes:
    if len(frame) != FRAME_BYTES:
        raise ValueError(f"Frame must be {FRAME_BYTES} bytes, got {len(frame)}")
    return FRAME_HEADER.pack(b"IMG1", seq, len(frame), zlib.crc32(frame)) + frame


class EdgeStreamParser:
    """Turns the edge's CDC byte stream into Accept/LocalReport/VariantReport/SweepEnd records."""

    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data: bytes) -> list:
        self.buffer += data
        records = []
        while True:
            starts = [i for i in (self.buffer.find(magic) for magic in EDGE_RECORDS) if i >= 0]
            if not starts:
                del self.buffer[:max(0, len(self.buffer) - 3)]  # keep a possible partial magic
                return records
            start = min(starts)
            layout = EDGE_RECORDS[bytes(self.buffer[start:start + 4])]
            if len(self.buffer) - start < layout.size:
                del self.buffer[:start]
                return records
            magic, *values = layout.unpack_from(self.buffer, start)
            del self.buffer[:start + layout.size]
            if magic == b"UPL1":
                records.append(Accept(values[0], values[1], values[2]))
            elif magic == b"LOC1":
                records.append(LocalReport(*values))
            elif magic == b"VAR1":
                records.append(VariantReport(*values))
            else:
                seq, status, delivered, _, total_ms = values
                records.append(SweepEnd(seq, status, delivered, total_ms))


class BridgeStreamParser:
    """Turns the bridge's CDC byte stream into image, report, legacy or batch result records."""

    def __init__(self):
        self.buffer = bytearray()

    def feed(self, data: bytes) -> list:
        self.buffer += data
        records = []
        while True:
            starts = [i for i in (self.buffer.find(b"LR\x02"), self.buffer.find(b"LU\x02")) if i >= 0]
            if not starts:
                del self.buffer[:max(0, len(self.buffer) - 2)]
                return records
            del self.buffer[:min(starts)]
            record, consumed = self._parse_head()
            if consumed == 0:
                return records
            del self.buffer[:consumed]
            if record is not None:
                records.append(record)

    def _parse_head(self):
        """Returns (record, bytes consumed); (None, 1) skips a false magic; (None, 0) waits for data."""
        if self.buffer[:2] == b"LR":
            if len(self.buffer) < LR_HEADER.size:
                return None, 0
            _, _, packet_type, message_id, fragment, count, length = LR_HEADER.unpack_from(self.buffer)
            if not TYPE_RESULT <= packet_type <= TYPE_RESULT_BATCH or count == 0 or fragment >= count:
                return None, 1
            if length > MAX_LR_PAYLOAD or (packet_type == TYPE_FORWARD and length != 8):
                return None, 1
            if packet_type == TYPE_RESULT_BATCH and (fragment != 0 or count != 1):
                return None, 1
            if len(self.buffer) < LR_HEADER.size + length:
                return None, 0
            payload = bytes(self.buffer[LR_HEADER.size:LR_HEADER.size + length])
            if packet_type == TYPE_FORWARD:
                return ForwardReport(message_id, *struct.unpack(">II", payload)), LR_HEADER.size + length
            if packet_type == TYPE_RESULT_BATCH:
                try:
                    batch = InferenceResultBatch(message_id, decode_result_batch(payload))
                except ValueError as error:
                    logger.warning("Dropping malformed LR type-8 result batch %d: %s", message_id, error)
                    return None, 1
                return batch, LR_HEADER.size + length
            return BridgePacket(packet_type, message_id, payload), LR_HEADER.size + length

        if len(self.buffer) < LU_HEADER.size:
            return None, 0
        (_, _, packet_type, message_id, width, height, image_format, quality,
         image_size, json_size) = LU_HEADER.unpack_from(self.buffer)
        if (packet_type != TYPE_IMAGE or (width, height) != (224, 224) or
                image_format not in (FORMAT_RAW, FORMAT_JPEG) or not 0 < image_size <= MAX_IMAGE_BYTES or
                not 0 < json_size <= MAX_JSON_BYTES):
            return None, 1
        total = LU_HEADER.size + image_size + json_size
        if len(self.buffer) < total:
            return None, 0
        image = bytes(self.buffer[LU_HEADER.size:LU_HEADER.size + image_size])
        try:
            measurements = json.loads(bytes(self.buffer[LU_HEADER.size + image_size:total]))
        except ValueError:
            return None, 1
        return ReceivedImage(message_id, image_format, quality, image, measurements), total


class SerialReader:
    """Background thread feeding a parser; each record is queued with the perf_counter time it completed."""

    def __init__(self, port, parser, name: str):
        self.port = port
        self.parser = parser
        self.records: queue.Queue = queue.Queue()
        self.error: Exception | None = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                data = self.port.read(max(1, getattr(self.port, "in_waiting", 0) or 0))
                if not data:
                    continue
                now = time.perf_counter()
                for record in self.parser.feed(data):
                    self.records.put((now, record))
        except Exception as error:  # surfaced to the main thread by get()
            self.error = error

    def get(self, timeout: float):
        """Next (timestamp, record); raises queue.Empty on timeout or the reader's own error."""
        deadline = time.monotonic() + timeout
        while True:
            if self.error is not None:
                raise RuntimeError(f"{self._thread.name} stopped: {self.error}") from self.error
            try:
                return self.records.get(timeout=min(0.5, max(0.0, deadline - time.monotonic())))
            except queue.Empty:
                if time.monotonic() >= deadline:
                    raise

    def drain(self) -> list:
        items = []
        while True:
            try:
                items.append(self.records.get_nowait())
            except queue.Empty:
                return items

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)
