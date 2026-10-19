"""Training entry point for spread models."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from emberwatch.common.io import load_yaml


def train(config: dict[str, Any]) -> Path:
    """Train the configured spread model and return the path of the best checkpoint."""
    raise NotImplementedError


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/forecasting/default.yaml")
    args = parser.parse_args()
    train(load_yaml(args.config))


if __name__ == "__main__":
    main()
