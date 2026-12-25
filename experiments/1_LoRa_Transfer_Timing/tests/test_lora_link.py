import json
import struct
import sys
import time
import zlib
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import lora_link  # noqa: E402
import run_experiment  # noqa: E402

# Golden bytes shared with firmware/edge/apps/lora_experiment/components/lora_exp_upload/tests.
ACCEPT_BYTES = bytes([*b"UPL1", 0x04, 0x03, 0x02, 0x01, 2, 15, 0, 0])
VARIANT_BYTES = bytes([*b"VAR1", 7, 0, 0, 0, 0xEF, 0xBE, 2, 90, 2, 0, 0, 0,
                       0x00, 0x88, 0x01, 0x00, 0x44, 0x33, 0x22, 0x11, 0xD0, 0xC0, 0xB0, 0xA0])
END_BYTES = bytes([*b"END1", 7, 0, 0, 0, 3, 14, 0, 0, 0xA0, 0xBB, 0x0D, 0x00])
LOCAL_BYTES = bytes([*b"LOC1", 7, 0, 0, 0, 0x34, 0x12, 2, 9, 0x69, 0x03, 1, 2,
                     0x04, 0x03, 0x02, 0x01, 0x08, 0x07, 0x06, 0x05, 0x0A, 0x00, 0x00, 0x00,
                     0x40, 0x4B, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xBB, 0x4B, 0x4C, 0x00,
                     0xD0, 0xC0, 0xB0, 0xA0, 0x40, 0xE2, 0x01, 0x00, 0xFF, 0xFF, 0xFF, 0xFF])


def feed_bytewise(parser, data: bytes) -> list:
    records = []
    for value in data:
        records += parser.feed(bytes([value]))
    return records


def test_edge_parser_matches_firmware_golden_bytes_split_and_with_garbage():
    records = feed_bytewise(lora_link.EdgeStreamParser(), b"I (12) log UPL" + ACCEPT_BYTES + b"\x00junk"
                            + LOCAL_BYTES + VARIANT_BYTES + END_BYTES)
    assert records == [
        lora_link.Accept(0x01020304, lora_link.UPLOAD_BAD_CRC, 15),
        lora_link.LocalReport(7, 0x1234, 2, 9, 873, 1, 2, 0x01020304, 0x05060708, 10, 19264, 0, 5000123,
                              0xA0B0C0D0, 123456, lora_link.NOT_MEASURED),
        lora_link.VariantReport(7, 0xBEEF, 2, 90, 2, 100352, 0x11223344, 0xA0B0C0D0),
        lora_link.SweepEnd(7, 3, 14, 900000),
    ]


def test_decode_result_payload():
    assert lora_link.decode_result(bytes([6]) + b"Beagle" + b"\x03\x69") == ("Beagle", 873)
    with pytest.raises(ValueError):
        lora_link.decode_result(bytes([7]) + b"Beagle" + b"\x03\x69")


def test_result_batch_payload_uses_canonical_classes_and_validates_bounds():
    single = bytes([1]) + struct.pack(">IBH", 0x01020304, 1, 1000)
    assert lora_link.decode_result_batch(single) == (
        lora_link.InferenceResult(0x01020304, 1, "Rhodesian Ridgeback", 1000),
    )

    entries = b"".join(struct.pack(">IBH", i, i % 10, i * 29) for i in range(34))
    payload = bytes([34]) + entries
    decoded = lora_link.decode_result_batch(payload)
    assert len(decoded) == 34
    assert decoded[0].label == "Shih-Tzu" and decoded[1].label == "Rhodesian Ridgeback"
    assert decoded[-1] == lora_link.InferenceResult(33, 3, "English Foxhound", 957)
    assert len(payload) == 239 and lora_link.MAX_RESULT_BATCH_COUNT == 34

    for malformed in (b"", b"\x00", b"\x01" + entries[:6],
                      bytes([35]) + entries + b"\x00" * 7):
        with pytest.raises(ValueError):
            lora_link.decode_result_batch(malformed)
    with pytest.raises(ValueError):
        lora_link.decode_result_batch(bytes([1]) + struct.pack(">IBH", 1, 10, 100))
    with pytest.raises(ValueError):
        lora_link.decode_result_batch(bytes([1]) + struct.pack(">IBH", 1, 0, 1001))


