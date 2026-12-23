"""Arguments of the YOLO training script (no GPU needed)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_script():
    spec = importlib.util.spec_from_file_location(
        "train_yolo", ROOT / "scripts" / "frame_detection" / "train_yolo.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def test_defaults_keep_the_original_training_settings():
    script = load_script()
    kwargs = script.train_kwargs(script.parse_args([]))
    assert kwargs["optimizer"] == "auto" and kwargs["save_period"] == -1
    assert "lr0" not in kwargs and kwargs["batch"] == 16


def test_fine_tuning_options_reach_ultralytics():
    script = load_script()
    args = script.parse_args(
        ["--optimizer", "SGD", "--lr0", "0.001", "--save-period", "1", "--batch", "8"]
    )
    kwargs = script.train_kwargs(args)
    assert (kwargs["optimizer"], kwargs["lr0"], kwargs["save_period"], kwargs["batch"]) == (
        "SGD",
        0.001,
        1,
        8,
    )


def test_lr0_with_the_automatic_optimizer_is_refused():
    with pytest.raises(SystemExit):
        load_script().parse_args(["--lr0", "0.001"])
