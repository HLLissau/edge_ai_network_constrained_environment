"""LoRa time-on-air for image transfers, mirroring firmware/common/lora_profile/include/lora_profile.h.

Radio profile: 500 kHz bandwidth, coding rate 4/5, 8 preamble symbols, explicit header, payload CRC.
Only the image-data fragments are counted (no start/ACK/metadata messages, no retransmissions).
"""

from __future__ import annotations

import math

BANDWIDTH_HZ = 500_000
CODING_RATE = 5
PREAMBLE_SYMBOLS = 8
DUTY_CYCLE = 0.09
MAX_PACKET_BYTES = 255
HEADER_BYTES = 11
FRAGMENT_PAYLOAD = MAX_PACKET_BYTES - HEADER_BYTES  # 244 image bytes per fragment


def packet_airtime_us(spreading_factor: int, packet_bytes: int) -> int:
    """Integer port of lora_profile_airtime_us (CRC on, explicit header)."""
    if not 7 <= spreading_factor <= 12 or not 1 <= packet_bytes <= MAX_PACKET_BYTES:
        raise ValueError("Spreading factor must be 7-12 and packet size 1-255 bytes")
    symbol_numerator = (1 << spreading_factor) * 1_000_000
    low_rate = 1 if symbol_numerator >= BANDWIDTH_HZ * 16_000 else 0
    numerator = 8 * packet_bytes - 4 * spreading_factor + 28 + 16
    denominator = 4 * (spreading_factor - 2 * low_rate)
    coded_symbols = ((numerator + denominator - 1) // denominator) * CODING_RATE if numerator > 0 else 0
    quarter_symbols = 4 * (PREAMBLE_SYMBOLS + 8 + coded_symbols) + 17
    divisor = 4 * BANDWIDTH_HZ
    return (quarter_symbols * symbol_numerator + divisor - 1) // divisor


def fragment_count(image_bytes: int) -> int:
    return max(1, math.ceil(image_bytes / FRAGMENT_PAYLOAD))


def image_airtime_s(image_bytes: int, spreading_factor: int) -> float:
    """Total air time of the data fragments carrying `image_bytes` of image payload."""
    full, remainder = divmod(image_bytes, FRAGMENT_PAYLOAD)
    total_us = full * packet_airtime_us(spreading_factor, MAX_PACKET_BYTES)
    if remainder or image_bytes == 0:
        total_us += packet_airtime_us(spreading_factor, HEADER_BYTES + remainder)
    return total_us / 1e6


def duty_cycle_transfer_s(airtime_s: float) -> float:
    """Shortest wall-clock time for that air time under the firmware's 9 % duty cycle."""
    return airtime_s / DUTY_CYCLE


def result_packet_bytes(label: str) -> int:
    """Classification result packet: header + label length byte + label + u16 confidence (message_encode_result)."""
    return HEADER_BYTES + 1 + len(label.encode("utf-8")) + 2


def result_airtime_s(label: str, spreading_factor: int) -> float:
    return packet_airtime_us(spreading_factor, result_packet_bytes(label)) / 1e6