def test_frame_request_header_and_size_check():
    frame = bytes(range(256)) * (lora_link.FRAME_BYTES // 256) + bytes(lora_link.FRAME_BYTES % 256)
    request = lora_link.encode_frame_request(9, frame)
    assert request[:16] == struct.pack("<4sIII", b"IMG1", 9, lora_link.FRAME_BYTES, zlib.crc32(frame))
    assert request[16:] == frame
    with pytest.raises(ValueError):
        lora_link.encode_frame_request(1, b"short")


def lu_packet(image_id: int, image_format: int, quality: int, data: bytes, measurements: dict) -> bytes:
    text = json.dumps(measurements).encode()
    return lora_link.LU_HEADER.pack(b"LU", 2, 2, image_id, 224, 224, image_format, quality,
                                    len(data), len(text)) + data + text


def forward_packet(image_id: int, forward_us: int, forwarded: int) -> bytes:
    return lora_link.LR_HEADER.pack(b"LR", 2, 7, image_id, 0, 1, 8) + struct.pack(">II", forward_us, forwarded)


def result_batch_packet(message_id: int, payload: bytes) -> bytes:
    return lora_link.LR_HEADER.pack(b"LR", 2, lora_link.TYPE_RESULT_BATCH, message_id, 0, 1,
                                    len(payload)) + payload


def test_bridge_parser_reads_images_forward_reports_and_resyncs():
    status = lora_link.LR_HEADER.pack(b"LR", 2, 6, 3, 0, 1, 2) + b"ok"
    bad_forward = lora_link.LR_HEADER.pack(b"LR", 2, 7, 1, 0, 1, 4)  # forward report must carry 8 bytes
    stream = (b"noise LU\x02" + bad_forward + forward_packet(5, 1234, 2049)
              + lu_packet(5, 2, 80, b"\xff\xd8jpeg", {"transfer_duration_ms": 77}) + status)
    records = feed_bytewise(lora_link.BridgeStreamParser(), stream)
    assert records == [
        lora_link.ForwardReport(5, 1234, 2049),
        lora_link.ReceivedImage(5, 2, 80, b"\xff\xd8jpeg", {"transfer_duration_ms": 77}),
        lora_link.BridgePacket(6, 3, b"ok"),
    ]


def test_bridge_parser_decodes_batches_without_changing_type1_results():
    payload = bytes([2]) + struct.pack(">IBH", 0x01020304, 0, 812) + struct.pack(">IBH", 9, 9, 1000)
    old_result = result_packet(7, "Shih-Tzu", 812)
    records = feed_bytewise(lora_link.BridgeStreamParser(),
                            old_result + result_batch_packet(8, payload))
    assert records == [
        lora_link.BridgePacket(lora_link.TYPE_RESULT, 7,
                               bytes([8]) + b"Shih-Tzu" + struct.pack(">H", 812)),
        lora_link.InferenceResultBatch(8, (
            lora_link.InferenceResult(0x01020304, 0, "Shih-Tzu", 812),
            lora_link.InferenceResult(9, 9, "Dingo", 1000),
        )),
    ]


def test_bridge_parser_logs_and_drops_malformed_batch(caplog):
    payload = bytes([1]) + struct.pack(">IBH", 17, 0, 1001)
    records = lora_link.BridgeStreamParser().feed(result_batch_packet(21, payload))
    assert records == []
    assert "Dropping malformed LR type-8 result batch 21" in caplog.text
    assert "Confidence out of range: 1001" in caplog.text



def result_packet(result_id: int, label: str, per_mille: int) -> bytes:
    payload = bytes([len(label)]) + label.encode() + struct.pack(">H", per_mille)
    return lora_link.LR_HEADER.pack(b"LR", 2, 1, result_id, 0, 1, len(payload)) + payload


class FakeEdgePort:
    """Answers an IMG1 upload with an accept, the local path, one delivered RAW variant, one failed JPEG and an end."""

    def __init__(self, bridge):
        self.bridge = bridge
        self.written = bytearray()
        self.outgoing = bytearray()
        self.closed = False

    def write(self, data):
        self.written += data
        if len(self.written) >= 16 + lora_link.FRAME_BYTES:
            seq = struct.unpack_from("<I", self.written, 4)[0]
            frame = bytes(self.written[16:16 + lora_link.FRAME_BYTES])
            assert zlib.crc32(frame) == struct.unpack_from("<I", self.written, 12)[0]
            del self.written[:16 + lora_link.FRAME_BYTES]
            image_id = 40 + seq * 2
            self.outgoing += struct.pack("<4sIBBH", b"UPL1", seq, 0, 2, 0)
            result_id = image_id - 1
            self.bridge.outgoing += result_packet(result_id, "Shih-Tzu", 812)
            self.bridge.outgoing += forward_packet(result_id, 300, 23)
            self.outgoing += lora_link.LOCAL.pack(b"LOC1", seq, result_id, 0, 0, 812, 0, 0, 2000, 400000, 5,
                                                  19000, 0, 60000, 480000, 70000, lora_link.NOT_MEASURED)
            self.bridge.outgoing += forward_packet(image_id, 900, len(frame) + 600)
            self.bridge.outgoing += lu_packet(image_id, 1, 0, frame, {
                "transfer_duration_ms": 5000, "edge_duty_wait_ms": 12, "data_retries": 1})
            self.outgoing += struct.pack("<4sIHBBB3xIII", b"VAR1", seq, image_id, 1, 0, 0, len(frame), 0, 5100)
            self.outgoing += struct.pack("<4sIHBBB3xIII", b"VAR1", seq, image_id + 1, 2, 90, 2, 3000, 1500, 9000)
            self.outgoing += struct.pack("<4sIBBHI", b"END1", seq, 3, 1, 0, 14100)
        return len(data)

    def flush(self):
        pass

    @property
    def in_waiting(self):
        return len(self.outgoing)

    def read(self, size):
        if not self.outgoing:
            time.sleep(0.01)
            return b""
        data = bytes(self.outgoing[:size])
        del self.outgoing[:size]
        return data

    def close(self):
        self.closed = True


class FakeBridgePort(FakeEdgePort):
    def __init__(self):
        self.outgoing = bytearray()
        self.closed = False


class FakeClassifier:
    def __init__(self, batch_size, settings):
        self.label = settings["classes"][0]["name"]
        self.calls = 0

    def predict(self, images):
        assert len(images) == 1 and images[0].shape == (224, 224, 3)
        self.calls += 1
        return [(self.label, [0.9, 0.1])]


def test_runner_uploads_collects_timings_classifies_and_resumes(tmp_path):
    settings = run_experiment.effective_settings(run_experiment.DEFAULT_SETTINGS)
    folder = settings["classes"][0]["folder"]
    (tmp_path / "data" / folder).mkdir(parents=True)
    for name in ("a.png", "b.png"):
        Image.fromarray(np.full((240, 300, 3), 120, dtype=np.uint8)).save(tmp_path / "data" / folder / name)

    bridge = FakeBridgePort()
    edge = FakeEdgePort(bridge)
    ports = {"EDGE": edge, "BRIDGE": bridge}
    output = tmp_path / "out"
    args = run_experiment.parse_args(["--edge-port", "EDGE", "--bridge-port", "BRIDGE", "--output", str(output),
                                      "--input", str(tmp_path / "data"), "--limit-per-class", "1",
                                      "--bridge-grace", "2"])
    run_experiment.run(args, open_serial=ports.__getitem__, classifier_factory=FakeClassifier, log=lambda *_: None)

    rows = run_experiment.read_rows(output / "transfers.csv")
    assert [(row["format"], row["edge_status"], row["received"]) for row in rows] == [
        ("RAW", "delivered", "1"), ("JPEG", "lora_failed", "0")]
    raw = rows[0]
    assert raw["image_id"] == "42" and raw["transfer_duration_ms"] == "5000"
    assert raw["edge_duty_wait_ms"] == "12" and raw["forward_us"] == "900"
    assert raw["correct"] == "1" and raw["laptop_variant_ms"] != ""
    assert raw["bpp"] == "16.000000"
    assert raw["cloud_confidence"] == "0.9000" and float(raw["cloud_infer_ms"]) >= 0
    assert float(raw["cloud_decode_ms"]) >= 0 and rows[1]["cloud_infer_ms"] == ""
    assert edge.closed and bridge.closed

    metrics = run_experiment.read_rows(output / "metrics.csv")
    assert [(m["format"], m["jpeg_quality"], m["delivery_rate"], m["accuracy"]) for m in metrics] == [
        ("RAW", "", "1.0000", "1.0000"), ("JPEG", "90", "0.0000", "")]
    assert metrics[0]["mean_cloud_infer_ms"] != "" and metrics[1]["mean_cloud_infer_ms"] == ""

    [local] = run_experiment.read_rows(output / "local.csv")
    assert (local["result_id"], local["edge_status"], local["edge_prediction"], local["edge_confidence"]) == (
        "41", "delivered", "Shih-Tzu", "0.812")
    assert (local["received"], local["correct"], local["forward_us"]) == ("1", "1", "300")
    assert (local["edge_invoke_us"], local["result_airtime_us"], local["edge_local_total_us"]) == (
        "400000", "19000", "480000")
    assert local["laptop_local_ms"] != ""
    assert (local["edge_capture_us"], local["edge_resize_us"]) == ("70000", "")
    assert float(local["report_unix_s"]) <= float(rows[0]["report_unix_s"]) <= float(rows[1]["report_unix_s"])
    assert abs(float(rows[1]["report_unix_s"]) - time.time()) < 60
    [local_metrics] = run_experiment.read_rows(output / "local_metrics.csv")
    assert (local_metrics["delivery_rate"], local_metrics["accuracy"]) == ("1.0000", "1.0000")
    assert local_metrics["mean_edge_invoke_us"] == "400000.000"

    resumed = run_experiment.parse_args(["--edge-port", "EDGE", "--bridge-port", "BRIDGE", "--output", str(output),
                                         "--input", str(tmp_path / "data"), "--limit-per-class", "2", "--skip-cloud",
                                         "--bridge-grace", "2"])
    run_experiment.run(resumed, open_serial={"EDGE": FakeEdgePort(bridge := FakeBridgePort()),
                                             "BRIDGE": bridge}.__getitem__, log=lambda *_: None)
    rows = run_experiment.read_rows(output / "transfers.csv")
    assert [row["upload_seq"] for row in rows] == ["1", "1", "2", "2"]
    assert rows[2]["sample"].endswith("b.png") and rows[2]["prediction"] == ""
    assert len(run_experiment.read_rows(output / "local.csv")) == 2


def test_runner_refuses_to_resume_a_run_with_old_columns(tmp_path):
    output = tmp_path / "out"
    output.mkdir()
    (output / "transfers.csv").write_text("sample,label\n", encoding="utf-8")
    folder = run_experiment.effective_settings(run_experiment.DEFAULT_SETTINGS)["classes"][0]["folder"]
    (tmp_path / "data" / folder).mkdir(parents=True)
    Image.fromarray(np.zeros((8, 8, 3), dtype=np.uint8)).save(tmp_path / "data" / folder / "a.png")
    args = run_experiment.parse_args(["--edge-port", "EDGE", "--bridge-port", "BRIDGE", "--output", str(output),
                                      "--input", str(tmp_path / "data")])
    with pytest.raises(SystemExit, match="--run"):
        run_experiment.run(args, open_serial=lambda _: pytest.fail("must not open ports"), log=lambda *_: None)
