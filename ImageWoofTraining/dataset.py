from __future__ import annotations

import random

from PIL import Image
import torchvision.transforms.functional as TF
import torch
from torch.utils.data import Dataset

from frames import center_crop_image, resize_image_to_cover, rgb565_round_trip


class ImageWoofDataset(Dataset):
    """Reads JPEGs from disk and applies the same augmentations as the previous tf.data pipeline.

    With ``rgb565`` enabled, every sample is reduced to the device's RGB565 colour
    precision after cropping and augmentation, matching on-device inference input.
    """

    def __init__(
        self,
        paths: list[str],
        labels: list[int],
        height: int,
        width: int,
        training: bool,
        pad: int = 8,
        teacher_targets: torch.Tensor | None = None,
        rgb565: bool = False,
    ):
        self.paths = paths
        self.labels = labels
        self.height = height
        self.width = width
        self.training = training
        self.pad = pad
        self.teacher_targets = teacher_targets
        self.rgb565 = rgb565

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

        if self.rgb565:
            image = rgb565_round_trip(image)

        tensor = TF.to_tensor(image)  # float32 in [0, 1], shape CHW
        if self.teacher_targets is not None:
            return tensor, self.labels[index], self.teacher_targets[index]
        return tensor, self.labels[index]
