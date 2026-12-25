import json
import sys
from pathlib import Path
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import numpy as np
import pandas as pd
import pytest
from PIL import Image

EXPERIMENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXPERIMENT))
import batch_classify
import plot_comparison
import run_experiment


def test_prepare_image_and_quantization():
    image = Image.new("RGB", (7, 5), (255, 128, 0))
    array = batch_classify.prepare_image(image, 4, 2)
    assert array.shape == (2, 4, 3)
    np.testing.assert_allclose(array[0, 0], [1, 128 / 255, 0])
    rgb565 = batch_classify.prepare_image(image, 4, 2, True)
    np.testing.assert_allclose(rgb565[0, 0], [1, 130 / 255, 0])
    values = np.array([-500, -0.5, 0.5, 500])
    detail = {"dtype": np.int8, "quantization": (1, 0)}
    np.testing.assert_array_equal(batch_classify.quantize(values, detail), [-128, -1, 1, 127])
    np.testing.assert_array_equal(batch_classify.quantize(values, {"dtype": np.float32}), values)
    with pytest.raises(ValueError, match="quantization"):
        batch_classify.quantize(values, {"dtype": np.int8, "quantization": (0, 0)})


def test_discovery_and_standalone(tmp_path):
    names = json.loads(batch_classify.DEFAULT_CONFIG.read_text())["class_names"]
    folder = tmp_path / batch_classify.SYNSETS[0]
    folder.mkdir()
    Image.new("RGB", (5, 7)).save(folder / "sample.PNG")
    samples = batch_classify.discover_images(tmp_path, names)
    assert samples[0][1] == names[0]
    model = batch_classify.ImageWoofInterpreter()
    results = batch_classify.classify_samples(samples, model, True)
    assert len(results[0]["top_predictions"]) == 10
    output = tmp_path / "output.json"
    with patch.object(sys, "argv", ["batch_classify", "--input", str(tmp_path), "--output", str(output)]):
        batch_classify.main()
    assert len(json.loads(output.read_text())) == 1
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError, match="No labelled"):
        batch_classify.discover_images(empty, names)
    unknown = tmp_path / "unknown"
    unknown.mkdir()
    Image.new("RGB", (5, 7)).save(unknown / "sample.jpg")
    with pytest.raises(ValueError, match="Unknown class"):
        batch_classify.discover_images(tmp_path, names)


def test_real_pipeline(tmp_path):
    dataset = tmp_path / "input"
    for synset in batch_classify.SYNSETS:
        folder = dataset / synset
        folder.mkdir(parents=True)
        for number in range(2):
            Image.new("RGB", (40, 30), (40, 100, 180)).save(folder / f"sample_{number}.jpg")
    output = tmp_path / "output"
    arguments = ["run_experiment", "--input", str(dataset), "--output", str(output),
                 "--limit-per-class", "1", "--qualities", "95", "10", "--rgb565", "--keep-compressed"]
    with patch.object(sys, "argv", arguments):
        run_experiment.main()
    metrics = pd.read_csv(output / "metrics.csv")
    assert metrics["Quality"].tolist() == ["original", "quality_95", "quality_10"]
    assert metrics["Images"].tolist() == [10, 10, 10]
    for name in metrics["Quality"]:
        records = json.loads((output / "results" / f"{name}.json").read_text())
        assert len(records) == 10
        assert len({record["true_label"] for record in records}) == 10
    assert len(list((output / "compressed").rglob("*.jpg"))) == 20
    metadata = json.loads((output / "metadata.json").read_text())
    assert metadata["input_shape"] == [1, 3, 240, 320]
    assert metadata["rgb565"] is True
    for filename in ["accuracy_line.png", "accuracy_with_spread.png"]:
        with Image.open(output / filename) as image:
            assert image.width > 100
    with patch.object(plot_comparison.plt, "show") as show:
        plot_comparison.plot_results(output, True)
        show.assert_called_once()
    axes = plot_comparison.plt.gcf().axes[0]
    assert axes.xaxis_inverted()
    np.testing.assert_array_equal(axes.get_xticks(), [95, 10])
    plot_comparison.plt.close("all")


def test_custom_two_class_model_and_dataset(tmp_path):
    import tensorflow as tf

    class EdgeModule(tf.Module):
        @tf.function(input_signature=[tf.TensorSpec((1, 3, 224, 224), tf.float32)])
        def infer(self, frame):
            return tf.reduce_mean(frame, axis=(2, 3))[:, :2]

    module = EdgeModule()
    converter = tf.lite.TFLiteConverter.from_concrete_functions(
        [module.infer.get_concrete_function()], module
    )
    model = tmp_path / "edge.tflite"
    model.write_bytes(converter.convert())
    config = tmp_path / "edge.json"
    config.write_text(json.dumps({
        "class_names": ["cat", "dog"], "input_width": 224, "input_height": 224,
    }))
    dataset = tmp_path / "dataset"
    for folder in ("cats", "dogs"):
        (dataset / folder).mkdir(parents=True)
        Image.new("RGB", (5, 5), (255, 0, 0)).save(dataset / folder / "sample.png")
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({
        "schema_version": 3, "profile": "two_classes", "dataset": str(dataset),
        "classes": [{"folder": "cats", "name": "cat"}, {"folder": "dogs", "name": "dog"}],
        "edge": {"model": str(model), "config": str(config)},
        "cloud": {"type": "keras", "model": "unused.keras", "preprocessing": "none", "output": "logits"},
        "experiments": {"jpeg_accuracy": {"qualities": [10]}},
    }))
    output = tmp_path / "output"
    with patch.object(sys, "argv", ["run_experiment", "--settings", str(settings), "--output", str(output),
                                   "--qualities", "10", "--threads", "1"]):
        run_experiment.main()
    metadata = json.loads((output / "metadata.json").read_text())
    assert metadata["class_names"] == ["cat", "dog"]
    records = json.loads((output / "results" / "quality_10.json").read_text())
    assert {record["true_label"] for record in records} == {"cat", "dog"}


@pytest.mark.parametrize("arguments", [["--qualities", "0"], ["--threads", "0"]])
def test_invalid_arguments(arguments):
    with patch.object(sys, "argv", ["run_experiment", *arguments]), pytest.raises(SystemExit):
        run_experiment.main()


def test_metrics():
    records = [
        {"true_label": "A", "prediction": "A", "size_bytes": 10},
        {"true_label": "A", "prediction": "B", "size_bytes": 20},
        {"true_label": "B", "prediction": "B", "size_bytes": 30},
    ]
    metrics = run_experiment.summarize("original", records)
    assert metrics["Accuracy"] == 2 / 3
    assert metrics["MeanClassAccuracy"] == 0.75
    assert metrics["WorstClassAccuracy"] == 0.5
    assert metrics["BestClassAccuracy"] == 1
    assert metrics["MeanBytes"] == 20