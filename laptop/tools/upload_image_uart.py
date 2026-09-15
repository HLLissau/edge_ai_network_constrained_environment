#!/usr/bin/env python3

from __future__ import annotations

import argparse
import time
from pathlib import Path

import serial


def read_until(serial_port: serial.Serial, needle: bytes, timeout_s: float) -> bytes:
    deadline = time.time() + timeout_s
    buffer = bytearray()
    while time.time() < deadline:
        chunk = serial_port.read(512)
        if chunk:
            buffer.extend(chunk)
            if needle in buffer:
                return bytes(buffer)
        else:
            time.sleep(0.05)
    raise TimeoutError(f"Timed out waiting for {needle!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload a raw RGB565 image to the ESP32 edge firmware over UART.")
    parser.add_argument("port", help="Serial port, e.g. /dev/ttyUSB0")
    parser.add_argument("image", type=Path, help="Path to the raw RGB565 image file")
    parser.add_argument("--baud", type=int, default=115200, help="UART baud rate")
    parser.add_argument(
        "--byte-count",
        type=int,
        default=0,
        help="Optional byte count to send to the firmware; defaults to the file size",
    )
    args = parser.parse_args()

    payload = args.image.read_bytes()
    byte_count = args.byte_count or len(payload)
    if byte_count != len(payload):
        raise ValueError(f"byte_count={byte_count} does not match file size {len(payload)}")

    with serial.Serial(args.port, args.baud, timeout=0.5) as serial_port:
        time.sleep(2.0)
        serial_port.reset_input_buffer()
        serial_port.write(f"upload_image {byte_count}\n".encode("utf-8"))
        serial_port.flush()
        read_until(serial_port, b"Send the image bytes now", timeout_s=10.0)
        serial_port.write(payload)
        serial_port.flush()
        time.sleep(1.0)
        output = serial_port.read_all()
        if output:
            print(output.decode("utf-8", errors="replace"))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
