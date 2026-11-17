import json
import struct
import sys
import zlib
from pathlib import Path
from unittest.mock import patch

import pytest

EXPERIMENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXPERIMENT))
import edge_device  # noqa: E402
import run_experiment  # noqa: E402

SCORES = (0.0, 0.5, 0.25, 0.125, 0.0625, 0.03125, 0.015625, 0.0078125, 0.00390625, 0.001953125)

# Golden vectors shared with firmware/edge/apps/usb_infer's protocol tests.
GOLDEN_FRAME_HEADER = bytes.fromhex("49 4d 47 31 05 00 00 00 00 88 01 00 26 39 f4 cb")
GOLDEN_INFO_REQUEST = bytes.fromhex("49 4e 46 31 09 00 00 00")
GOLDEN_INFO = bytes.fromhex("4e 46 4f 31 09 00 00 00 00 88 01 00 18 7d 0f 00 ef be ad de 0a 00 00 00")
GOLDEN_RESULT = bytes.fromhex(
    "52 45 53 31 05 00 00 00 00 01 00 00 88 f5 04 00 20 29 1b 00 "
    "00 00 00 00 00 00 00 3f 00 00 80 3e 00 00 00 3e 00 00 80 3d "
    "00 00 00 3d 00 00 80 3c 00 00 00 3c 00 00 80 3b 00 00 00 3b"
)
GOLDEN_BAD_CRC_RESULT = bytes.fromhex("52 45 53 31 06 00 00 00 02") + bytes(51)


def result_record(seq, status=edge_device.STATUS_OK, top_class=1):
    return edge_device.RESULT.pack(
        edge_device.RESULT_MAGIC, seq, status, top_class, 0, 325000, 1780000, *SCORES
    )


def info_record(seq, model_bytes=1015064, model_crc32=0xDEADBEEF):
    return edge_device.DEVICE_INFO.pack(
        edge_device.DEVICE_INFO_MAGIC, seq, edge_device.FRAME_BYTES, model_bytes, model_crc32, 10
    )


