"""Laptop cloud classifiers for configured ordered classes."""

from __future__ import annotations

import hashlib

import numpy as np

from experiment_settings import class_names, setting_path
from imagewoof_resnet50.imagewoof_classes import IMAGEWOOF_CLASSES


def cloud_identity(settings: dict) -> dict:
    names = class_names(settings)
    cloud = settings["cloud"]
    if cloud["type"] != "keras":
        architecture = (
            "ResNet50" if cloud["type"] == "imagenet_resnet50" else cloud["architecture"]
        )
        default_classes = [
            {"imagenet_index": index, "folder": folder, "name": name}
            for index, folder, name in IMAGEWOOF_CLASSES
        ]
        class_scope = (
            "the 10 ImageWoof classes"
            if settings["classes"] == default_classes else "configured classes"
        )
        description = f"Keras {architecture} ImageNet weights, output restricted to {class_scope}"
        return {
            "model": description, "class_names": names,
            "imagenet_indices": [item["imagenet_index"] for item in settings["classes"]],
        }
    path = setting_path(cloud["model"])
    if not path.is_file():
        raise FileNotFoundError(f"Cloud model not found: {path}")
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return {
        "model": "Keras classifier", "model_sha256": hasher.hexdigest(), "class_names": names,
        "preprocessing": cloud["preprocessing"], "output": cloud["output"],
    }


class CloudClassifier:
    def __init__(self, batch_size: int, settings: dict):
        import tensorflow as tf

        self.tf = tf
        self.batch_size = batch_size
        self.names = class_names(settings)
        self.cloud = settings["cloud"]
        self.identity = cloud_identity(settings)
        self.indices = None
        self.architecture = None
        if self.cloud["type"] != "keras":
            architecture = (
                "ResNet50" if self.cloud["type"] == "imagenet_resnet50"
                else self.cloud["architecture"]
            )
            self.architecture = architecture
            self.model = getattr(tf.keras.applications, architecture)(weights="imagenet")
            self.indices = [item["imagenet_index"] for item in settings["classes"]]
        else:
            path = setting_path(self.cloud["model"])
            self.model = tf.keras.models.load_model(path, compile=False)
        shape = self.model.input_shape
        if not isinstance(shape, tuple) or len(shape) != 4 or tuple(shape[1:]) != (224, 224, 3):
            raise ValueError(f"Cloud model must have one NHWC 224x224 RGB input, got {shape!r}")
        if str(self.model.inputs[0].dtype) != "float32":
            raise ValueError("Cloud model input must be float32")
        shape = self.model.output_shape
        expected = 1000 if self.indices is not None else len(self.names)
        if not isinstance(shape, tuple) or len(shape) != 2 or shape[1] != expected:
            raise ValueError(f"Cloud model must output {expected} scores, got {shape!r}")

    def predict(self, images) -> list[tuple[str, list[float]]]:
        return [(name, scores) for name, scores, _ in self.predict_details(images)]

    def predict_details(self, images) -> list[tuple[str, list[float], list[float]]]:
        results, batch = [], []
        for image in images:
            batch.append(image)
            if len(batch) == self.batch_size:
                results.extend(self._predict_batch(batch))
                batch = []
        if batch:
            results.extend(self._predict_batch(batch))
        return results

    def _predict_batch(self, images: list[np.ndarray]) -> list[tuple[str, list[float], list[float]]]:
        batch = np.stack(images).astype(np.float32)
        if batch.shape[1:] != (224, 224, 3):
            raise ValueError(f"Unexpected cloud input shape: {batch.shape}")
        preprocessing = (
            "resnet50" if self.indices is not None and self.architecture == "ResNet50"
            else "convnext" if self.indices is not None
            else self.cloud["preprocessing"]
        )
        if preprocessing == "resnet50":
            batch = self.tf.keras.applications.resnet50.preprocess_input(batch)
        elif preprocessing == "convnext":
            batch = self.tf.keras.applications.convnext.preprocess_input(batch)
        elif preprocessing == "unit_range":
            batch /= 255.0
        prediction = self.model.predict(batch, verbose=0)
        if not isinstance(prediction, np.ndarray) or prediction.ndim != 2 or prediction.shape[0] != len(images):
            raise ValueError("Cloud model must return one two-dimensional prediction tensor")
        if self.indices is not None and prediction.shape[1] <= max(self.indices):
            raise ValueError("Cloud output does not contain the configured ImageNet indices")
        selected = prediction[:, self.indices] if self.indices is not None else prediction
        if selected.shape[1] != len(self.names) or not np.isfinite(selected).all():
            raise ValueError("Cloud output must contain one finite score per configured class")
        original = selected.copy()
        if self.indices is None and self.cloud["output"] == "logits":
            selected = np.exp(selected - selected.max(axis=1, keepdims=True))
        elif np.any(selected < 0) or np.any(selected > 1):
            raise ValueError("Cloud probabilities must be between zero and one")
        totals = selected.sum(axis=1, keepdims=True)
        if np.any(totals <= 0):
            raise ValueError("Cloud model returned zero total probability")
        if self.indices is None and self.cloud["output"] == "probabilities" and not np.allclose(totals, 1, atol=1e-4):
            raise ValueError("Custom cloud probabilities must sum to one")
        normalized = selected / totals
        return [
            (self.names[int(np.argmax(row))], [float(value) for value in row],
             [float(value) for value in raw])
            for row, raw in zip(normalized, original)
        ]
