from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader

from dataset import ImageWoofDataset


def load_teacher_targets(
    image_paths: list[str],
    labels: list[int],
    class_indices: list[int],
    height: int,
    width: int,
    cache_path: Path,
    batch_size: int = 32,
    rgb565: bool = False,
) -> torch.Tensor:
    if not image_paths:
        raise ValueError("Cannot generate distillation targets for an empty dataset.")
    if len(image_paths) != len(labels):
        raise ValueError("Image paths and labels must have the same length.")

    if cache_path.is_file():
        with np.load(cache_path, allow_pickle=False) as cache:
            cache_matches = (
                cache["image_paths"].tolist() == image_paths
                and cache["class_indices"].tolist() == class_indices
                and int(cache["height"]) == height
                and int(cache["width"]) == width
                and "rgb565" in cache.files
                and bool(cache["rgb565"]) == rgb565
            )
            if cache_matches:
                targets = torch.from_numpy(cache["targets"].copy())
                if targets.shape == (len(image_paths), len(class_indices)):
                    return targets

    import tensorflow as tf

    print(f"Generating ResNet-50 teacher targets for {len(image_paths)} training images.")
    teacher = tf.keras.applications.ResNet50(weights="imagenet")
    target_dataset = ImageWoofDataset(image_paths, labels, height, width, training=False, rgb565=rgb565)
    target_loader = DataLoader(target_dataset, batch_size=batch_size, shuffle=False)
    target_batches = []

    with tf.device("/CPU:0"):
        for images, _ in target_loader:
            teacher_images = images.permute(0, 2, 3, 1).numpy() * 255.0
            teacher_images = tf.image.resize(teacher_images, (224, 224), method="bilinear")
            teacher_images = tf.keras.applications.resnet50.preprocess_input(teacher_images)
            imagenet_probabilities = teacher(teacher_images, training=False).numpy()
            selected = imagenet_probabilities[:, class_indices]
            selected_sum = selected.sum(axis=1, keepdims=True)
            if np.any(selected_sum <= 0.0):
                raise RuntimeError("ResNet-50 returned zero probability for all ImageWoof classes.")
            target_batches.append(selected / selected_sum)

    targets = np.concatenate(target_batches).astype(np.float32)
    del teacher
    tf.keras.backend.clear_session()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        cache_path,
        image_paths=np.asarray(image_paths),
        class_indices=np.asarray(class_indices, dtype=np.int32),
        height=np.asarray(height, dtype=np.int32),
        width=np.asarray(width, dtype=np.int32),
        rgb565=np.asarray(rgb565),
        targets=targets,
    )
    return torch.from_numpy(targets)


def distillation_loss(
    student_logits: torch.Tensor,
    teacher_probabilities: torch.Tensor,
    temperature: float,
) -> torch.Tensor:
    if temperature <= 0.0:
        raise ValueError("Distillation temperature must be positive.")

    teacher_logits = torch.log(teacher_probabilities.clamp_min(1e-8))
    teacher_targets = F.softmax(teacher_logits / temperature, dim=1)
    student_log_probabilities = F.log_softmax(student_logits / temperature, dim=1)
    return F.kl_div(student_log_probabilities, teacher_targets, reduction="batchmean") * temperature**2