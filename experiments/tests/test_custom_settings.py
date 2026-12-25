import json
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.cloud_classifier import CloudClassifier
from common.experiment_settings import discover_samples, effective_settings


def custom_settings(tmp_path):
    return {
        "schema_version": 3,
        "profile": "two_classes",
        "dataset": str(tmp_path / "dataset"),
        "classes": [{"folder": "cats", "name": "cat"}, {"folder": "dogs", "name": "dog"}],
        "edge": {"model": "edge.tflite", "config": "export_config.json"},
        "cloud": {
            "type": "keras", "model": str(tmp_path / "cloud.keras"),
            "preprocessing": "unit_range", "output": "logits",
        },
        "experiments": {"jpeg_accuracy": {"qualities": [10]}},
    }


def test_custom_keras_model_and_two_class_dataset(tmp_path):
    import tensorflow as tf

    settings = custom_settings(tmp_path)
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(settings), encoding="utf-8")
    for folder in ("cats", "dogs"):
        directory = Path(settings["dataset"]) / folder
        directory.mkdir(parents=True)
        Image.new("RGB", (4, 4), (255, 0, 0)).save(directory / "sample.png")
    model = tf.keras.Sequential([
        tf.keras.layers.Input(shape=(224, 224, 3)),
        tf.keras.layers.GlobalAveragePooling2D(),
        tf.keras.layers.Dense(2, use_bias=False),
    ])
    model.layers[-1].set_weights([np.array([[1, -1], [0, 0], [0, 0]], dtype=np.float32)])
    model.save(settings["cloud"]["model"])
    settings = effective_settings(path)
    assert [label for _, label in discover_samples(Path(settings["dataset"]), settings)] == ["cat", "dog"]
    cloud = CloudClassifier(1, settings)
    prediction = cloud.predict([np.full((224, 224, 3), [255, 0, 0], dtype=np.uint8)])
    assert prediction[0][0] == "cat"
    assert prediction[0][1] == pytest.approx([0.880797, 0.119203], abs=1e-5)
    assert len(cloud.identity["model_sha256"]) == 64

    settings["cloud"]["output"] = "probabilities"
    cloud = CloudClassifier(1, settings)
    with pytest.raises(ValueError, match="between zero and one"):
        cloud.predict([np.full((224, 224, 3), [255, 0, 0], dtype=np.uint8)])


def test_imagenet_subset_uses_configured_indices(tmp_path):
    import tensorflow as tf

    settings = custom_settings(tmp_path)
    settings["cloud"] = {"type": "imagenet_resnet50"}
    settings["classes"][0]["imagenet_index"] = 20
    settings["classes"][1]["imagenet_index"] = 30
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(settings), encoding="utf-8")

    class FakeResNet:
        input_shape = (None, 224, 224, 3)
        output_shape = (None, 1000)
        inputs = [type("Input", (), {"dtype": "float32"})()]

        def predict(self, batch, verbose=0):
            output = np.zeros((len(batch), 1000), dtype=np.float32)
            output[:, 20], output[:, 30] = 0.1, 0.4
            return output

    with patch.object(tf.keras.applications, "ResNet50", return_value=FakeResNet()):
        cloud = CloudClassifier(1, effective_settings(path))
    result = cloud.predict([np.zeros((224, 224, 3), dtype=np.uint8)])
    assert result[0][0] == "dog"
    assert result[0][1] == pytest.approx([0.2, 0.8])
    assert cloud.identity["imagenet_indices"] == [20, 30]


def test_imagenet_keras_architecture_and_configured_indices(tmp_path):
    import tensorflow as tf

    settings = custom_settings(tmp_path)
    settings["cloud"] = {"type": "imagenet_keras", "architecture": "ConvNeXtTiny"}
    settings["classes"][0]["imagenet_index"] = 20
    settings["classes"][1]["imagenet_index"] = 30
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(settings), encoding="utf-8")

    class FakeConvNeXt:
        input_shape = (None, 224, 224, 3)
        output_shape = (None, 1000)
        inputs = [type("Input", (), {"dtype": "float32"})()]

        def predict(self, batch, verbose=0):
            output = np.zeros((len(batch), 1000), dtype=np.float32)
            output[:, 20], output[:, 30] = 0.1, 0.4
            return output

    with patch.object(tf.keras.applications, "ConvNeXtTiny", return_value=FakeConvNeXt()):
        cloud = CloudClassifier(1, effective_settings(path))
    result = cloud.predict([np.zeros((224, 224, 3), dtype=np.uint8)])
    assert result[0][0] == "dog"
    assert result[0][1] == pytest.approx([0.2, 0.8])
    assert cloud.identity["model"].startswith("Keras ConvNeXtTiny")


@pytest.mark.parametrize("change", ["duplicate_label", "duplicate_folder", "invalid_preprocess", "missing_model"])
def test_invalid_custom_settings_are_rejected(tmp_path, change):
    settings = custom_settings(tmp_path)
    if change == "duplicate_label":
        settings["classes"][1]["name"] = "cat"
    elif change == "duplicate_folder":
        settings["classes"][1]["folder"] = "cats"
    elif change == "invalid_preprocess":
        settings["cloud"]["preprocessing"] = "unknown"
    else:
        settings["cloud"]["model"] = "cloud.onnx"
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(settings), encoding="utf-8")
    with pytest.raises(ValueError):
        effective_settings(path)


def test_unknown_imagenet_keras_architecture_is_rejected(tmp_path):
    settings = custom_settings(tmp_path)
    settings["cloud"] = {"type": "imagenet_keras", "architecture": ["ConvNeXtTiny"]}
    for item, imagenet_index in zip(settings["classes"], (20, 30)):
        item["imagenet_index"] = imagenet_index
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(settings), encoding="utf-8")
    with pytest.raises(ValueError, match="ImageNet Keras architecture"):
        effective_settings(path)
