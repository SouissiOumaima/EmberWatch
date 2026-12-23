"""Original frame sizes and the frame -> camera box mapping (no deep-learning dependency)."""

import io
import tarfile
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from backend.app.workers.inference_worker import build_alert, load_cameras
from emberwatch.geolocation import rescale_box
from emberwatch.temporal_detection.frame_sizes import (
    jpeg_size,
    load_frame_sizes,
    size_from_archive,
    write_frame_sizes,
)
from emberwatch.temporal_detection.online import tile_box


def _jpeg(width: int, height: int) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (90, 120, 160)).save(out, format="JPEG", quality=90)
    return out.getvalue()


def test_jpeg_size_needs_only_the_header():
    data = _jpeg(2048, 1536)
    assert jpeg_size(data[:2048]) == (2048, 1536)


def test_size_from_archive_reads_the_first_frame_only():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in [
            ("seq/readme.txt", b"not a frame"),
            ("seq/1599341409_+00300.jpg", _jpeg(2048, 1536)),
            ("seq/1599341469_+00360.jpg", b"never read"),
        ]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    buffer.seek(0)
    assert size_from_archive(buffer) == (2048, 1536)


def test_frame_sizes_csv_round_trip(tmp_path):
    path = tmp_path / "sizes.csv"
    assert load_frame_sizes(path) == {}
    write_frame_sizes({"b_seq": (3072, 2048), "a_seq": (2048, 1536)}, path)
    assert path.read_text().splitlines()[:2] == ["sequence_id,width,height", "a_seq,2048,1536"]
    assert load_frame_sizes(path) == {"a_seq": (2048, 1536), "b_seq": (3072, 2048)}


def _camera(width=3072, height=2048):
    camera = load_cameras()["hp-n-mobo-c"]
    return camera.model_copy(update={"image_width": width, "image_height": height})


def test_same_size_is_unchanged():
    assert rescale_box([10, 20, 30, 40], (3072, 2048), _camera()).to_list() == [10, 20, 30, 40]


def test_old_4_3_frame_is_scaled_uniformly_about_the_centre():
    # 2048 x 1536 frame on a 3072 x 2048 camera: same horizontal field of view, scale 1.5
    box = rescale_box([1024, 768, 1124, 1000], (2048, 1536), _camera()).to_list()
    assert box[:2] == [1536.0, 1024.0]  # the centre stays the centre
    assert box[2] == 1536 + 100 * 1.5
    assert box[3] == 1024 + (1000 - 768) * 1.5  # 1372, where stretching gives 1333
    # x is the same as stretching each axis (bearing unchanged), y is not
    assert box[2] == pytest.approx(1124 * 3072 / 2048)
    assert box[3] != pytest.approx(1000 * 2048 / 1536)


@pytest.mark.parametrize("size", [(2048, 1536), (1600, 1200), (2560, 1920), (3072, 2048)])
def test_every_tile_of_every_frame_size_stays_inside_valid_boxes(size):
    # the sky crop keeps the top rows out, so no rescaled box goes above the image (y1 >= 0)
    from emberwatch.temporal_detection.data.figlib import tile_frame

    _, corners = tile_frame(np.zeros((1040, 1856, 3), dtype=np.uint8))
    for corner in corners:
        box = rescale_box(tile_box(corner, 224, (size[1], size[0])), size, _camera())
        assert box.x1 >= 0 and box.y1 >= 0


def test_alert_box_uses_the_original_frame_size():
    camera = load_cameras()["hp-n-mobo-c"]
    assert (camera.image_width, camera.image_height) == (3072, 2048)
    result = SimpleNamespace(
        camera_id=camera.camera_id, score=0.97, tile_scores=np.array([0.97, 0.1]), alert=True
    )
    corner = (408, 1020)  # (y, x) of a tile in the 1040 x 1856 frame, low in the image

    def alert(frame_size):
        return build_alert(
            result, camera, [corner, (0, 0)], 224, "seq", ["f.jpg"], "m3@0.1", 0.95,
            frame_size=frame_size,
        )  # fmt: skip

    same = alert(None)
    assert same.box == tile_box(corner, 224, (2048, 3072))
    old = alert((2048, 1536))
    expected = rescale_box(tile_box(corner, 224, (1536, 2048)), (2048, 1536), camera).to_list()
    assert old.box == pytest.approx(expected, abs=0.05)
    assert old.bearing_deg == pytest.approx(same.bearing_deg, abs=0.01)  # x unchanged
    assert old.elevation_deg < same.elevation_deg  # low rows sit lower in a 4:3 frame


def test_dated_calibration_turns_the_whittier_alert_to_the_fire():
    from backend.app.workers.inference_worker import camera_for_sequence
    from emberwatch.geolocation.calibrations import CALIBRATIONS_JSON

    cameras = load_cameras()
    sequence = "20170708_Whittier_syp-n-mobo-c"
    nominal = camera_for_sequence(cameras, "syp-n-mobo-c", sequence)
    assert nominal is cameras["syp-n-mobo-c"]  # no calibration asked: cameras.json unchanged
    calibrated = camera_for_sequence(cameras, "syp-n-mobo-c", sequence, CALIBRATIONS_JSON)
    assert (calibrated.heading_deg, calibrated.tilt_deg) == (22.43, -10.19)
    other = camera_for_sequence(cameras, "syp-n-mobo-c", "20190610_FIRE_syp-n", CALIBRATIONS_JSON)
    assert other is cameras["syp-n-mobo-c"]  # the entry is valid for its own sequence only
    assert camera_for_sequence(cameras, "nope", sequence, CALIBRATIONS_JSON) is None

    # Tile (y 204, x 816) of the 1040 x 1856 frame: the box of the Whittier alert,
    # [1350.6, 818.0, 1721.4, 1147.6] in the 3072 x 2048 frame; its bottom centre is column 1536.
    result = SimpleNamespace(
        camera_id="syp-n-mobo-c", score=0.9, tile_scores=np.array([0.9]), alert=True
    )

    def alert(camera):
        return build_alert(result, camera, [(204, 816)], 224, sequence, ["f.jpg"], "m@1", 0.7)

    before, after = alert(nominal), alert(calibrated)
    assert before.box == pytest.approx([1350.6, 818.0, 1721.4, 1147.6], abs=0.05)
    assert before.bearing_deg == pytest.approx(0.0, abs=0.01)  # due north, 10 km off
    assert after.bearing_deg == pytest.approx(22.43, abs=0.01)  # towards the fire
    assert after.elevation_deg < before.elevation_deg  # the camera looked down that day
