"""Equal-recall comparison of lot 2.8: candidate threshold chosen on val, applied to test."""

import numpy as np
import pandas as pd
import pytest

from tests.frame_detection.test_m3_protocol_figlib import detections


def scored(seed: int, negative_scale: float) -> pd.DataFrame:
    frames = detections(seed)
    rng = np.random.default_rng(seed + 100)
    neg = frames["offset_s"] < 0
    frames.loc[neg, "score"] = (rng.uniform(0, 1, neg.sum()) * negative_scale).round(4)
    return frames


def test_fewer_false_positives_at_equal_recall_meet_the_target():
    import importlib.util
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "eval_hn_figlib", root / "scripts" / "frame_detection" / "eval_hn_figlib.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    base_val, base_test = scored(0, 0.6), scored(1, 0.6)
    cand_val, cand_test = scored(0, 0.1), scored(1, 0.1)  # same positives, quieter negatives
    report = script.compare(base_val, base_test, cand_val, cand_test, 2, 5, 0.45)
    assert report["candidate"]["val"]["recall"] >= report["target_val_recall"]
    base_fa = report["baseline"]["test"]["false_alarms_per_camera_day"]
    cand_fa = report["candidate"]["test"]["false_alarms_per_camera_day"]
    assert cand_fa < base_fa
    assert report["fa_reduction_on_test"] == pytest.approx(1 - cand_fa / base_fa)
    assert report["target_met"] == (report["fa_reduction_on_test"] >= 0.30)


def _script():
    import importlib.util
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "eval_hn_figlib", root / "scripts" / "frame_detection" / "eval_hn_figlib.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def test_checkpoint_choice_uses_val_only_and_prefers_fewer_false_alarms():
    script = _script()
    base_val = scored(0, 0.6)
    cands = {"noisy": scored(0, 0.6), "quiet": scored(0, 0.1)}
    report = script.select_on_val(base_val, cands, 2, 5, 0.45)
    assert report["chosen"] == "quiet"
    assert set(report["val"]) == {"noisy", "quiet"}
    for row in report["val"].values():
        assert row["recall"] >= report["target_val_recall"]
    quiet = report["val"]["quiet"]["false_alarms_per_camera_day"]
    assert quiet <= report["val"]["noisy"]["false_alarms_per_camera_day"]
