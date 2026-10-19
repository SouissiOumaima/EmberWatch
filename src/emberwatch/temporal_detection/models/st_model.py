"""Spatio-temporal smoke model (SmokeyNet-style: tile CNN -> temporal module -> ViT)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import torch


def build_st_model(
    backbone: str = "resnet34", n_frames: int = 3, temporal: str = "lstm", **kwargs: Any
) -> torch.nn.Module:
    """Create the model: B x N x T x C x H x W input -> tile logits (B x T), image logits (B)."""
    raise NotImplementedError


def predict_sequence(model: torch.nn.Module, frames: torch.Tensor) -> torch.Tensor:
    """Online per-step smoke probability for a whole sequence (uses only frames <= t)."""
    raise NotImplementedError
