import json
from pathlib import Path

import pytest

from emberwatch.common.contracts import Box, CameraMeta
from emberwatch.geolocation import pixel_to_elevation, rescale_box

CAMERAS = Path(__file__).resolve().parents[2] / "src/emberwatch/geolocation/cameras.json"


@pytest.fixture(scope="module")
def camera() -> CameraMeta:
    """A 3072 x 2048 (3:2) camera."""
    entries = json.loads(CAMERAS.read_text(encoding="utf-8"))["cameras"]
    return CameraMeta.model_validate(entries["hp-n-mobo-c"])


def _elevation(y: float, camera: CameraMeta) -> float:
    return pixel_to_elevation(y, camera.image_height, camera.vfov_deg)


def test_same_size_is_identity(camera):
    box = Box(x1=1810, y1=942, x2=2075, y2=1180)
    out = rescale_box(box, (camera.image_width, camera.image_height), camera)
    assert (out.x1, out.y1, out.x2, out.y2) == pytest.approx((1810, 942, 2075, 1180))


def test_accepts_a_plain_sequence(camera):
    out = rescale_box((10, 20, 30, 40), (camera.image_width, camera.image_height), camera)
    assert (out.x1, out.y1, out.x2, out.y2) == pytest.approx((10, 20, 30, 40))


def test_4_3_frame_on_a_3_2_camera(camera):
    # 2048 x 1536 frame: one uniform scale of 1.5 about the centre.
    out = rescale_box((1280, 688, 1335, 745), (2048, 1536), camera)
    assert out.x1 == pytest.approx(1536 + (1280 - 1024) * 1.5)
    assert out.x2 == pytest.approx(1536 + (1335 - 1024) * 1.5)
    assert out.y1 == pytest.approx(1024 + (688 - 768) * 1.5)
    assert out.y2 == pytest.approx(1024 + (745 - 768) * 1.5)
    assert (out.x2 - out.x1) / (out.y2 - out.y1) == pytest.approx(55 / 57)  # aspect kept


def test_the_frame_centre_stays_the_image_centre(camera):
    out = rescale_box((1000, 760, 1048, 776), (2048, 1536), camera)
    assert (out.x1 + out.x2) / 2 == pytest.approx(camera.image_width / 2)
    assert (out.y1 + out.y2) / 2 == pytest.approx(camera.image_height / 2)


def test_crop_offset_is_added_back_before_scaling(camera):
    cropped = rescale_box((100, 200, 160, 260), (3072, 2048), camera, crop_offset=(0, 300))
    uncropped = rescale_box((100, 500, 160, 560), (3072, 2048), camera)
    assert (cropped.x1, cropped.y1, cropped.x2, cropped.y2) == pytest.approx(
        (uncropped.x1, uncropped.y1, uncropped.x2, uncropped.y2)
    )
    left = rescale_box((100, 200, 160, 260), (3072, 2048), camera, crop_offset=(50, 0))
    assert left.x1 == pytest.approx(150)


def test_per_axis_scaling_would_give_another_elevation(camera):
    frame = (2048, 1536)
    y = 1000
    uniform_y = rescale_box((0, y, 10, y + 10), frame, camera).y1
    per_axis_y = camera.image_height / 2 + (y - frame[1] / 2) * camera.image_height / frame[1]
    gap = abs(_elevation(uniform_y, camera) - _elevation(per_axis_y, camera))
    assert gap > 0.5  # degrees: enough to move a ray several km along the ground


def test_box_from_a_cropped_figlib_frame(camera):
    # FIgLib: 1856 x 1392 original, 352 sky rows removed -> 1856 x 1040 network input.
    out = rescale_box((900, 400, 1000, 500), (1856, 1392), camera, crop_offset=(0, 352))
    scale = camera.image_width / 1856
    assert out.x1 == pytest.approx(1536 + (900 - 928) * scale)
    assert out.y1 == pytest.approx(1024 + (400 + 352 - 696) * scale)
    assert out.y2 - out.y1 == pytest.approx(100 * scale)
    # Without the offset the box would sit 352 original rows too high.
    wrong = rescale_box((900, 400, 1000, 500), (1856, 1392), camera)
    assert out.y1 - wrong.y1 == pytest.approx(352 * scale)
