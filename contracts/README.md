# Contracts

This folder holds the interfaces shared between the three work streams. It is frozen as v1 at the
end of week 2. Any change requires a pull request to `develop` reviewed by the whole team and a
`schema_version` bump when a record format changes.

## Conventions (data contract v1.0)

| Element | Convention |
|---|---|
| Time | UTC ISO-8601 for camera frames (`2024-07-18T16:24:10Z`); `YYYY-MM-DD` for daily forecasts |
| Coordinates | WGS84 `(lat, lon)` for points; rasters carry CRS and geotransform (GeoTIFF / COG) |
| Boxes | `[x1, y1, x2, y2]` in original frame pixels |
| IDs | `camera_id`, `sequence_id`, `alert_id` (UUID), `fire_event_id`, `forecast_id` (UUID) |
| Versioning | `schema_version` and model version(s) in every record |

The Python implementation of these records lives in `src/emberwatch/common/contracts.py`.
`tests/test_contracts.py` checks that the examples validate against both the pydantic models and
the JSON schemas.

## Interfaces

These six interfaces are the only dependencies between the three members (team plan: 1 = Hadil,
temporal detection; 2 = Wiem, frame detection, API and frontend; 3 = Oumaima, geolocation and
forecasting). Everything else stays inside one scope.

| ID | Interface | Producer → consumer | Frozen | Until then (mock) |
|---|---|---|---|---|
| I1 | `figlib_splits.csv` (FIgLib train / val / test split) | 1 Hadil → 2 Wiem | end of week 2 | `figlib_splits.example.csv` |
| I2 | `emberwatch.geolocation.locate(box: Box, camera: CameraMeta) -> Location` | 3 Oumaima → 1 Hadil (worker) | signature frozen week 2, implementation week 6 | none: implemented (camera position with a large uncertainty when the ray misses the terrain) |
| I3 | `openapi.yaml` (alerts REST + `/ws/alerts`) | 2 Wiem → 1 Hadil (worker) and frontend | end of week 2 | worker writes its alerts as JSON; frontend runs on `frontend/src/mocks/alerts.json` |
| I4 | `frame_predictions.csv` (YOLO + persistence scores on the FIgLib test split) and detector weights | 2 Wiem → 1 Hadil | week 4 | `m3_predictions.example.csv` gives the format; M3 is first compared to its own single-frame baseline |
| I5 | camera metadata (`CameraMeta`, `src/emberwatch/geolocation/cameras.json`) | 3 Oumaima → 1 Hadil and 2 Wiem | end of week 2 | none: real values, one entry per FIgLib `camera_id` |
| I6 | forecasts (`Forecast` JSON + probability GeoTIFF) | 3 Oumaima → 2 Wiem (router and map) | format week 2, real forecasts week 6 | `examples/forecast.json` and `frontend/src/mocks/forecasts.json` |

### I1: FIgLib splits

One row per sequence, columns `sequence_id,fire_id,camera_id,split`, with `split` in `train`,
`val`, `test`. FIgLib files the same fire under several names (other cameras, `-c` / `-m`
versions, `Jimfire-0921` / `Jimfire-1101`, generic `FIRE`), so sequences are grouped before
splitting: at most 1 day apart whatever the name, same fire name within 7 days, or same camera
viewpoint within 3 days. A group never spans two splits.

A viewpoint is a site and a direction under the current HPWREN site code, as in the I5
`viewpoint` field (`sp` → `stgo`, `ml` → `mp`, `lo` → `mlo`). Some viewpoints are held out for
test only, to measure generalisation to unseen cameras: this subset is listed in
`docs/figlib_splits_report.md` and returned by `unseen_viewpoints()`
(`emberwatch.temporal_detection.data.figlib`). Monochrome, night and empty sequences are left
out. Built by `scripts/temporal_detection/make_figlib_splits.py`, which also writes the
no-leakage report. Member 2 only reads it to evaluate M2 on the test split.

### I2: `locate()`

Plain Python function, no service in between. Input: a `Box` (`[x1, y1, x2, y2]`) and a
`CameraMeta` (`examples/camera.json`). Output: a `Location` in WGS84 with `uncertainty_m` and
`method` (`examples/location.json`). The signature is frozen;
`tests/geolocation/test_locate.py` fails if it changes.

`locate()` casts a ray from the camera through the bottom-centre of the box (the base of the
plume) and intersects it with the Copernicus GLO-30 DEM (`data/raw/dem`, or the folder in
`$EMBERWATCH_DEM_DIR`; downloaded by `scripts/geolocation/download_dem.py`), up to 40 km, and
returns `method` `DEM_RAY`. When the ray does not hit terrain (above the horizon, outside the
DEM, no DEM tile) or the heading of the camera is unknown, it returns the camera position with
`method` `CAMERA_POSITION` and `uncertainty_m` of 10 km, doubled when `camera.orientation_uncertain`
is true.

