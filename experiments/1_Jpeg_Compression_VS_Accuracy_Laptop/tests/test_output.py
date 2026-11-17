import csv
import json
import sys
from pathlib import Path
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import batch_classify
import plot_comparison
import run_experiment


def test_runner_uses_named_profile_output(tmp_path):
    dataset = tmp_path / "input"
    dataset.mkdir()
    (dataset / "image.jpg").touch()
    base = tmp_path / "runs"
    settings = tmp_path / "profile.json"
    settings.write_text('{"schema_version": 1, "profile": "example"}', encoding="utf-8")
    args = ["run_experiment", "--settings", str(settings), "--run", "first", "--input", str(dataset)]
    with patch.object(sys, "argv", args), \
         patch.object(run_experiment, "OUTPUT_BASE", base), \
         patch.object(run_experiment, "QUALITIES", [10]), \
         patch.object(run_experiment.subprocess, "run") as run, \
         patch.object(run_experiment.subprocess, "check_output", return_value="0.5"):
        run_experiment.main()
    output = base / "example" / "first"
    assert json.loads((output / "settings.json").read_text())["profile"] == "example"
    with (output / "metrics.csv").open(newline="") as handle:
        assert [row["Quality"] for row in csv.DictReader(handle)] == ["original", "quality_10"]
    assert all(str(output) in " ".join(call.args[0]) for call in run.call_args_list)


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
    cloud_path = tmp_path / "cloud.keras"
    model = tf.keras.Sequential([
        tf.keras.layers.Input(shape=(224, 224, 3)),
        tf.keras.layers.GlobalAveragePooling2D(),
        tf.keras.layers.Dense(2, use_bias=False),
    ])
    model.layers[-1].set_weights([np.array([[1, -1], [0, 0], [0, 0]], dtype=np.float32)])
    model.save(cloud_path)
    settings = {
        "schema_version": 2, "profile": "two_classes", "dataset": str(dataset),
        "classes": [{"folder": "cats", "name": "cat"}, {"folder": "dogs", "name": "dog"}],
        "edge": {"model": "unused.tflite", "config": "unused.json"},
        "cloud": {"type": "keras", "model": str(cloud_path), "preprocessing": "unit_range", "output": "logits"},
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
                                   "--output", str(experiment_output)]), \
         patch.object(run_experiment, "QUALITIES", [10]):
        run_experiment.main()
    compressed = json.loads((experiment_output / "results" / "quality_10.json").read_text())
    assert {record["true_label"] for record in compressed} == {"cat", "dog"}
