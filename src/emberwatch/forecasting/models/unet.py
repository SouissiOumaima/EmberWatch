"""2D U-Net on the last input day."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import torch


def build_unet(in_channels: int, encoder: str = "resnet18") -> torch.nn.Module:
    """U-Net (segmentation_models_pytorch) returning one logit map per sample."""
    raise NotImplementedError