- The box must be in `camera.image_width` x `camera.image_height` pixels. Callers must pass the
  box through `emberwatch.geolocation.rescale_box(box, frame_size, camera, crop_offset)` before
  `locate()`, with `frame_size` the (width, height) of the original frame before any crop and
  `crop_offset` the (left, top) pixels removed by preprocessing, in original pixels (FIgLib
  frames lose 352 sky rows: 1856 x 1392 -> 1856 x 1040, so `crop_offset=(0, 352)`). The crop
  offset is added back first, then one uniform scale `camera.image_width / frame_width` is
  applied about the image centre (sizes are in `quality.image_sizes` of `cameras.json`; for
  example `pi-w-mobo-c` 2020 frames are 2048 x 1536). The horizontal field of view is the same
  for all sizes and pixels are square, so the axes are never scaled separately: that would
  distort the elevation.
  If preprocessing resized frames without keeping their proportions (for example FIgLib frames
  resized to 1856 x 1392 from 3072 x 2048 originals), callers must first undo that resize axis
  by axis back to the original frame size (with the removed sky rows restored, in original
  pixels), and only then call `rescale_box` with the original frame size and no `crop_offset`.
  Example, `hp-n` (3072 x 2048 original): `y2` is 1447.7 after undoing the resize per axis, and
  1500.7 if the distorted frame is passed directly, about 1.8 degrees of elevation.
- `uncertainty_m` is the spread of five rays (the central ray, the left and right edges of the
  box, and the central elevation +/- 0.5 degree), measured from the central hit, with a 30 m floor.
  For flagged cameras the left and right rays are widened by `bearing_uncertainty_deg` of
  `cameras.json`.
- On five FIgLib sequences with a known fire location, the error was 2.8 to 3.1 km on the two
  fires seen from `hp-n` and 11 to 27 km on the three Valley Fire views (median 11.2 km),
  where the plume base is hidden behind a ridge. The bottom-centre anchor was chosen after
  looking at these sequences, so the figures are indicative only.

`pixel_to_bearing` and `pixel_to_elevation` in `emberwatch.geolocation` give the viewing angles
of a pixel from the `CameraMeta` values.

### I3: alerts API

`openapi.yaml` describes `GET /alerts`, `GET /alerts/{alert_id}`, `POST /alerts/{alert_id}/decision`
and the `/ws/alerts` WebSocket. Each message and response body is an `Alert`
(`alert.schema.json`, `examples/alert.json`). Alerts are created by member 1's worker.

### I4: per-frame predictions

One row per frame of the FIgLib test split. The same format is used for the YOLO + persistence
baseline (I4, member 2 to member 1) and for the M3 predictions that member 1 shares in week 6 for
the false-alarm comparison (M4); `model_version` tells them apart.

| Column | Description |
|---|---|
| `schema_version`, `model_version` | Contract and model versions |
| `sequence_id`, `fire_id`, `camera_id` | Same IDs as I1 |
| `timestamp` | Frame time, UTC ISO-8601 |
| `offset_s` | Seconds from the first frame with visible smoke (negative before) |
| `label` | Ground truth, 1 if `offset_s >= 0` |
| `score` | Smoke probability in [0, 1], using only frames up to `timestamp` |

### I5: camera metadata

One `CameraMeta` per camera: position, height, heading, fields of view, image size and tilt.
`camera_id` is the FIgLib camera name (e.g. `rm-n-mobo-c`), the one the worker reads from the
sequence name, so that alerts and cameras match on the map.

`src/emberwatch/geolocation/cameras.json` has one entry per `camera_id` of `figlib_splits.csv`,
under `cameras`. Values come from HPWREN's published site list and calibration, and each entry
validates as a `CameraMeta`. Two optional fields were added to the record:

| Field | Description |
|---|---|
| `viewpoint` | Site and direction, under the current HPWREN site code (e.g. `lp-s`, `mlo-s`). Ids of one viewpoint are separate entries with the same position and orientation |
| `orientation_uncertain` | `true` when the heading cannot be trusted, default `false` |

The `quality` map has the same keys and records where each entry comes from, the image sizes seen
over time and, for flagged cameras, `note` and `bearing_uncertainty_deg`. Frame size changed for
some cameras, so use the size of the frame being processed, not `image_width` / `image_height`.

### I6: forecasts

`Forecast` records (`forecast.schema.json`, `examples/forecast.json`) and their probability
GeoTIFF, produced by member 3 and served by member 2's forecasts router.

## Files

- `alert.schema.json`, `forecast.schema.json`: JSON schemas (draft 2020-12), authoritative.
- `openapi.yaml`: alerts REST API (I3).
- `examples/alert.json`, `examples/forecast.json`: reference records, also served by the mock API.
- `examples/camera.json`, `examples/location.json`: I2 input and output.
- `../src/emberwatch/geolocation/cameras.json`: I5, real camera metadata.
- `figlib_splits.example.csv`: I1 format with placeholder rows.
- `m3_predictions.example.csv`: per-frame predictions format (I4) with placeholder rows.

`forecast.schema.json` is owned in practice by member 3 (forecasting); it lives here because the
`Forecast` record is part of the shared data contract.
