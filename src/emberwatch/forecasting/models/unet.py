"""Small 2D U-Net for next-day spread on NDWS tiles (32 x 32 crops, 64 x 64 at evaluation).

A pretrained encoder (e.g. ResNet) downsamples by 32, which leaves a 1 x 1 bottleneck on a
32 x 32 crop, and its ImageNet weights do not apply to 12 geophysical channels. This network
uses `depth` poolings only (default 3: 32 -> 4 pixels at the bottleneck).
"""

from __future__ import annotations

import torch
from torch import nn


class ConvBlock(nn.Sequential):
    """Two 3 x 3 convolutions with batch norm and ReLU."""

    def __init__(self, in_channels: int, out_channels: int, dropout: float = 0.0) -> None:
        layers: list[nn.Module] = [
            nn.Conv2d(in_channels, out_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_channels, out_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
        ]
        if dropout > 0:
            layers.append(nn.Dropout2d(dropout))
        super().__init__(*layers)


class SmallUNet(nn.Module):
    """U-Net returning one logit map per sample (N x C x H x W -> N x H x W)."""

    def __init__(
        self, in_channels: int, base_channels: int = 32, depth: int = 3, dropout: float = 0.1
    ) -> None:
        super().__init__()
        widths = [base_channels * 2**i for i in range(depth + 1)]
        self.depth = depth
        self.encoder = nn.ModuleList()
        previous = in_channels
        for width in widths[:-1]:
            self.encoder.append(ConvBlock(previous, width))
            previous = width
        self.pool = nn.MaxPool2d(2)
        self.bottleneck = ConvBlock(widths[-2], widths[-1], dropout)
        self.upsample = nn.ModuleList()
        self.decoder = nn.ModuleList()
        for width, deeper in zip(reversed(widths[:-1]), reversed(widths[1:]), strict=True):
            self.upsample.append(nn.ConvTranspose2d(deeper, width, 2, stride=2))
            self.decoder.append(ConvBlock(2 * width, width))
        self.head = nn.Conv2d(widths[0], 1, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        factor = 2**self.depth
        if x.shape[-2] % factor or x.shape[-1] % factor:
            raise ValueError(f"height and width must be multiples of {factor}, got {x.shape}")
        skips = []
        for block in self.encoder:
            x = block(x)
            skips.append(x)
            x = self.pool(x)
        x = self.bottleneck(x)
        for up, block, skip in zip(self.upsample, self.decoder, reversed(skips), strict=True):
            x = block(torch.cat([up(x), skip], dim=1))
        return self.head(x).squeeze(1)


def build_unet(
    in_channels: int, base_channels: int = 32, depth: int = 3, dropout: float = 0.1
) -> SmallUNet:
    return SmallUNet(in_channels, base_channels, depth, dropout)
