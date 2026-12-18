"""Error analysis of the missed fires: selection, score profile and contact sheets."""

import numpy as np
import pandas as pd
import pytest

from emberwatch.temporal_detection import missed_fires as mf


def _predictions(model, scores_by_sequence):
    rows = []
    for sequence_id, scores in scores_by_sequence.items():
        for i, score in enumerate(scores):
            offset = (i - 3) * 60
            stamp = pd.Timestamp(1_600_000_000 + i * 60, unit="s", tz="UTC")
            rows.append(
                {
                    "schema_version": "1.0",
                    "model_version": model,
                    "sequence_id": sequence_id,
                    "fire_id": sequence_id[:13],
                    "camera_id": sequence_id[14:],
                    "timestamp": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "offset_s": offset,
                    "label": int(offset >= 0),
                    "score": score,
                }
            )
    return pd.DataFrame(rows)


SEEN = "20200101_FIRE_aa-n-mobo-c"
MISSED = "20200102_FIRE_bb-s-mobo-c"
HALF = "20200103_FIRE_cc-e-mobo-c"


def test_missed_sequences_keeps_the_fires_every_model_misses(tmp_path):
    a = _predictions(
        "a@0.1",
        {
            SEEN: [0.1] * 3 + [0.9] * 5,
            MISSED: [0.1] * 3 + [0.6, 0.2, 0.2, 0.6, 0.2],
            HALF: [0.1] * 3 + [0.9] * 5,
        },
    )
    b = _predictions("b@0.1", {SEEN: [0.1] * 8, MISSED: [0.2] * 8, HALF: [0.99] * 8})
    a.to_csv(tmp_path / "a.csv", index=False)
    b.to_csv(tmp_path / "b.csv", index=False)
    models = mf.parse_predictions([f"{tmp_path / 'a.csv'}:0.5", f"{tmp_path / 'b.csv'}:0.95"])
    assert [m[0] for m in models] == ["a@0.1", "b@0.1"]
    # SEEN: detected by a; HALF: detected by both; MISSED: by none
    assert mf.missed_sequences(models) == [MISSED]
    profile = mf.score_profile(a, MISSED, 0.5)
    assert profile == {
        "max_after": 0.6,
        "max_after_at_min": 0,
        "median_after": 0.2,
        "frames_above_after": 2,
        "frames_after": 5,
        "max_before": 0.1,
        "frames_before": 3,
    }
    with pytest.raises(ValueError):
        mf.parse_predictions(["no_threshold.csv"])


def test_contact_sheet_and_cli(tmp_path, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    from emberwatch.temporal_detection.data.figlib import encode_frame

    rng = np.random.default_rng(0)
    folder = tmp_path / "frames" / MISSED
    folder.mkdir(parents=True)
    for i in range(45):
        offset = (i - 3) * 60
        image = rng.integers(60, 120, (1040, 1856, 3), dtype=np.uint8)
        if offset >= 0:
            image[300:420, 900:1100] = 220  # the smoke: a bright patch after ignition
        (folder / f"{1_600_000_000 + i * 60}_{offset:+06d}.jpg").write_bytes(encode_frame(image))
    scores = [0.1] * 3 + [0.3] * 42
    # another camera of the same fire, same timestamps, other scores (not on disk)
    other = "20200102_FIRE_bb-n-mobo-c"
    _predictions("baseline-resnet34@0.1", {MISSED: scores, other: [0.05] * 45}).to_csv(
        tmp_path / "p.csv", index=False
    )

    def fake_scorer(encoder, onnx):
        def score(image, timestamp):
            tiles = [(x, y) for y in (0, 400, 800) for x in range(0, 1632, 204)]
            return tiles, np.linspace(0, 1, len(tiles)), 224

        return score

    monkeypatch.setattr(mf, "encoder_scorer", fake_scorer)
    out = tmp_path / "out"
    assert (
        mf.main(
            [
                "--predictions",
                f"{tmp_path / 'p.csv'}:0.7",
                "--frames-root",
                str(tmp_path / "frames"),
                "--encoder",
                "x.pt",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    sheet = cv2.imread(str(out / f"{MISSED}.jpg"))
    assert sheet.shape == (2 * 520, 3 * 928, 3)
    # the difference panel (bottom right) is bright where the smoke appeared, dark elsewhere
    diff = sheet[520:, 2 * 928 :].mean(axis=2)
    assert diff[150:210, 450:550].mean() > 200 and diff[400:, :300].mean() < 60
    table = pd.read_csv(out / "missed_fires.csv")
    assert set(table["sequence_id"]) == {MISSED, "20200102_FIRE_bb-n-mobo-c"}
    row = table.set_index("sequence_id").loc[MISSED]
    assert row["baseline-resnet34@0.1:max_after"] == 0.3
    assert row["top_tile_+20min"] == 1.0
