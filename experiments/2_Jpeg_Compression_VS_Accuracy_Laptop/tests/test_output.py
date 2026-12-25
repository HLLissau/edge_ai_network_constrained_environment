import csv
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import batch_classify
import compress
import plot_comparison
import run_experiment
from common.edge_frames import FRAME_SIZE, make_frame, receiver_rgb


def test_encoder_import_is_local_without_experiment_3(tmp_path):
    experiment = Path(__file__).resolve().parents[1]
    script = (
        "import json, sys; "
        "sys.path.insert(0, sys.argv[1]); "
        "import compress, run_experiment; "
        "print(json.dumps([compress.jpge_codec.__file__, "
        "run_experiment.jpge_codec.__file__, sys.path]))"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", script, str(experiment)],
        cwd=tmp_path, check=True, capture_output=True, text=True,
    )
    compress_codec, runner_codec, paths = json.loads(result.stdout)
    assert Path(compress_codec).resolve() == experiment / "jpge_codec.py"
    assert Path(runner_codec).resolve() == experiment / "jpge_codec.py"
    assert str(experiment.parent / "3_Jpge_Edge_VS_Cloud_Accuracy") not in paths


def test_jpge_encoder_matches_device_settings(tmp_path):
    image_path = tmp_path / "image.png"
    Image.fromarray(np.random.default_rng(0).integers(0, 256, (240, 320, 3), dtype=np.uint8)).save(image_path)
    frame = make_frame(image_path)
    high = compress.jpge_codec.encode_rgb565_be(frame, 224, 224, 90)
    low = compress.jpge_codec.encode_rgb565_be(frame, 224, 224, 10)
    assert high == compress.jpge_codec.encode_rgb565_be(frame, 224, 224, 90)
    assert len(low) < len(high)
    with Image.open(io.BytesIO(high)) as image:
        assert image.size == (224, 224) and image.mode == "RGB"
        from PIL import JpegImagePlugin

        assert JpegImagePlugin.get_sampling(image) == 2  # 4:2:0, jpge H2V2
    with pytest.raises(ValueError, match="RGB565 bytes"):
        compress.jpge_codec.encode_rgb565_be(frame[:-2], 224, 224, 90)
    with pytest.raises(ValueError, match="2-100"):
        compress.jpge_codec.encode_rgb565_be(frame, 224, 224, 1)


@pytest.mark.parametrize(("override", "quality"), [([], 10), (["--qualities", "20"], 20)])
def test_runner_uses_named_profile_output(tmp_path, override, quality):
    dataset = tmp_path / "input"
    folder = dataset / "n02086240"
    folder.mkdir(parents=True)
    Image.new("RGB", (20, 10), (200, 30, 0)).save(folder / "image.png")
    base = tmp_path / "runs"
    settings = tmp_path / "profile.json"
    profile = json.loads(
        (Path(__file__).resolve().parents[2] / "settings" / "imagewoof.json").read_text(encoding="utf-8")
    )
    profile["profile"] = "example"
    profile["experiments"]["jpeg_accuracy"]["qualities"] = [10]
    settings.write_text(json.dumps(profile), encoding="utf-8")
    args = ["run_experiment", "--settings", str(settings), "--run", "first", "--input", str(dataset), *override]
    output = base / "example" / "first"

    def fake_run(command, check):
        if command[1].endswith("batch_classify.py"):
            if f"quality_{quality}.json" in command[-1]:
                (output / "results" / f"quality_{quality}.json").write_text(json.dumps([{
                    "image": str(output / "compressed" / f"quality_{quality}" / "n02086240" / "image.jpg"),
                    "true_label": "Shih-Tzu",
                }]))
            else:
                (output / "results" / "original.json").write_text("[]")

    with patch.object(sys, "argv", args), \
         patch.object(run_experiment, "OUTPUT_BASE", base), \
         patch.object(run_experiment.subprocess, "run", side_effect=fake_run) as run, \
         patch.object(run_experiment.subprocess, "check_output", return_value="0.5"):
        run_experiment.main()
    assert json.loads((output / "settings.json").read_text())["profile"] == "example"
    with (output / "metrics.csv").open(newline="") as handle:
        assert [row["Quality"] for row in csv.DictReader(handle)] == ["original", f"quality_{quality}"]
    assert all(str(output) in " ".join(call.args[0]) for call in run.call_args_list)
    metadata = json.loads((output / "metadata.json").read_text())
    assert metadata["complete"] is True
    assert metadata["qualities"] == [quality]


