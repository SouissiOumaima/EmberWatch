"""Replay worker: feed recorded frames to the detector and create alerts."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from emberwatch.common.contracts import Alert, CameraMeta


def replay_frames(sequence_dir: str | Path, interval_s: float = 60.0) -> Iterator[np.ndarray]:
    """Yield the frames of a recorded sequence as a pseudo-live stream."""
    raise NotImplementedError


def score_buffer(frames: list[np.ndarray]) -> float:
    """Run the spatio-temporal model on the rolling buffer and return the smoke probability."""
    raise NotImplementedError


def build_alert(camera: CameraMeta, frames: list[np.ndarray], score: float) -> Alert:
    """Create an alert with box, evidence frames and location (via geolocation.locate)."""
    raise NotImplementedError


def run(sequence_dir: str | Path, camera: CameraMeta, n_frames: int = 3) -> None:
    """Main loop: replay -> buffer -> score -> alert rule -> store and push alert."""
    raise NotImplementedError


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sequence_dir")
    parser.add_argument("--camera-id", required=True)
    parser.parse_args()
    raise NotImplementedError("camera metadata lookup is not implemented yet")


if __name__ == "__main__":
    main()
