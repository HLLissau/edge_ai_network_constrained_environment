#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

# Add parent directory to path to import classify module
sys.path.insert(0, str(Path(__file__).parent.parent / "imagewoof_resnet50"))
from classify import load_image, IMAGEWOOF_CLASSES

import tensorflow as tf
import numpy as np


def get_breed_from_folder(folder_name):
    for _, synset, breed in IMAGEWOOF_CLASSES:
        if folder_name in (synset, breed):
            return breed
    return folder_name


def classify_batch(images, model):
    """Classify a batch of images using a pre-loaded model."""
    batch = tf.keras.applications.resnet50.preprocess_input(np.stack(images, axis=0))
    probabilities = model.predict(batch, verbose=0)
    
    results = []
    for probs in probabilities:
        selected = [
            (synset, breed, float(probs[imagenet_index]))
            for imagenet_index, synset, breed in IMAGEWOOF_CLASSES
        ]
        selected_probability = sum(p for _, _, p in selected)
        if selected_probability == 0.0:
            raise RuntimeError("ResNet-50 returned zero probability for all ImageWoof classes.")
        results.append([
            {
                "synset": synset,
                "breed": breed,
                "imagewoof_probability": p / selected_probability,
                "imagenet_probability": p,
            }
            for synset, breed, p in sorted(selected, key=lambda x: x[2], reverse=True)
        ])
    return results


def batch_classify(input_dir, output_path, batch_size=32):
    """Classify all images in directory and save results as JSON."""
    # Load model once
    model = tf.keras.applications.ResNet50(weights="imagenet")
    
    results = []
    image_batch = []
    paths_info = []
    
    for root, _, files in os.walk(input_dir):
        for file in files:
            img_path = Path(root) / file
            if img_path.suffix.lower() in ('.jpg', '.jpeg', '.png'):
                folder = Path(root).name
                true_label = get_breed_from_folder(folder)
                try:
                    image_array = load_image(img_path)
                    image_batch.append(image_array)
                    paths_info.append((str(img_path), true_label))
                    
                    # Process batch when full
                    if len(image_batch) >= batch_size:
                        predictions = classify_batch(image_batch, model)
                        for (img_path_str, true_lbl), preds in zip(paths_info, predictions):
                            results.append({
                                "image": img_path_str,
                                "true_label": true_lbl,
                                "prediction": preds[0]["breed"],
                                "confidence": preds[0]["imagewoof_probability"],
                                "top_predictions": preds
                            })
                        image_batch = []
                        paths_info = []
                        print(f"  Processed {len(results)} images...")
                except Exception as e:
                    print(f"Failed {img_path}: {e}")
    
    # Process remaining images in the last partial batch
    if image_batch:
        predictions = classify_batch(image_batch, model)
        for (img_path_str, true_lbl), preds in zip(paths_info, predictions):
            results.append({
                "image": img_path_str,
                "true_label": true_lbl,
                "prediction": preds[0]["breed"],
                "confidence": preds[0]["imagewoof_probability"],
                "top_predictions": preds
            })
    
    with open(output_path, 'w') as f:
        json.dump(results, f, indent=2)
    print(f"Classified {len(results)} images -> {output_path}")

if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description="Batch classify images in a directory.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
