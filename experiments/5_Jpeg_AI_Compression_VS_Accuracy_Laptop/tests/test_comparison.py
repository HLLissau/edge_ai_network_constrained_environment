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
from image_metrics import psnr, ssim  # noqa: E402


@pytest.mark.parametrize("value", ["0", "-1", "0.001", "0.015", "nan", "inf", "bad"])
def test_invalid_bitrate(value):
    with pytest.raises(SystemExit):
        run_comparison.main(["--jpeg-ai-bpp", value])


class FakeCodec:
    jobs = []
    sources = {}
    work_dir = None

    def __init__(self, work_dir, repo, image, parallel):
        self.__class__.work_dir = work_dir

    def ensure(self, sources, jobs):
        self.__class__.jobs = jobs
        self.__class__.sources = sources

    def load(self, job):
        return jpeg_ai_codec.CodecResult(
            job.name, job.target_bpp_x100 * 10,
            np.full((224, 224, 3), job.target_bpp_x100, dtype=np.uint8), 1.0, 0.1,
        )


class FakeCloud:
    def __init__(self, batch_size, settings):
        self.batch_size = batch_size
        self.identity = {"model": "fake"}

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
    expected_fields["MeanBpp"] = 8 / (224 * 224)
    expected_fields.update(MeanPSNR=0.0, MeanSSIM=0.0)
    assert list(rows[0]) == list(expected_fields)
    assert [row["Variant"] for row in rows] == ["jpegai_bpp4", "jpegai_bpp8"]
    assert [float(row["Quality"]) for row in rows] == [0.04, 0.08]
    assert [float(row["MeanBytes"]) for row in rows] == [40, 80]
    assert [float(row["MeanBpp"]) for row in rows] == pytest.approx(
        [40 * 8 / (224 * 224), 80 * 8 / (224 * 224)]
    )
    assert all(row["Images"] == "2" and row["Model"] == "cloud" for row in rows)
    assert FakeCodec.work_dir == (output / "jpeg_ai").resolve()
    for row, target in zip(rows, (4, 8)):
        references = [FakeCodec.sources[job.source] for job in FakeCodec.jobs if job.target_bpp_x100 == target]
        decoded = np.full((224, 224, 3), target, dtype=np.uint8)
        assert float(row["MeanPSNR"]) == pytest.approx(np.mean([psnr(r, decoded) for r in references]))
        assert float(row["MeanSSIM"]) == pytest.approx(np.mean([ssim(r, decoded) for r in references]))
    for target in (4, 8):
        records = json.loads((output / "results" / f"jpegai_bpp{target}.json").read_text())
        assert len(records) == 2
        assert set(records[0]) == {"image", "true_label", "prediction", "scores", "size_bytes", "psnr", "ssim"}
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
    shared = tmp_path / "shared_cache"
    with patch.object(run_comparison, "JpegAiCodec", FakeCodec), patch.object(exp3, "CloudModel", FakeCloud):
        run_comparison.main([*args[:3], str(tmp_path / "second"), *args[4:], "--jpeg-ai-cache", str(shared)])
    assert FakeCodec.work_dir == shared.resolve()
    metadata = json.loads((tmp_path / "second" / "metadata.json").read_text())
    assert metadata["jpeg_ai"]["work_dir"] == str(shared.resolve())

def test_settings_profile_controls_run_directory(tmp_path):
    dataset = tmp_path / "input"
    folder = dataset / exp3.IMAGEWOOF_CLASSES[0][1]
    folder.mkdir(parents=True)
    Image.new("RGB", (4, 4)).save(folder / "image.png")
    settings = tmp_path / "profile.json"
    profile = json.loads(exp3.DEFAULT_SETTINGS.read_text(encoding="utf-8"))
    profile["profile"] = "example"
    settings.write_text(json.dumps(profile), encoding="utf-8")
    base = tmp_path / "runs"
    args = ["--input", str(dataset), "--settings", str(settings), "--run", "first",
            "--jpeg-ai-bpp", "0.04"]
    with patch.object(run_comparison, "OUTPUT_BASE", base), \
         patch.object(run_comparison, "JpegAiCodec", FakeCodec), \
         patch.object(exp3, "CloudModel", FakeCloud):
        run_comparison.main(args)
    output = base / "example" / "first"
    assert (output / "metrics.csv").is_file()
    assert json.loads((output / "settings.json").read_text())["profile"] == "example"