class FakeSerial:
    """Answers each request header with the next scripted reply; empty replies model a silent board."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        self.rx = bytearray()

    def write(self, data):
        if data[:4] in (edge_device.FRAME_MAGIC, edge_device.INFO_MAGIC):
            seq = struct.unpack_from("<I", data, 4)[0]
            self.requests.append(data[:4])
            reply = self.replies.pop(0)
            self.rx += reply(seq) if callable(reply) else reply

    def read(self, count):
        taken = bytes(self.rx[:count])
        del self.rx[:count]
        return taken

    def reset_input_buffer(self):
        self.rx.clear()

    def close(self):
        pass


def test_golden_vectors_match_the_documented_wire_format():
    assert edge_device.FRAME_HEADER.pack(edge_device.FRAME_MAGIC, 5, 100352, zlib.crc32(b"123456789")) == GOLDEN_FRAME_HEADER
    assert edge_device.encode_info_request(9) == GOLDEN_INFO_REQUEST
    assert edge_device.RESULT.size == 60 and edge_device.DEVICE_INFO.size == 24

    seq, info = edge_device.parse_info(GOLDEN_INFO)
    assert (seq, info) == (9, edge_device.DeviceInfo(edge_device.FRAME_BYTES, 1015064, 0xDEADBEEF, 10))

    result = edge_device.parse_result(GOLDEN_RESULT)
    assert (result.seq, result.status, result.top_class) == (5, 0, 1)
    assert (result.preprocess_us, result.invoke_us, result.scores) == (325000, 1780000, SCORES)
    assert edge_device.parse_result(GOLDEN_BAD_CRC_RESULT).status == edge_device.STATUS_BAD_CRC


def test_frame_request_carries_length_and_crc():
    frame = bytes(range(256)) * (edge_device.FRAME_BYTES // 256)
    request = edge_device.encode_frame_request(7, frame)
    magic, seq, length, crc = edge_device.FRAME_HEADER.unpack_from(request)
    assert (magic, seq, length, crc) == (b"IMG1", 7, edge_device.FRAME_BYTES, zlib.crc32(frame))
    assert request[edge_device.FRAME_HEADER.size:] == frame
    with pytest.raises(ValueError, match="Frame must be"):
        edge_device.encode_frame_request(1, frame[:-1])


def test_infer_skips_noise_and_stale_responses():
    noise = b"I (123) log line\r\nRES"
    stale = lambda seq: result_record(seq + 100, top_class=9)
    device = edge_device.EdgeDevice(FakeSerial([lambda seq: noise + stale(seq) + result_record(seq, top_class=3)]))
    result = device.infer(bytes(edge_device.FRAME_BYTES))
    assert (result.top_class, result.scores) == (3, SCORES)


def test_infer_retries_only_transient_failures():
    frame = bytes(edge_device.FRAME_BYTES)
    transient = FakeSerial([
        lambda seq: result_record(seq, edge_device.STATUS_BAD_CRC),
        b"",
        lambda seq: result_record(seq),
    ])
    assert edge_device.EdgeDevice(transient).infer(frame).status == edge_device.STATUS_OK
    assert len(transient.requests) == 3

    failing = FakeSerial([lambda seq: result_record(seq, edge_device.STATUS_INFERENCE_FAILED)])
    with pytest.raises(edge_device.EdgeDeviceError, match="inference failed"):
        edge_device.EdgeDevice(failing).infer(frame)
    assert len(failing.requests) == 1

    silent = FakeSerial([b"", b"", b""])
    with pytest.raises(edge_device.EdgeDeviceError, match="Timed out"):
        edge_device.EdgeDevice(silent, attempts=3).infer(frame)


def test_device_info_round_trip_and_model_identity(tmp_path):
    model = tmp_path / "model.tflite"
    model.write_bytes(b"\x01\x02\x03" * 100)
    size, crc = edge_device.model_identity(model)
    device = edge_device.EdgeDevice(FakeSerial([lambda seq: info_record(seq, size, crc)]))
    info = device.info()
    assert edge_device.matches_model(info, model)
    model.write_bytes(b"different")
    assert not edge_device.matches_model(info, model)


def test_device_edge_model_waits_for_the_right_model_to_be_flashed(tmp_path):
    model = tmp_path / "model.tflite"
    model.write_bytes(b"model-bytes" * 50)
    config = tmp_path / "export_config.json"
    config.write_text(json.dumps({"class_names": run_experiment.BREEDS}), encoding="utf-8")
    spec = run_experiment.EdgeModelSpec("custom", "custom", model, config)
    size, crc = edge_device.model_identity(model)

    boards = [
        edge_device.EdgeDevice(FakeSerial([lambda seq: info_record(seq, 123, 0xDEADBEEF)])),
        edge_device.EdgeDevice(FakeSerial([lambda seq: info_record(seq, size, crc), lambda seq: result_record(seq, top_class=2)])),
    ]
    prompts = []
    with patch.object(run_experiment.edge_device, "EdgeDevice", side_effect=boards):
        edge = run_experiment.DeviceEdgeModel.connect("COM_TEST", spec, prompt=prompts.append)

    assert len(prompts) == 1 and "Flash it" in prompts[0]
    breed, scores = edge.predict(bytes(edge_device.FRAME_BYTES))
    assert (breed, scores) == (run_experiment.BREEDS[2], list(SCORES))
    assert edge.timings == [(325000, 1780000)]


def test_device_edge_model_rejects_a_class_order_mismatch(tmp_path):
    model = tmp_path / "model.tflite"
    model.write_bytes(b"x")
    config = tmp_path / "export_config.json"
    config.write_text(json.dumps({"class_names": list(reversed(run_experiment.BREEDS))}), encoding="utf-8")
    spec = run_experiment.EdgeModelSpec("custom", "custom", model, config)
    with pytest.raises(ValueError, match="class order"):
        run_experiment.DeviceEdgeModel.connect("COM_TEST", spec, prompt=lambda _: None)


def test_device_rejects_non_ten_class_settings_before_connecting(tmp_path):
    spec = run_experiment.EdgeModelSpec("custom", "custom", tmp_path / "model", tmp_path / "config")
    with patch.object(run_experiment.edge_device, "EdgeDevice") as device, \
         pytest.raises(ValueError, match="requires 10 classes"):
        run_experiment.DeviceEdgeModel.connect("COM_TEST", spec, names=["cat", "dog"])
    device.assert_not_called()
