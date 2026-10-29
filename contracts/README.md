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

These four interfaces are the only dependencies between the three members. Everything else
(including the forecast model, rasters, endpoint and map layer) stays inside one scope.

| ID | Interface | Producer → consumer | Frozen | Until then (mock) |
|---|---|---|---|---|
| I1 | `figlib_splits.csv` | temporal (1) → frame (2) | end of week 2 | nothing to wait for: `figlib_splits.example.csv` gives the format |
| I2 | `emberwatch.geolocation.locate(box, camera) -> Location` | frame (2) → temporal worker (1) | signature week 2, implementation week 6 | stub returning the camera position with a large uncertainty |
| I3 | `openapi.yaml` (alerts REST + `/ws/alerts`) | temporal (1) → frontend (3) | end of week 2 | frontend runs on `frontend/src/mocks/alerts.json` |
| I4 | `m3_predictions.csv` (M3 scores on the FIgLib test split) | temporal (1) → frame (2) | week 6 | `m3_predictions.example.csv`; M4 comparison done in week 6 |

### I1: FIgLib splits

One row per sequence, split by fire event so that no fire appears in two splits.
Columns `sequence_id,fire_id,camera_id,split`, with `split` in `train`, `val`, `test`.
Member 2 only reads it to evaluate M2 on the FIgLib test split.

### I2: `locate()`

Plain Python function, no service in between. Input: a `Box` (`[x1, y1, x2, y2]` in original
pixels) and a `CameraMeta` (`examples/camera.json`). Output: a `Location` in WGS84 with
`uncertainty_m` and `method` (`examples/location.json`). Only the body changes after week 2.

### I3: alerts API

`openapi.yaml` describes `GET /alerts`, `GET /alerts/{alert_id}`, `POST /alerts/{alert_id}/decision`
and the `/ws/alerts` WebSocket. Each message and response body is an `Alert`
(`alert.schema.json`, `examples/alert.json`).

### I4: M3 predictions

One row per frame of the FIgLib test split:

| Column | Description |
|---|---|
| `schema_version`, `model_version` | Contract and M3 versions |
| `sequence_id`, `fire_id`, `camera_id` | Same IDs as I1 |
| `timestamp` | Frame time, UTC ISO-8601 |
| `offset_s` | Seconds from ignition (negative before ignition) |
| `label` | Ground truth, 1 if smoke is visible |
| `score` | M3 smoke probability in [0, 1], using only frames up to `timestamp` |

Member 2 uses it to compare false alarms per camera-day of M2 + M4 against M3 at equal recall.

## Files

- `alert.schema.json`, `forecast.schema.json`: JSON schemas (draft 2020-12), authoritative.
- `openapi.yaml`: alerts REST API (I3).
- `examples/alert.json`, `examples/forecast.json`: reference records, also served by the mock API.
- `examples/camera.json`, `examples/location.json`: I2 input and output.
- `figlib_splits.example.csv`: I1 format with placeholder rows.
- `m3_predictions.example.csv`: I4 format with placeholder rows.

`forecast.schema.json` is owned in practice by the forecasting scope; it lives here because the
`Forecast` record is part of the shared data contract.
