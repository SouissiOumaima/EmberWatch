"""Single-frame baseline: a CNN scores each tile of one frame, the frame score is the top tile.

FIgLib only gives frame labels (smoke visible or not), not where the smoke is, so the model
learns tile scores through the frame label (multiple-instance learning): the frame logit is
the maximum tile logit. Besides giving the reference that M3 must beat, the fine-tuned CNN
is reused as the tile encoder of M3 (its embeddings are cached in the next step).
"""

from __future__ import annotations

import torch
from torch import nn

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


class TileClassifier(nn.Module):
    """B x N x H x W x C uint8 tiles -> tile logits (B x N) and frame logits (B)."""

    def __init__(
        self, backbone: str = "resnet34", pretrained: bool = True, pooling: str = "max"
    ) -> None:
        super().__init__()
        import timm  # heavy, imported only when a model is built

        if pooling not in ("max", "logsumexp"):
            raise ValueError("pooling must be 'max' or 'logsumexp'")
        self.backbone_name, self.pooling = backbone, pooling
        self.encoder = timm.create_model(backbone, pretrained=pretrained, num_classes=0)
        self.head = nn.Linear(self.encoder.num_features, 1)
        self.register_buffer("mean", torch.tensor(IMAGENET_MEAN).view(1, 3, 1, 1) * 255)
        self.register_buffer("std", torch.tensor(IMAGENET_STD).view(1, 3, 1, 1) * 255)

    @property
    def embedding_size(self) -> int:
        return self.encoder.num_features

    def embed(self, tiles: torch.Tensor) -> torch.Tensor:
        """B x N x H x W x C uint8 tiles -> B x N x D embeddings."""
        b, n, h, w, c = tiles.shape
        x = tiles.reshape(b * n, h, w, c).permute(0, 3, 1, 2).float()
        x = (x - self.mean) / self.std
        return self.encoder(x).reshape(b, n, -1)

    def forward(self, tiles: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        tile_logits = self.head(self.embed(tiles)).squeeze(-1)  # B x N
        if self.pooling == "max":
            frame_logits = tile_logits.max(dim=1).values
        else:  # smooth maximum (every tile gets some gradient), minus log N to stay unbiased
            n_tiles = torch.tensor(float(tile_logits.shape[1]), device=tile_logits.device)
            frame_logits = torch.logsumexp(tile_logits, dim=1) - torch.log(n_tiles)
        return tile_logits, frame_logits
