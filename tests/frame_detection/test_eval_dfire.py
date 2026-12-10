"""eval_dfire.py: device handling of the throughput passes (no GPU or model needed)."""

import importlib.util
import json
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


PAIRS = [
    {"a": "test/x.jpg", "b": "train/y.jpg", "distance": 3},
    {"a": "test/x.jpg", "b": "train/z.jpg", "distance": 1},
    {"a": "val/v.jpg", "b": "train/y.jpg", "distance": 0},
]


def test_near_duplicates_read_from_the_pairs_csv(eval_dfire, tmp_path):
    lines = ["a,b,distance", *(f"{p['a']},{p['b']},{p['distance']}" for p in PAIRS)]
    (tmp_path / "near_duplicates.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    summary = {"max_distance": 4, "count": 3, "pairs_file": "near_duplicates.csv"}
    (tmp_path / "report.json").write_text(json.dumps({"near_duplicates": summary}))
    dup = eval_dfire.load_near_duplicates(tmp_path / "report.json")
    assert dup["pairs"] == PAIRS
    assert eval_dfire.test_train_near_duplicates(dup) == {"test/x.jpg": 1}


def test_near_duplicates_inline_in_an_older_report(eval_dfire, tmp_path):
    report = {"near_duplicates": {"max_distance": 4, "count": 3, "pairs": PAIRS}}
    (tmp_path / "report.json").write_text(json.dumps(report))
    dup = eval_dfire.load_near_duplicates(tmp_path / "report.json")
    assert eval_dfire.test_train_near_duplicates(dup) == {"test/x.jpg": 1}
