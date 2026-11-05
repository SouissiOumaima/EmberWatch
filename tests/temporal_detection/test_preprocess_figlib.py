import numpy as np
import pytest

from scripts.temporal_detection import preprocess_figlib

cv2 = pytest.importorskip("cv2")


def _jpeg(shape):
    rng = np.random.default_rng(0)
    ok, buffer = cv2.imencode(".jpg", rng.integers(0, 255, shape, dtype=np.uint8))
    return buffer.tobytes()


def test_converts_frames_and_skips_other_files(tmp_path):
    src, dst = tmp_path / "raw", tmp_path / "interim"
    seq = src / "20160604_FIRE_rm-n-mobo-c"
    seq.mkdir(parents=True)
    for offset in (-60, 0):
        (seq / f"{1465065308 + offset}_{offset:+06d}.jpg").write_bytes(_jpeg((1536, 2048, 3)))
    (seq / "timelapse.mp4").write_bytes(b"video")
    (src / "labels").mkdir()

    assert preprocess_figlib.main(["--src", str(src), "--dst", str(dst)]) == 0

    frames = sorted((dst / seq.name).glob("*.jpg"))
    assert len(frames) == 2
    image = cv2.imdecode(np.fromfile(frames[0], dtype=np.uint8), cv2.IMREAD_COLOR)
    assert image.shape == (1040, 1856, 3)
    assert not (dst / seq.name / "timelapse.mp4").exists()
    # second run: nothing to redo, same result
    assert preprocess_figlib.main(["--src", str(src), "--dst", str(dst)]) == 0


def test_missing_source(tmp_path):
    assert preprocess_figlib.main(["--src", str(tmp_path / "nope")]) == 1
