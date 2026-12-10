"""train_yolo.py: time per epoch counts the epochs actually trained (no GPU needed)."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def train_yolo():
    spec = importlib.util.spec_from_file_location(
        "train_yolo", ROOT / "scripts" / "frame_detection" / "train_yolo.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_early_stop_counts_the_epochs_trained(train_yolo):
    # Ultralytics keeps the 0-based index of the last epoch in trainer.epoch
    assert train_yolo.epochs_run(SimpleNamespace(epoch=60), requested=100) == 61


def test_unknown_epoch_falls_back_to_the_request(train_yolo):
    assert train_yolo.epochs_run(SimpleNamespace(), requested=100) == 100
    assert train_yolo.epochs_run(SimpleNamespace(epoch=None), requested=5) == 5


def test_timing_line_divides_by_the_epochs_trained(train_yolo):
    line = train_yolo.timing_line(elapsed_s=61 * 300, epochs=61)
    assert line == "total time: 305.0 min, 61 epochs trained, 5.0 min per epoch"
