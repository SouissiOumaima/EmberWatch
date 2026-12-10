"""eval_dfire.py: device handling of the throughput passes (no GPU or model needed)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def eval_dfire():
    spec = importlib.util.spec_from_file_location(
        "eval_dfire", ROOT / "scripts" / "frame_detection" / "eval_dfire.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("device", ["cpu", "CPU", " cpu "])
def test_cpu_device_gives_a_single_cpu_pass(eval_dfire, device):
    assert eval_dfire.throughput_devices(device, skip_cpu=False) == {"cpu": "cpu"}
    assert eval_dfire.throughput_devices(device, skip_cpu=True) == {"cpu": "cpu"}


def test_gpu_device_adds_a_cpu_pass_unless_skipped(eval_dfire):
    assert eval_dfire.throughput_devices("0", skip_cpu=False) == {"gpu": "0", "cpu": "cpu"}
    assert eval_dfire.throughput_devices("0", skip_cpu=True) == {"gpu": "0"}


@pytest.mark.parametrize(
    ("device", "index"), [("0", 0), ("1", 1), ("0,1", 0), ("cuda", 0), ("cuda:1", 1)]
)
def test_gpu_index(eval_dfire, device, index):
    assert eval_dfire.gpu_index(device) == index
