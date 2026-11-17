import csv
import json
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from PIL import Image

EXPERIMENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXPERIMENT))
import jpeg_ai_codec  # noqa: E402
import run_comparison  # noqa: E402
import run_experiment as exp3  # noqa: E402


@pytest.mark.parametrize("value", ["0", "-1", "0.001", "0.015", "nan", "inf", "bad"])
def test_invalid_bitrate(value):
    with pytest.raises(SystemExit):
        run_comparison.main(["--jpeg-ai-bpp", value])


class FakeCodec:
    jobs = []
    sources = {}

    def __init__(self, work_dir, repo, image, parallel):
        pass

    def run(self, sources, jobs):
        self.__class__.jobs = jobs
        self.__class__.sources = sources
        return {
            job.name: jpeg_ai_codec.CodecResult(
                job.name, job.target_bpp_x100 * 10,
                np.full((224, 224, 3), job.target_bpp_x100, dtype=np.uint8), 1.0, 0.1,
            )
            for job in jobs
        }


class FakeCloud:
    def __init__(self, batch_size):
        self.batch_size = batch_size

    def predict(self, images):
        return [(exp3.BREEDS[int(image[0, 0, 0]) % len(exp3.BREEDS)],
                 [1.0 / len(exp3.BREEDS)] * len(exp3.BREEDS)) for image in images]


def test_jpeg_ai_only_outputs_experiment_3_format(tmp_path):
    dataset = tmp_path / "input"
    for index, (_, synset, _) in enumerate(exp3.IMAGEWOOF_CLASSES[:2]):
        folder = dataset / synset
        folder.mkdir(parents=True)
        for variant in range(2):
            image = np.full((224, 224, 3), 30 * index + variant, dtype=np.uint8)
            Image.fromarray(image).save(folder / f"image{variant}.png")
    output = tmp_path / "output"
    args = ["--input", str(dataset), "--output", str(output), "--limit-per-class", "1",
            "--jpeg-ai-bpp", "0.08", "0.04", "0.08"]
    with patch.object(run_comparison, "JpegAiCodec", FakeCodec), \
         patch.object(exp3, "CloudModel", FakeCloud), \
         patch.object(exp3, "run_edge_model", side_effect=AssertionError("edge inference ran")), \
         patch.object(exp3.jpge_codec, "encode_rgb565_be", side_effect=AssertionError("jpge ran")):
        run_comparison.main(args)

    assert len(FakeCodec.jobs) == 4
    assert {job.target_bpp_x100 for job in FakeCodec.jobs} == {4, 8}
    with (output / "metrics.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    expected_fields = exp3.summarize("sample", "cloud", 0.04, [{
        "image": "sample", "true_label": exp3.BREEDS[0], "prediction": exp3.BREEDS[0],
        "scores": {}, "size_bytes": 1,
    }])
    assert list(rows[0]) == list(expected_fields)
    assert [row["Variant"] for row in rows] == ["jpegai_bpp4", "jpegai_bpp8"]
    assert [float(row["Quality"]) for row in rows] == [0.04, 0.08]
    assert [float(row["MeanBytes"]) for row in rows] == [40, 80]
    assert all(row["Images"] == "2" and row["Model"] == "cloud" for row in rows)
    for target in (4, 8):
        records = json.loads((output / "results" / f"jpegai_bpp{target}.json").read_text())
        assert len(records) == 2
        assert set(records[0]) == {"image", "true_label", "prediction", "scores", "size_bytes"}
        assert all(record["prediction"] == exp3.BREEDS[target] for record in records)
        assert all(record["size_bytes"] == target * 10 for record in records)
    metadata = json.loads((output / "metadata.json").read_text())
    assert metadata["qualities"] == [0.04, 0.08]
    assert metadata["quality_units"] == "target bits per pixel"
    assert not list((output / "results").glob("cloud_q*.json"))

    old_keys = set(FakeCodec.sources)
    Image.fromarray(np.full((224, 224, 3), 200, dtype=np.uint8)).save(
        dataset / exp3.IMAGEWOOF_CLASSES[0][1] / "image0.png")
    with patch.object(run_comparison, "JpegAiCodec", FakeCodec), patch.object(exp3, "CloudModel", FakeCloud):
        run_comparison.main(args)
    assert len(old_keys - set(FakeCodec.sources)) == 1


def test_codec_reuses_completed_jobs(tmp_path):
    codec = jpeg_ai_codec.JpegAiCodec(tmp_path, tmp_path / "repo")
    image = np.zeros((224, 224, 3), dtype=np.uint8)
    job = jpeg_ai_codec.Job("bpp8/a", "a", 8)

    def run_container(jobs):
        out = tmp_path / "out" / "bpp8"
        out.mkdir(parents=True)
        (out / "a.bits").write_bytes(b"encoded")
        Image.fromarray(image).save(out / "a.rec.png")
        (out / "a.json").write_text(json.dumps({
            "encode_total": "0:00:02.5", "decode_total": "-1 day, 23:59:59.997648",
        }))

    with patch.object(codec, "prepare"), patch.object(codec, "_run_container", side_effect=run_container) as run:
        result = codec.run({"a": image}, [job])[job.name]
        assert result.bits_bytes == 7
        assert np.isnan(result.decode_s)
        codec.run({"a": image}, [job])
        assert run.call_count == 1


def test_codec_reports_container_errors(tmp_path):
    codec = jpeg_ai_codec.JpegAiCodec(tmp_path, tmp_path / "repo")
    failed = type("Completed", (), {"stdout": "FAILED encode bpp8/a\n", "returncode": 1})()
    with patch.object(codec, "prepare"), patch.object(jpeg_ai_codec.subprocess, "run", return_value=failed):
        with pytest.raises(jpeg_ai_codec.JpegAiError, match="FAILED encode"):
            codec.run({"a": np.zeros((224, 224, 3), dtype=np.uint8)}, [jpeg_ai_codec.Job("bpp8/a", "a", 8)])
