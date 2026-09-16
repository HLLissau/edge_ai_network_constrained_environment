#!/usr/bin/env python3
"""Classify an image with ImageNet-pretrained ResNet-50 for ImageWoof breeds."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import tensorflow as tf
from PIL import Image


IMAGE_SIZE = (224, 224)
IMAGEWOOF_CLASSES = (
    (155, "n02086240", "Shih-Tzu"),
    (159, "n02087394", "Rhodesian Ridgeback"),
    (162, "n02088364", "Beagle"),
    (167, "n02089973", "English Foxhound"),
    (182, "n02093754", "Border Terrier"),
    (193, "n02096294", "Australian Terrier"),
    (207, "n02099601", "Golden Retriever"),
    (229, "n02105641", "Old English Sheepdog"),
    (258, "n02111889", "Samoyed"),
    (273, "n02115641", "Dingo"),
)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Classify an image among the ten ImageWoof dog breeds with ImageNet-pretrained ResNet-50."
    )
    parser.add_argument("image", type=Path, help="Path to a JPEG, PNG, or other Pillow-supported image.")
    parser.add_argument("--top", type=int, default=3, help="Number of ImageWoof predictions to show (default: 3).")
    return parser.parse_args()


def load_image(image_path: Path) -> np.ndarray:
    if not image_path.is_file():
        raise FileNotFoundError(f"Image not found: {image_path}")

    with Image.open(image_path) as image:
        image = image.convert("RGB")
        image = image.resize(IMAGE_SIZE)
        return np.asarray(image, dtype=np.float32)


def classify(image: np.ndarray) -> list[dict[str, float | str]]:
    model = tf.keras.applications.ResNet50(weights="imagenet")
    batch = tf.keras.applications.resnet50.preprocess_input(np.expand_dims(image, axis=0))
    probabilities = model.predict(batch, verbose=0)[0]

    selected = [
        (synset, breed, float(probabilities[imagenet_index]))
        for imagenet_index, synset, breed in IMAGEWOOF_CLASSES
    ]

    selected_probability = sum(probability for _, _, probability in selected)
    if selected_probability == 0.0:
        raise RuntimeError("ResNet-50 returned zero probability for all ImageWoof classes.")

    return [
        {
            "synset": synset,
            "breed": breed,
            "imagewoof_probability": probability / selected_probability,
            "imagenet_probability": probability,
        }
        for synset, breed, probability in sorted(selected, key=lambda result: result[2], reverse=True)
    ]


def main() -> int:
    arguments = parse_arguments()
    if arguments.top < 1:
        raise ValueError("--top must be at least 1.")

    predictions = classify(load_image(arguments.image))
    result = {
        "image": str(arguments.image),
        "model": "ResNet50 ImageNet pretrained weights",
        "prediction": predictions[0],
        "top_predictions": predictions[: arguments.top],
    }
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())