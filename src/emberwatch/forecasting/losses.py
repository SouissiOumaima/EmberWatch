"""Losses for next-day spread, ignoring pixels with an uncertain label."""

from __future__ import annotations

import torch
import torch.nn.functional as F


def masked_bce_with_logits(
    logits: torch.Tensor, target: torch.Tensor, valid: torch.Tensor, pos_weight: float = 1.0
) -> torch.Tensor:
    """Mean binary cross-entropy over valid pixels, fire pixels weighted by `pos_weight`.

    Pixels where `valid` is False (uncertain labels) contribute nothing, whatever their
    target or logit, and do not count in the mean.
    """
    weight = torch.as_tensor(pos_weight, dtype=logits.dtype, device=logits.device)
    loss = F.binary_cross_entropy_with_logits(
        logits, target.to(logits.dtype), pos_weight=weight, reduction="none"
    )
    loss = torch.where(valid, loss, torch.zeros_like(loss))
    return loss.sum() / valid.sum().clamp_min(1)