def test_custom_two_class_cloud_model(tmp_path):
    import tensorflow as tf

    dataset = tmp_path / "input"
    for folder in ("cats", "dogs"):
        (dataset / folder).mkdir(parents=True)
        Image.new("RGB", (4, 4), (255, 0, 0)).save(dataset / folder / "image.png")
    cloud_path = tmp_path / "cloud.keras"
    model = tf.keras.Sequential([
        tf.keras.layers.Input(shape=(224, 224, 3)),
        tf.keras.layers.GlobalAveragePooling2D(),
        tf.keras.layers.Dense(2),
    ])
    model.save(cloud_path)
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps({
        "schema_version": 3, "profile": "two_classes", "dataset": str(dataset),
        "classes": [{"folder": "cats", "name": "cat"}, {"folder": "dogs", "name": "dog"}],
        "edge": {"model": "unused.tflite", "config": "unused.json"},
        "cloud": {"type": "keras", "model": str(cloud_path), "preprocessing": "unit_range", "output": "logits"},
        "experiments": {"jpeg_accuracy": {"qualities": [10]}},
    }), encoding="utf-8")
    output = tmp_path / "output"
    with patch.object(run_comparison, "JpegAiCodec", FakeCodec):
        run_comparison.main(["--settings", str(settings_path), "--output", str(output), "--jpeg-ai-bpp", "0.04"])
    metadata = json.loads((output / "metadata.json").read_text())
    assert metadata["cloud"]["class_names"] == ["cat", "dog"]
    records = json.loads((output / "results" / "jpegai_bpp4.json").read_text())
    assert {record["true_label"] for record in records} == {"cat", "dog"}
    assert all(set(record["scores"]) == {"cat", "dog"} for record in records)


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


def test_experiment3_csv_targets_and_collisions(tmp_path):
    path = tmp_path / "metrics.csv"
    path.write_text(
        "Variant,MeanBytes,MeanBpp\n"
        "edge_raw,100352,\n"
        "cloud_raw,100352,\n"
        "cloud_q10,784,0.1249\n"
        "cloud_q20,815,0.1299\n"
        "cloud_q30,825,0.131\n", encoding="utf-8",
    )
    mappings = run_comparison.load_experiment3_targets(path)
    assert [(item["quality"], item["target_bpp"]) for item in mappings] == [(10, 0.12), (20, 0.13), (30, 0.13)]
    assert mappings[0]["mean_bpp"] == pytest.approx(0.1249)
    assert len({item["target_bpp"] for item in mappings}) == 2


def test_old_experiment3_csv_uses_mean_bytes(tmp_path):
    path = tmp_path / "metrics.csv"
    path.write_text("Variant,MeanBytes\ncloud_q10,6272\ncloud_raw,100352\n", encoding="utf-8")
    mappings = run_comparison.load_experiment3_targets(path)
    assert mappings == [{"quality": 10, "mean_bpp": 1.0, "target_bpp": 1.0}]


def test_experiment3_targets_round_half_to_even(tmp_path):
    path = tmp_path / "metrics.csv"
    path.write_text("Variant,MeanBpp\ncloud_q10,0.125\ncloud_q20,0.135\n", encoding="utf-8")
    assert [item["target_bpp"] for item in run_comparison.load_experiment3_targets(path)] == [0.12, 0.14]


@pytest.mark.parametrize("contents", [
    "Variant,MeanBpp\ncloud_q10,nan\n",
    "Variant,MeanBpp\ncloud_q10,-1\n",
    "Variant,MeanBpp\ncloud_q10,0.001\n",
    "Variant,MeanBpp\ncloud_raw,16\n",
    "Variant,MeanBpp\ncloud_q10,0.5\ncloud_q10,0.6\n",
    "Variant\ncloud_q10\n",
])
def test_rejects_bad_experiment3_csv(tmp_path, contents):
    path = tmp_path / "metrics.csv"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError):
        run_comparison.load_experiment3_targets(path)


def test_experiment3_csv_runs_unique_targets_and_records_mapping(tmp_path):
    dataset = tmp_path / "input"
    folder = dataset / exp3.IMAGEWOOF_CLASSES[0][1]
    folder.mkdir(parents=True)
    Image.fromarray(np.full((224, 224, 3), 30, dtype=np.uint8)).save(folder / "image.png")
    metrics = tmp_path / "metrics.csv"
    metrics.write_text("Variant,MeanBpp\ncloud_q10,0.124\ncloud_q20,0.126\ncloud_q30,0.131\n", encoding="utf-8")
    output = tmp_path / "output"
    with patch.object(run_comparison, "JpegAiCodec", FakeCodec), patch.object(exp3, "CloudModel", FakeCloud):
        run_comparison.main(["--input", str(dataset), "--output", str(output), "--experiment3-metrics", str(metrics)])
    assert [job.target_bpp_x100 for job in FakeCodec.jobs] == [12, 13]
    metadata = json.loads((output / "metadata.json").read_text())
    assert metadata["qualities"] == [0.12, 0.13]
    assert metadata["jpeg_ai"]["experiment3_metrics"] == str(metrics.resolve())
    assert [m["quality"] for m in metadata["jpeg_ai"]["experiment3_targets"]] == [10, 20, 30]
    assert [m["target_bpp"] for m in metadata["jpeg_ai"]["experiment3_targets"]] == [0.12, 0.13, 0.13]


def test_explicit_and_experiment3_targets_are_mutually_exclusive():
    with pytest.raises(SystemExit):
        run_comparison.main(["--jpeg-ai-bpp", "0.1", "--experiment3-metrics", "metrics.csv"])
