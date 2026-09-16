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
        self.global_pool = nn.AdaptiveAvgPool2d(1)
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
