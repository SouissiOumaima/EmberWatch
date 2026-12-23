"""Prediction and checkpoints for torch spread models."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

from emberwatch.forecasting.data.datacube import UNCERTAIN
from emberwatch.forecasting.models.unet import SmallUNet, build_unet


def resolve_device(name: str = "auto") -> torch.device:
    if name == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    return torch.device(name)


@torch.no_grad()
def predict_tiles(
    model: torch.nn.Module, dataset: Dataset, device: torch.device, batch_size: int = 64
) -> tuple[np.ndarray, np.ndarray]:
    """Fire probabilities (N x H x W) and labels in {-1, 0, 1} for every sample of `dataset`."""
    model.eval()
    probs, targets = [], []
    for x, y, valid in DataLoader(dataset, batch_size=batch_size, shuffle=False):
        probs.append(torch.sigmoid(model(x.to(device))).cpu().numpy())
        targets.append(np.where(valid.numpy(), y.numpy(), UNCERTAIN).astype(np.int8))
    return np.concatenate(probs), np.concatenate(targets)


def save_checkpoint(
    path: str | Path, model: torch.nn.Module, config: dict[str, Any], **info: Any
) -> Path:
    """Weights, configuration and training information (epoch, eval AP...) in one file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model_state": model.state_dict(), "config": config, **info}, path)
    return path


def load_unet_checkpoint(
    path: str | Path, device: torch.device | None = None
) -> tuple[SmallUNet, dict[str, Any]]:
    device = device or torch.device("cpu")
    checkpoint = torch.load(path, map_location=device, weights_only=True)
    config = checkpoint["config"]
    channels = config["data"]["ndws"]["channels"]
    model = build_unet(len(channels), **config["model"]["unet"]).to(device)
    model.load_state_dict(checkpoint["model_state"])
    model.eval()
    return model, checkpoint
