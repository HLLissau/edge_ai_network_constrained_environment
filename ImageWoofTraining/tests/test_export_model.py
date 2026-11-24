import csv
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from export_model import export_reserved_holdout


def test_holdout_export_uses_camera_sized_uploads_and_model_sized_inputs(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGB", (480, 240), (0, 255, 0)).save(source)
    output = tmp_path / "holdout"

    export_reserved_holdout([str(source)], [0], ["dog"], output, 224, 224)

    assert (output / "rgb565_upload" / "sample_00000.bin").read_bytes() == (
        b"\x07\xe0" * (240 * 240)
    )
    assert (output / "rgb565_model" / "sample_00000.bin").read_bytes() == (
        b"\x07\xe0" * (224 * 224)
    )
    with (output / "manifest.csv").open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert (row["upload_width"], row["upload_height"], row["upload_bytes"]) == (
        "240", "240", "115200"
    )
