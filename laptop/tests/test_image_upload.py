import sys
from unittest.mock import MagicMock

import pytest
from PIL import Image, ImageDraw

from tools import upload_image_uart
from tools.upload_dataset_image import convert_image_to_rgb565


def test_dataset_image_becomes_square_camera_frame(tmp_path):
    image = Image.new("RGB", (480, 240), (255, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((120, 0, 359, 239), fill=(0, 255, 0))
    draw.rectangle((360, 0, 479, 239), fill=(0, 0, 255))
    source = tmp_path / "source.png"
    image.save(source)

    payload = convert_image_to_rgb565(source).read_bytes()

    assert payload == b"\x07\xe0" * (240 * 240)


@pytest.mark.parametrize("size", [0, 224 * 224 * 2, 320 * 240 * 2])
def test_uploader_rejects_non_camera_frame_before_opening_port(tmp_path, monkeypatch, size):
    source = tmp_path / "frame.raw"
    source.write_bytes(bytes(size))
    serial_factory = MagicMock()
    monkeypatch.setattr(upload_image_uart.serial, "Serial", serial_factory)
    monkeypatch.setattr(upload_image_uart.time, "sleep", lambda _: None)
    monkeypatch.setattr(sys, "argv", ["upload_image_uart.py", "COM8", str(source)])

    with pytest.raises(ValueError, match="115200"):
        upload_image_uart.main()

    serial_factory.assert_not_called()


def test_uploader_sends_complete_camera_frame(tmp_path, monkeypatch):
    payload = b"\x07\xe0" * (240 * 240)
    source = tmp_path / "frame.raw"
    source.write_bytes(payload)
    serial_factory = MagicMock()
    serial_port = serial_factory.return_value.__enter__.return_value
    monkeypatch.setattr(upload_image_uart.serial, "Serial", serial_factory)
    monkeypatch.setattr(upload_image_uart.time, "sleep", lambda _: None)
    monkeypatch.setattr(sys, "argv", ["upload_image_uart.py", "COM8", str(source)])

    assert upload_image_uart.main() == 0
    serial_port.write.assert_called_once_with(payload)
