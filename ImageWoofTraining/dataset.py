from __future__ import annotations

import random

import torchvision.transforms.functional as TF
from PIL import Image
from torch.utils.data import Dataset


class ImageWoofDataset(Dataset):
    """Reads JPEGs from disk and applies the same augmentations as the previous tf.data pipeline."""

    def __init__(self, paths: list[str], labels: list[int], height: int, width: int, training: bool, pad: int = 8):
        self.paths = paths
        self.labels = labels
        self.height = height
        self.width = width
        self.training = training
        self.pad = pad

    def __len__(self) -> int:
        return len(self.paths)

    def __getitem__(self, index: int):
        image = Image.open(self.paths[index]).convert("RGB")
        image = image.resize((self.width, self.height), Image.BILINEAR)

        if self.training:
            image = TF.pad(image, self.pad, padding_mode="reflect")
            left = random.randint(0, 2 * self.pad)
            top = random.randint(0, 2 * self.pad)
            image = TF.crop(image, top, left, self.height, self.width)
            if random.random() < 0.5:
                image = TF.hflip(image)
            image = TF.adjust_contrast(image, random.uniform(0.85, 1.15))
            image = TF.adjust_brightness(image, 1.0 + random.uniform(-0.08, 0.08))
            image = TF.adjust_saturation(image, random.uniform(0.9, 1.1))

        tensor = TF.to_tensor(image)  # float32 in [0, 1], shape CHW
        return tensor, self.labels[index]
