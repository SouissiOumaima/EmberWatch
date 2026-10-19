# Architecture

EmberWatch has two analytic branches sharing one platform: a minute-scale detection branch working
on camera sequences and a day-scale forecasting branch working on geospatial datacubes. They
communicate only through the data contract in [`contracts/`](../contracts/README.md).

## Modules

| Module | Purpose | Code |
|---|---|---|
| M1 Data pipeline | FIgLib sequences, box datasets and datacubes; event-level splits; replay streams | `temporal_detection/data/`, `frame_detection/data/`, `forecasting/data/`, `scripts/` |
| M2 Frame detector | YOLO smoke boxes with sliced (SAHI) inference | `src/emberwatch/frame_detection/` |
| M3 Spatio-temporal detector | Smoke probability per time step from the last N frames; alert rule | `src/emberwatch/temporal_detection/` |
| M4 False alarms | Taxonomy, hard-negative mining, operating-point curves | `src/emberwatch/frame_detection/false_alarms.py` |
| M5 Geolocation | Pixel to bearing, ray / DEM intersection, uncertainty, triangulation (Stage 2) | `src/emberwatch/geolocation/` |
| M6 Spread forecasting | Next-day fire probability map; calibration; danger maps (Stage 2) | `src/emberwatch/forecasting/` |
| M7 Platform | REST / WebSocket API, PostGIS storage, workers, operator dashboard | `backend/`, `frontend/` |

## Data flow

1. A camera (replayed from FIgLib) delivers one frame per minute; the worker keeps a rolling buffer
   of the last N frames (`backend/app/workers/inference_worker.py`).
2. M2 and M3 score the buffer tile by tile; scores are aggregated in time by the k-of-n rule
   (`temporal_detection/alert_rule.py`). The decision at time t uses only frames up to t.
3. When the rule fires, an `Alert` is created with box, evidence frames and confidence.
4. M5 converts the box to a bearing and a ground position: `geolocation.locate(box, camera)`.
5. The alert is stored, pushed on `/ws/alerts` and shown in the dashboard as `PENDING_CONFIRMATION`.
6. The operator confirms or dismisses (`POST /alerts/{id}/decision`); dismissals feed M4.
7. For confirmed or historical fires, M6 builds the datacube around the fire and publishes a
   `Forecast` (probability GeoTIFF), shown as a map layer with its date and model version.

## Interfaces

| ID | Producer → consumer | Definition | Frozen |
|---|---|---|---|
| I1 | temporal → frame | `contracts/figlib_splits.csv` (`sequence_id,fire_id,camera_id,split`) | end of week 2 |
| I2 | frame → temporal worker | `emberwatch.geolocation.locate(box: Box, camera: CameraMeta) -> Location` | end of week 2 |
| I3 | temporal → frontend | `contracts/openapi.yaml` (alerts REST + WebSocket) | end of week 2 |
| I4 | temporal → frame | M3 per-frame predictions on the FIgLib test split | week 6 |

Record formats (`Alert`, `Forecast`, `Location`, `Box`, `CameraMeta`) are implemented as pydantic
models in `src/emberwatch/common/contracts.py` and as JSON schemas in `contracts/`.

## Storage

PostgreSQL + PostGIS stores alerts (point geometry, SRID 4326), operator decisions (audit log) and
forecast metadata. Rasters stay on disk as GeoTIFF / COG and are referenced by path. Until the
database layer is wired, the API serves the examples from `contracts/examples/`.
