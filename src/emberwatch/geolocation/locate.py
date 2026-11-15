"""Interface I2: smoke box to WGS84 location."""

from __future__ import annotations

from emberwatch.common.contracts import Box, CameraMeta, Location, LocationMethod

# Placeholder uncertainty until the DEM ray intersection is implemented.
FALLBACK_UNCERTAINTY_M = 10_000.0
# Applied when the heading of the camera cannot be trusted (`orientation_uncertain`).
ORIENTATION_UNCERTAINTY_FACTOR = 2.0


def locate(box: Box, camera: CameraMeta) -> Location:
    """Estimate the ground position of the plume base in `box` seen from `camera`.

    Temporary implementation: returns the camera position with a large uncertainty.
    The signature is frozen (I2); only the body will change.
    """
    uncertainty_m = FALLBACK_UNCERTAINTY_M
    if camera.orientation_uncertain:
        uncertainty_m *= ORIENTATION_UNCERTAINTY_FACTOR
    return Location(
        lat=camera.lat,
        lon=camera.lon,
        uncertainty_m=uncertainty_m,
        method=LocationMethod.CAMERA_POSITION,
    )


def intersect_ray_with_dem(
    camera: CameraMeta, bearing_deg: float, elevation_deg: float, dem_path: str
) -> Location:
    """March along the viewing ray and return its first intersection with the DEM surface."""
    raise NotImplementedError
