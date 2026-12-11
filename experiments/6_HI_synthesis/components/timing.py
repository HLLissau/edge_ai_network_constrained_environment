"""Derive timing parameters from the experiment 5 transfer measurements."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from .hi_constants import ACK_BYTES as ACK_BYTES
from .hi_constants import (BANDWIDTH_HZ, CODING_RATE, DEFAULT_SPREADING_FACTOR,
                          FRAGMENT_BYTES, HEADER_BYTES, MAX_PACKET_BYTES, MAX_SPREADING_FACTOR,
                          METADATA_BYTES, MIN_SPREADING_FACTOR, PREAMBLE_SYMBOLS,
                          SUPPORTED_BANDWIDTHS_HZ)


def airtime_s(packet_bytes: int, spreading_factor: int = DEFAULT_SPREADING_FACTOR, *,
              bandwidth_hz: int = BANDWIDTH_HZ, coding_rate: int = CODING_RATE,
              preamble_symbols: int = PREAMBLE_SYMBOLS) -> float:
    """Firmware LoRa profile airtime, including explicit header and CRC."""
    if (not isinstance(packet_bytes, int) or not 1 <= packet_bytes <= MAX_PACKET_BYTES
            or not isinstance(spreading_factor, int)
            or not MIN_SPREADING_FACTOR <= spreading_factor <= MAX_SPREADING_FACTOR):
        raise ValueError("Invalid LoRa packet size or spreading factor")
    if bandwidth_hz not in SUPPORTED_BANDWIDTHS_HZ or not isinstance(bandwidth_hz, int):
        raise ValueError(f"LoRa bandwidth_hz must be one of {SUPPORTED_BANDWIDTHS_HZ}")
    if not isinstance(coding_rate, int) or not 5 <= coding_rate <= 8:
        raise ValueError("LoRa coding_rate must be a denominator from 5 to 8 (4/5 through 4/8)")
    if not isinstance(preamble_symbols, int) or not 6 <= preamble_symbols <= 65535:
        raise ValueError("LoRa preamble_symbols must be an integer from 6 to 65535")
    low_rate = (1 << spreading_factor) * 1_000_000 >= bandwidth_hz * 16_000
    numerator = 8 * packet_bytes - 4 * spreading_factor + 28 + 16
    denominator = 4 * (spreading_factor - 2 * int(low_rate))
    coded = max(0, (numerator + denominator - 1) // denominator) * coding_rate
    quarter_symbols = 4 * (preamble_symbols + 8 + coded) + 17
    divisor = 4 * bandwidth_hz
    microseconds = (quarter_symbols * (1 << spreading_factor) * 1_000_000 + divisor - 1) // divisor
    return microseconds / 1_000_000


def image_packets(size_bytes: int) -> list[int]:
    if size_bytes <= 0:
        raise ValueError("Image size must be positive")
    full, remainder = divmod(size_bytes, FRAGMENT_BYTES)
    return ([HEADER_BYTES + FRAGMENT_BYTES] * full +
            ([HEADER_BYTES + remainder] if remainder else []) + [METADATA_BYTES])


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def _values(rows: list[dict[str, str]], field: str) -> list[float]:
    return [float(row[field]) for row in rows if row.get(field, "") != ""]


def _mean(rows: list[dict[str, str]], field: str, scale: float) -> float:
    values = _values(rows, field)
    if not values:
        raise ValueError(f"No measurements for {field}")
    return mean(values) / scale


def _interpolate(values: dict[int, float], quality: int) -> float:
    if quality in values:
        return values[quality]
    lower = [q for q in values if q < quality]
    upper = [q for q in values if q > quality]
    if not lower or not upper:
        raise ValueError(f"Cannot interpolate timing for JPEG quality {quality}")
    lo, hi = max(lower), min(upper)
    return values[lo] + (values[hi] - values[lo]) * (quality - lo) / (hi - lo)


@dataclass(frozen=True)
class Timings:
    capture_s: float
    resize_s: float
    preprocess_s: float
    inference_s: float
    fragment_s: float
    fragment_overhead_s: float
    result_ack_wait_s: float
    ack_timeout_s: float
    encode_s: dict[int, float]
    cloud_decode_s: dict[str, float]
    cloud_inference_s: dict[str, float]

    def encode(self, quality: str) -> float:
        return 0.0 if quality == "raw" else _interpolate(self.encode_s, int(quality))

    def cloud(self, quality: str) -> float:
        if quality == "raw":
            return self.cloud_decode_s["raw"] + self.cloud_inference_s["raw"]
        q = int(quality)
        decode = {int(k): v for k, v in self.cloud_decode_s.items() if k != "raw"}
        inference = {int(k): v for k, v in self.cloud_inference_s.items() if k != "raw"}
        return _interpolate(decode, q) + _interpolate(inference, q)


def load_timings(run_dirs: list[Path]) -> Timings:
    local = [row for directory in run_dirs for row in _read_csv(directory / "local.csv")]
    transfers = [row for directory in run_dirs for row in _read_csv(directory / "transfers.csv")]
    clean = [row for row in transfers if row["format"] == "JPEG"
             and row["edge_status"] == "delivered" and row["data_retries"] == "0"
             and row["data_ack_timeouts"] == "0"
             and row.get("sender_elapsed_ms") and row.get("edge_airtime_ms")
             and row.get("edge_duty_wait_ms")]
    fragments = sum(math.ceil(int(row["image_size_bytes"]) / FRAGMENT_BYTES) for row in clean)
    if not fragments:
        raise ValueError("No successful, retry-free JPEG transfers for fragment timing")
    elapsed = sum(float(row["sender_elapsed_ms"]) - float(row["edge_duty_wait_ms"])
                  for row in clean) / 1000
    data_airtime = sum(float(row["edge_airtime_ms"]) for row in clean) / 1000
    if elapsed < data_airtime:
        raise ValueError("Measured fragment duration is shorter than its airtime")
    qualities = sorted({int(row["jpeg_quality"]) for row in transfers
                        if row["format"] == "JPEG" and row["jpeg_quality"]})
    encode = {q: _mean([r for r in transfers if r["format"] == "JPEG"
                        and r["jpeg_quality"] == str(q)], "edge_encode_us", 1_000_000)
              for q in qualities}
    groups = {"raw": [r for r in transfers if r["format"] == "RAW"]}
    groups.update({str(q): [r for r in transfers if r["format"] == "JPEG"
                            and r["jpeg_quality"] == str(q)] for q in qualities})
    decode = {key: _mean(rows, "cloud_decode_ms", 1000) for key, rows in groups.items()}
    inference = {key: _mean(rows, "cloud_infer_ms", 1000) for key, rows in groups.items()}
    no_retry_local = [r for r in local if r["edge_status"] == "delivered"
                      and r["result_retries"] == "0"]
    return Timings(
        _mean(local, "edge_capture_us", 1_000_000),
        _mean(local, "edge_resize_us", 1_000_000),
        _mean(local, "edge_preprocess_us", 1_000_000),
        _mean(local, "edge_invoke_us", 1_000_000),
        elapsed / fragments, (elapsed - data_airtime) / fragments,
        _mean(no_retry_local, "result_ack_wait_us", 1_000_000),
        _mean(transfers, "ack_timeout_ms", 1000),
        encode, decode, inference,
    )
