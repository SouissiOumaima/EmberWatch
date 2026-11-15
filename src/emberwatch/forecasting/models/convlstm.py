"""ConvLSTM encoder-decoder over several input days.

A convolutional encoder shared by all days downsamples each day by 4, ConvLSTM layers run over
the days on these features, and a decoder brings the last state back to full resolution with
skip connections from the last day. Downsampling gives the wide receptive field that a few
3 x 3 ConvLSTM steps do not have at 375 m per pixel.
"""

from __future__ import annotations

import torch
from torch import nn

from emberwatch.forecasting.models.unet import ConvBlock


class ConvLSTMCell(nn.Module):
    """One ConvLSTM step (Shi et al., 2015), without peephole connections."""

    def __init__(self, in_channels: int, hidden_channels: int, kernel_size: int = 3) -> None:
        super().__init__()
        self.hidden_channels = hidden_channels
        self.gates = nn.Conv2d(
            in_channels + hidden_channels,
            4 * hidden_channels,
            kernel_size,
            padding=kernel_size // 2,
        )

    def initial_state(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        hidden = x.new_zeros(x.shape[0], self.hidden_channels, *x.shape[-2:])
        return hidden, hidden.clone()

    def forward(
        self, x: torch.Tensor, state: tuple[torch.Tensor, torch.Tensor]
    ) -> tuple[torch.Tensor, torch.Tensor]:
        hidden, cell = state
        gates = self.gates(torch.cat([x, hidden], dim=1))
        input_gate, forget_gate, output_gate, candidate = gates.chunk(4, dim=1)
        cell = torch.sigmoid(forget_gate) * cell
        cell = cell + torch.sigmoid(input_gate) * torch.tanh(candidate)
        return torch.sigmoid(output_gate) * torch.tanh(cell), cell


class ConvLSTMNet(nn.Module):
    """Maps B x T x C x H x W inputs to B x H x W logits, the same output as the U-Net."""

    def __init__(
        self,
        in_channels: int,
        hidden_channels: int = 64,
        num_layers: int = 2,
        base_channels: int = 32,
        kernel_size: int = 3,
    ) -> None:
        super().__init__()
        self.down1 = ConvBlock(in_channels, base_channels)
        self.down2 = ConvBlock(base_channels, 2 * base_channels)
        self.down3 = ConvBlock(2 * base_channels, 2 * base_channels)
        self.pool = nn.MaxPool2d(2)
        sizes = [2 * base_channels] + [hidden_channels] * num_layers
        self.cells = nn.ModuleList(
            ConvLSTMCell(a, b, kernel_size) for a, b in zip(sizes[:-1], sizes[1:], strict=True)
        )
        self.up2 = nn.ConvTranspose2d(hidden_channels, 2 * base_channels, 2, stride=2)
        self.decode2 = ConvBlock(4 * base_channels, 2 * base_channels)
        self.up1 = nn.ConvTranspose2d(2 * base_channels, base_channels, 2, stride=2)
        self.decode1 = ConvBlock(2 * base_channels, base_channels)
        self.head = nn.Conv2d(base_channels, 1, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.ndim != 5:
            raise ValueError(f"expected B x T x C x H x W, got shape {tuple(x.shape)}")
        if x.shape[-2] % 4 or x.shape[-1] % 4:
            raise ValueError(f"height and width must be multiples of 4, got {tuple(x.shape)}")
        batch, days = x.shape[:2]
        skip1 = self.down1(x.flatten(0, 1))
        skip2 = self.down2(self.pool(skip1))
        features = self.down3(self.pool(skip2)).unflatten(0, (batch, days))

        states = [cell.initial_state(features[:, 0]) for cell in self.cells]
        for t in range(days):
            step = features[:, t]
            for i, cell in enumerate(self.cells):
                states[i] = cell(step, states[i])
                step = states[i][0]

        skip1 = skip1.unflatten(0, (batch, days))[:, -1]
        skip2 = skip2.unflatten(0, (batch, days))[:, -1]
        out = self.decode2(torch.cat([self.up2(step), skip2], dim=1))
        out = self.decode1(torch.cat([self.up1(out), skip1], dim=1))
        return self.head(out).squeeze(1)


def build_convlstm(
    in_channels: int,
    hidden_channels: int = 64,
    num_layers: int = 2,
    base_channels: int = 32,
    kernel_size: int = 3,
) -> ConvLSTMNet:
    """ConvLSTM mapping B x T x C x H x W inputs to B x H x W logits."""
    return ConvLSTMNet(in_channels, hidden_channels, num_layers, base_channels, kernel_size)
