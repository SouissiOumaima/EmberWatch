"""ConvLSTM encoder-decoder over several input days."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import torch


def build_convlstm(
    in_channels: int, hidden_channels: int = 64, num_layers: int = 2
) -> torch.nn.Module:
    """ConvLSTM mapping B x T x C x H x W inputs to B x 1 x H x W logits."""
    raise NotImplementedError
