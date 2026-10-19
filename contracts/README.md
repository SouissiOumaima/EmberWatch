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

| ID | Producer → consumer | Artifact | Description |
|---|---|---|---|
| I1 | temporal → frame | `figlib_splits.csv` | FIgLib split by fire event, columns `sequence_id,fire_id,camera_id,split` (`train`, `val`, `test`). Format example: `figlib_splits.example.csv` |
| I2 | frame → temporal worker | `emberwatch.geolocation.locate(box, camera) -> Location` | Converts a smoke box into a WGS84 location with uncertainty |
| I3 | temporal → frontend | `openapi.yaml` | Alerts REST endpoints and the `/ws/alerts` WebSocket (forecast endpoints included) |
| I4 | temporal → frame (week 6) | M3 predictions file | Per-frame M3 scores on the FIgLib test split, used for the false-alarm analysis (M4) |

## Files

- `alert.schema.json`, `forecast.schema.json`: JSON schemas (draft 2020-12), authoritative.
- `openapi.yaml`: REST API description.
- `examples/alert.json`, `examples/forecast.json`: reference records, also served by the mock API.
- `figlib_splits.example.csv`: I1 format with placeholder rows.
