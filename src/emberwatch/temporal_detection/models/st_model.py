"""Spatio-temporal smoke model M3 (SmokeyNet-style), on cached tile embeddings.

The tile CNN is the fine-tuned encoder of the single-frame baseline; its embeddings are
cached once (`embed_cache`). M3 adds, on top of them:

1. a temporal module per tile (LSTM or GRU over the last T frames): smoke rises and
   spreads between frames, clouds, glare and haze change differently;
2. a spatial module across the 45 tiles (transformer encoder with a frame token): a plume
   spans neighbouring tiles, and the frame decision can weigh all of them.

The time between frames is given to the model (`dt_s`), since frames can be missing and
some cameras take one image every 30 s or 2 min.

With `differences=True` each frame also brings the difference of its tile embeddings with
the previous frame (zero for the oldest frame): input enrichment with frame differences of
the specification, computed on the cached embeddings rather than on the pixels, so that the
ablation needs no new pass of the encoder. The LSTM could learn such differences itself;
the ablation measures whether giving them explicitly helps.

Input: embeddings B x T x N x D (frames oldest first) and dt_s B x (T - 1).
Output: tile logits B x N and frame logits B.
"""

from __future__ import annotations

import torch
from torch import nn


class SpatioTemporalHead(nn.Module):
    def __init__(
        self,
        embedding_size: int = 512,
        n_tiles: int = 45,
        hidden: int = 256,
        temporal: str = "lstm",
        spatial: str = "transformer",
        layers: int = 2,
        heads: int = 4,
        dropout: float = 0.1,
        differences: bool = False,
    ) -> None:
        super().__init__()
        self.differences = differences
        if temporal not in ("lstm", "gru", "none"):
            raise ValueError("temporal must be 'lstm', 'gru' or 'none'")
        if spatial not in ("transformer", "none"):
            raise ValueError("spatial must be 'transformer' or 'none'")
        self.temporal, self.spatial = temporal, spatial
        self.project = nn.Sequential(
            nn.Linear(embedding_size * (2 if differences else 1), hidden),
            nn.LayerNorm(hidden),
            nn.GELU(),
            nn.Dropout(dropout),
        )
        self.time = nn.Linear(1, hidden)  # log(1 + minutes since the previous frame)
        if temporal == "lstm":
            self.rnn: nn.Module | None = nn.LSTM(hidden, hidden, batch_first=True)
        elif temporal == "gru":
            self.rnn = nn.GRU(hidden, hidden, batch_first=True)
        else:
            self.rnn = None
        if spatial == "transformer":
            self.frame_token = nn.Parameter(torch.zeros(1, 1, hidden))
            self.position = nn.Parameter(torch.zeros(1, n_tiles + 1, hidden))
            nn.init.trunc_normal_(self.position, std=0.02)
            layer = nn.TransformerEncoderLayer(
                hidden,
                heads,
                dim_feedforward=2 * hidden,
                dropout=dropout,
                batch_first=True,
                norm_first=True,
            )
            self.encoder = nn.TransformerEncoder(layer, layers, enable_nested_tensor=False)
            self.frame_head = nn.Linear(hidden, 1)
        self.norm = nn.LayerNorm(hidden)
        self.tile_head = nn.Linear(hidden, 1)

    def forward(
        self, embeddings: torch.Tensor, dt_s: torch.Tensor | None = None
    ) -> tuple[torch.Tensor, torch.Tensor]:
        b, t, n, _ = embeddings.shape
        if self.differences:  # change of each tile since the previous frame, 0 for the oldest
            previous = torch.cat([embeddings[:, :1], embeddings[:, :-1]], dim=1)
            embeddings = torch.cat([embeddings, embeddings - previous], dim=-1)
        x = self.project(embeddings)  # B x T x N x H
        if dt_s is None or t == 1:
            dt_s = embeddings.new_zeros(b, max(t - 1, 0))
        steps = torch.cat([dt_s.new_zeros(b, 1), dt_s], dim=1)  # B x T, 0 for the first frame
        x = x + self.time(torch.log1p(steps.clamp(min=0) / 60).unsqueeze(-1)).unsqueeze(2)

        if self.rnn is not None:  # one sequence of T steps per tile
            sequences = x.permute(0, 2, 1, 3).reshape(b * n, t, -1)
            out, _ = self.rnn(sequences)
            tiles = out[:, -1].reshape(b, n, -1)
        else:
            tiles = x[:, -1]  # current frame only
        tiles = self.norm(tiles)

        if self.spatial == "transformer":
            tokens = torch.cat([self.frame_token.expand(b, -1, -1), tiles], dim=1)
            tokens = self.encoder(tokens + self.position)
            tile_logits = self.tile_head(tokens[:, 1:]).squeeze(-1)
            frame_logits = self.frame_head(tokens[:, 0]).squeeze(-1)
        else:
            tile_logits = self.tile_head(tiles).squeeze(-1)
            frame_logits = tile_logits.max(dim=1).values
        return tile_logits, frame_logits


def model_version(settings: dict) -> str:
    """I4 `model_version` of an M3 head, e.g. m3-lstm-transformer-t5@0.1 (-diff with
    frame differences)."""
    diff = "-diff" if settings.get("differences") else ""
    return f"m3-{settings['temporal']}-{settings['spatial']}-t{settings['n_frames']}{diff}@0.1"


def build_st_model(**kwargs) -> SpatioTemporalHead:
    """M3 head on cached embeddings; keyword arguments of `SpatioTemporalHead`."""
    return SpatioTemporalHead(**kwargs)
