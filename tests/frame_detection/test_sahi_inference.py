import numpy as np
import pytest

from emberwatch.frame_detection import sahi_inference
from emberwatch.frame_detection.sahi_inference import detect_sliced, frame_score, to_detections


def test_to_detections_clips_drops_and_sorts():
    raw = [
        (-5.0, 10.0, 50.0, 60.0, 0.4),  # clipped on the left
        (90.0, 10.0, 120.0, 30.0, 0.9),  # clipped on the right
        (100.0, 10.0, 130.0, 30.0, 0.8),  # entirely outside once clipped -> dropped
    ]
    detections = to_detections(raw, width=100, height=80)
    assert [score for _, score in detections] == [0.9, 0.4]
    best, other = detections[0][0], detections[1][0]
    assert (best.x1, best.x2) == (90.0, 100.0)
    assert (other.x1, other.y2) == (0.0, 60.0)


def test_frame_score_is_best_confidence_or_zero():
    assert frame_score([]) == 0.0
    assert frame_score(to_detections([(0, 0, 5, 5, 0.3), (1, 1, 4, 4, 0.7)], 10, 10)) == 0.7


def test_detect_sliced_maps_to_original_pixels(monkeypatch):
    calls = {}

    def fake_load(weights, conf, device):
        calls["load"] = (weights, conf, device)
        return "model"

    def fake_predict(model, image, slice_size, overlap):
        calls["predict"] = (model, image.shape, slice_size, overlap)
        return [(10.0, 20.0, 1900.0, 50.0, 0.6)]

    monkeypatch.setattr(sahi_inference, "load_detection_model", fake_load)
    monkeypatch.setattr(sahi_inference, "_predict", fake_predict)
    image = np.zeros((1040, 1856, 3), dtype=np.uint8)
    detections = detect_sliced(image, "best.pt", slice_size=512, overlap=0.1, conf=0.05)

    assert calls["load"] == ("best.pt", 0.05, None)
    assert calls["predict"] == ("model", (1040, 1856, 3), 512, 0.1)
    ((box, score),) = detections
    assert box.x2 == 1856.0 and score == 0.6


@pytest.mark.parametrize("shape", [(10, 10), (10, 10, 1)])
def test_detect_sliced_rejects_non_rgb(shape):
    with pytest.raises(ValueError):
        detect_sliced(np.zeros(shape, dtype=np.uint8), "best.pt")
