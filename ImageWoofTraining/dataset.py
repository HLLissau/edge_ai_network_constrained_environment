from __future__ import annotations

import random

from PIL import Image
import torchvision.transforms.functional as TF
import torch
from torch.utils.data import Dataset


def resize_image_to_cover(image: Image.Image, height: int, width: int) -> Image.Image:
    scale = max(width / image.width, height / image.height)
    resized_size = (round(image.width * scale), round(image.height * scale))
    return image.resize(resized_size, Image.BILINEAR)


def center_crop_image(image: Image.Image, height: int, width: int) -> Image.Image:
    left = round((image.width - width) / 2)
    top = round((image.height - height) / 2)
    return image.crop((left, top, left + width, top + height))


class ImageWoofDataset(Dataset):
    """Reads JPEGs from disk and applies the same augmentations as the previous tf.data pipeline."""

    def __init__(
        self,
        paths: list[str],
        labels: list[int],
        height: int,
        width: int,
        training: bool,
        pad: int = 8,
        teacher_targets: torch.Tensor | None = None,
    ):
        self.paths = paths
        self.labels = labels
        self.height = height
        self.width = width
        self.training = training
        self.pad = pad
        self.teacher_targets = teacher_targets

    def __len__(self) -> int:
        return len(self.paths)

    def __getitem__(self, index: int):
        image = Image.open(self.paths[index]).convert("RGB")
        image = resize_image_to_cover(image, self.height, self.width)

        if self.training:
            if self.teacher_targets is not None:
                image = center_crop_image(image, self.height, self.width)
            else:
                max_left = image.width - self.width
                max_top = image.height - self.height
                left = random.randint(0, max_left)
                top = random.randint(0, max_top)
                image = TF.crop(image, top, left, self.height, self.width)
            if random.random() < 0.5:
                image = TF.hflip(image)
            image = TF.adjust_contrast(image, random.uniform(0.85, 1.15))
            image = TF.adjust_brightness(image, 1.0 + random.uniform(-0.08, 0.08))
            image = TF.adjust_saturation(image, random.uniform(0.9, 1.1))
        else:
            image = center_crop_image(image, self.height, self.width)

        tensor = TF.to_tensor(image)  # float32 in [0, 1], shape CHW
        if self.teacher_targets is not None:
            return tensor, self.labels[index], self.teacher_targets[index]
        return tensor, self.labels[index]
