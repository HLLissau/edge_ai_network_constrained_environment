#!/usr/bin/env python3

from __future__ import annotations

import argparse
import time
from pathlib import Path

import serial

CAMERA_FRAME_SIZE = 240 * 240 * 2


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Upload a 240x240 RGB565 camera frame to the ESP32 edge firmware over its USB CDC upload port."
    )
    parser.add_argument("port", help="Serial port for the image-upload CDC interface, e.g. COM8 or /dev/ttyACM1")
    parser.add_argument("image", type=Path, help="Path to the raw RGB565 image file")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate (ignored by USB CDC, kept for compatibility)")
    parser.add_argument(
        "--byte-count",
        type=int,
        default=0,
        help="Optional byte count to validate against the file size; defaults to the file size",
    )
    args = parser.parse_args()

    payload = args.image.read_bytes()
    byte_count = args.byte_count or len(payload)
    if byte_count != len(payload):
        raise ValueError(f"byte_count={byte_count} does not match file size {len(payload)}")
    if len(payload) != CAMERA_FRAME_SIZE:
        raise ValueError(f"Expected {CAMERA_FRAME_SIZE} bytes for a 240x240 RGB565 frame, got {len(payload)}")

    with serial.Serial(args.port, args.baud, timeout=0.5) as serial_port:
        time.sleep(0.2)
        serial_port.write(payload)
        serial_port.flush()
        time.sleep(1.0)

    print(f"Sent {len(payload)} bytes to {args.port}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