def test_plot_reads_and_writes_selected_run(tmp_path):
    results = tmp_path / "results"
    results.mkdir()
    (tmp_path / "metrics.csv").write_text("Quality,Accuracy\noriginal,1\nquality_10,0.5\n")
    for name in ("original", "quality_10"):
        (results / f"{name}.json").write_text(
            '[{"true_label": "dog", "prediction": "dog"}]', encoding="utf-8"
        )
    plot_comparison.main(tmp_path)
    assert (tmp_path / "accuracy_line.png").is_file()
    assert (tmp_path / "accuracy_with_spread.png").is_file()


def test_batch_classifier_accepts_custom_classes_and_model(tmp_path):
    import tensorflow as tf

    dataset = tmp_path / "dataset"
    for folder in ("cats", "dogs"):
        (dataset / folder).mkdir(parents=True)
        Image.new("RGB", (4, 4), (255, 0, 0)).save(dataset / folder / "image.png")
        Image.new("RGB", (4, 4), (255, 0, 0)).save(dataset / folder / "second.png")
    cloud_path = tmp_path / "cloud.keras"
    model = tf.keras.Sequential([
        tf.keras.layers.Input(shape=(224, 224, 3)),
        tf.keras.layers.GlobalAveragePooling2D(),
        tf.keras.layers.Dense(2, use_bias=False),
    ])
    model.layers[-1].set_weights([np.array([[1, -1], [0, 0], [0, 0]], dtype=np.float32)])
    model.save(cloud_path)
    settings = {
        "schema_version": 3, "profile": "two_classes", "dataset": str(dataset),
        "classes": [{"folder": "cats", "name": "cat"}, {"folder": "dogs", "name": "dog"}],
        "edge": {"model": "unused.tflite", "config": "unused.json"},
        "cloud": {"type": "keras", "model": str(cloud_path), "preprocessing": "unit_range", "output": "logits"},
        "experiments": {"jpeg_accuracy": {"qualities": [10]}},
    }
    output = tmp_path / "results.json"
    batch_classify.batch_classify(dataset, output, settings, batch_size=1)
    results = json.loads(output.read_text())
    assert {record["true_label"] for record in results} == {"cat", "dog"}
    assert all(record["prediction"] == "cat" for record in results)
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps(settings), encoding="utf-8")
    experiment_output = tmp_path / "experiment"
    with patch.object(sys, "argv", ["run_experiment", "--settings", str(settings_path),
                                   "--output", str(experiment_output), "--limit-per-class", "1"]):
        run_experiment.main()
    assert json.loads((experiment_output / "metadata.json").read_text())["qualities"] == [10]
    compressed = json.loads((experiment_output / "results" / "quality_10.json").read_text())
    assert len(compressed) == 2
    assert {record["true_label"] for record in compressed} == {"cat", "dog"}
    image_path = dataset / "cats" / "image.png"
    jpeg_path = experiment_output / "compressed" / "quality_10" / "cats" / "image.jpg"
    assert jpeg_path.read_bytes() == compress.jpge_codec.encode_rgb565_be(
        make_frame(image_path), FRAME_SIZE, FRAME_SIZE, 10
    )
    with Image.open(jpeg_path) as image:
        assert image.size == (224, 224)
    record = next(item for item in compressed if item["true_label"] == "cat")
    assert record["image_sha256"] == hashlib.sha256(jpeg_path.read_bytes()).hexdigest()
    manifest = json.loads((experiment_output / "frames.json").read_text())
    assert manifest[0]["frame_sha256"] == hashlib.sha256(make_frame(image_path)).hexdigest()


def test_raw_classification_uses_receiver_frame(tmp_path):
    dataset = tmp_path / "dataset"
    folder = dataset / "cats"
    folder.mkdir(parents=True)
    image_path = folder / "image.png"
    Image.fromarray(np.random.default_rng(42).integers(0, 256, (40, 80, 3), dtype=np.uint8)).save(image_path)
    frame = make_frame(image_path)
    manifest = tmp_path / "frames.json"
    manifest.write_text(json.dumps([{"image": str(image_path), "frame_sha256": hashlib.sha256(frame).hexdigest()}]))
    settings = {"classes": [{"folder": "cats", "name": "cat"}], "cloud": {"type": "keras"}}
    seen = []

    class Model:
        def __init__(self, batch_size, settings):
            pass

        def predict_details(self, images):
            seen.extend(images)
            return [("cat", [1.0], [1.0])]

    with patch.object(batch_classify, "CloudClassifier", Model):
        batch_classify.batch_classify(dataset, tmp_path / "results.json", settings, frame_manifest=manifest)
    np.testing.assert_array_equal(seen[0], receiver_rgb(frame))
