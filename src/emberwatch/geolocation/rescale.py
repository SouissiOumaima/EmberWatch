"""Express a box taken on a (possibly cropped, possibly smaller) frame in camera pixels."""

from __future__ import annotations

from collections.abc import Sequence

from emberwatch.common.contracts import Box, CameraMeta


def rescale_box(
    box: Box | Sequence[float],
    frame_size: tuple[int, int],
    camera: CameraMeta,
    crop_offset: tuple[int, int] = (0, 0),
) -> Box:
    """Return `box` in the pixels of `camera.image_width` x `camera.image_height`.

    `box` is `[x1, y1, x2, y2]` in the pixels of the frame the detector saw.
    `frame_size` is the (width, height) of the original frame, before any crop.
    `crop_offset` is the (left, top) number of pixels removed by preprocessing, in original
    pixels (FIgLib frames lose 352 sky rows: 1856 x 1392 -> 1856 x 1040, so (0, 352)).

    The crop offset is added back first, then one uniform scale `camera.image_width /
    frame_width` is applied about the image centre. The scale is never split per axis: pixels
    are square and the horizontal field of view is the same for every frame size of a camera,
    so the vertical field of view follows from the aspect ratio of the frame. Scaling the
    axes separately would stretch the rows of a 4:3 frame onto a 3:2 sensor and bias the
    elevation, hence the distance to the fire.
    """
    x1, y1, x2, y2 = (box.x1, box.y1, box.x2, box.y2) if isinstance(box, Box) else box
    width, height = frame_size
    left, top = crop_offset
    scale = camera.image_width / width
    cx, cy = width / 2, height / 2
    return Box(
        x1=camera.image_width / 2 + (x1 + left - cx) * scale,
        y1=camera.image_height / 2 + (y1 + top - cy) * scale,
        x2=camera.image_width / 2 + (x2 + left - cx) * scale,
        y2=camera.image_height / 2 + (y2 + top - cy) * scale,
    )
