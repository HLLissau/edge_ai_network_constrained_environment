from __future__ import annotations

import torch
import torch.nn as nn


class DepthwiseSeparableConv(nn.Module):
    """Matches Keras SeparableConv2D: depthwise conv followed by 1x1 pointwise conv."""

    def __init__(self, in_channels: int, out_channels: int, kernel_size: int = 3, padding: int = 1):
        super().__init__()
        self.depthwise = nn.Conv2d(in_channels, in_channels, kernel_size, padding=padding, groups=in_channels, bias=False)
        self.pointwise = nn.Conv2d(in_channels, out_channels, 1, bias=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.pointwise(self.depthwise(x))


class GlobalAvgPool(nn.Module):
    """Global average pooling written as sum * (1/N).

    AdaptiveAvgPool2d/mean lower to an int8 MEAN that reuses the preceding conv's
    quantization scale, which collapses the int8 model to a constant output. The
    sum/mul form gets its own observer and only needs SUM/MUL/TRANSPOSE on device.
    """

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x.sum(dim=(2, 3), keepdim=True) * (1.0 / (x.shape[2] * x.shape[3]))


class ImageWoofCNN(nn.Module):
    """Small CNN matching the previous Keras architecture (input NCHW, float in [0, 1])."""

    def __init__(self, num_classes: int):
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(3, 24, 3, padding=1, bias=False),
            nn.BatchNorm2d(24),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            DepthwiseSeparableConv(24, 48),
            nn.BatchNorm2d(48),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            DepthwiseSeparableConv(48, 96),
            nn.BatchNorm2d(96),
            nn.ReLU(inplace=True),
            DepthwiseSeparableConv(96, 96),
            nn.BatchNorm2d(96),
            nn.ReLU(inplace=True),
            DepthwiseSeparableConv(96, 96),
            nn.BatchNorm2d(96),
            nn.ReLU(inplace=True),
        )
        self.global_pool = GlobalAvgPool()
        self.dropout = nn.Dropout(0.3)
        self.fc1 = nn.Linear(96, 96)
        self.act1 = nn.ReLU(inplace=True)
        self.fc2 = nn.Linear(96, num_classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.features(x)
        x = self.global_pool(x).flatten(1)
        x = self.dropout(x)
        x = self.act1(self.fc1(x))
        return self.fc2(x)


CUSTOM_ARCH = "custom"


def fold_input_normalization(stem: nn.Conv2d, bn: nn.BatchNorm2d, mean, std) -> None:
    """Fold (x - mean) / std into the stem so the network accepts raw [0, 1] pixels.

    The device feeds [0, 1] RGB565 pixels; folding keeps the exported graph free of
    float pre-processing ops. Only the zero-padded border differs from the original.
    """
    mean = torch.tensor(mean, dtype=stem.weight.dtype).view(1, 3, 1, 1)
    std = torch.tensor(std, dtype=stem.weight.dtype).view(1, 3, 1, 1)
    with torch.no_grad():
        stem.weight.div_(std)
        bn.running_mean.add_((stem.weight * mean).sum(dim=(1, 2, 3)))


def build_model(arch: str, num_classes: int, pretrained: bool = False) -> nn.Module:
    """Return the custom CNN or an ImageNet-pretrained timm backbone with a new head.

    ``pretrained`` only matters for timm models: it loads ImageNet weights and folds
    their input normalization into the stem. Exported checkpoints already contain the
    folded weights, so rebuild them with ``pretrained=False`` before loading.
    """
    if arch == CUSTOM_ARCH:
        return ImageWoofCNN(num_classes)

    import timm

    model = timm.create_model(arch, pretrained=pretrained, num_classes=num_classes)
    if not hasattr(model, "conv_stem") or not hasattr(model, "global_pool"):
        raise ValueError(f"Unsupported timm architecture '{arch}': expected an EfficientNet/MobileNet-style model.")
    model.global_pool.pool = GlobalAvgPool()
    if pretrained:
        fold_input_normalization(model.conv_stem, model.bn1, model.pretrained_cfg["mean"], model.pretrained_cfg["std"])
    return model
