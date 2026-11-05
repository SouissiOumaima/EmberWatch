# Architecture

EmberWatch has two analytic branches sharing one platform: a minute-scale detection branch working
on camera sequences and a day-scale forecasting branch working on geospatial datacubes. The work is
split between three members (team split v2) so that each one owns a vertical slice and depends on
the others only through four interfaces defined in [`contracts/`](../contracts/README.md).

## Team split (v2)

| Member | Branch | Modules | Owned folders |
|---|---|---|---|
| 1 | `feature/temporal-detection-backend` | M1 (FIgLib), M3, alert rule, M7 backend (alerts, PostGIS, worker, replay) | `src/emberwatch/temporal_detection/`, `backend/app/alerts/`, `backend/app/workers/`, `backend/app/db.py`, `backend/app/config.py`, `configs/temporal_detection/`, `notebooks/temporal_detection/`, `tests/temporal_detection/`, `scripts/temporal_detection/` |
| 2 | `feature/frame-detection-geolocation` | M1 (box datasets), M2, M4, M5, repo / CI / Docker, ONNX + INT8 export | `src/emberwatch/frame_detection/`, `src/emberwatch/geolocation/`, `configs/frame_detection/`, `notebooks/frame_detection/`, `tests/frame_detection/`, `tests/geolocation/`, `scripts/frame_detection/`, `.github/`, `docker/` |
| 3 | `feature/spread-forecasting-frontend` | M1 (datacubes), M6, Tunisia case study, forecasts router, M7 dashboard | `src/emberwatch/forecasting/`, `backend/app/forecasts/`, `frontend/`, `configs/forecasting/`, `notebooks/forecasting/`, `tests/forecasting/`, `scripts/forecasting/` |

Each member also owns `requirements/<scope>.txt`. Shared files (`contracts/`,
`src/emberwatch/common/`, `pyproject.toml`, `requirements/base.txt`, `requirements/dev.txt`,
`docker-compose.yml`, `backend/app/main.py`, `README.md`, `docs/`) are changed only through a pull
request reviewed by the whole team. Ownership is enforced by `.github/CODEOWNERS`.

Rules that keep the coupling low:

- M3 never imports from `frame_detection` (checked by `tests/temporal_detection/test_independence.py`).
  Its baseline is the same model on a single frame, not YOLO.
- M2 is trained on its own data (D-Fire, HPWREN boxes); it only reads the FIgLib split file (I1)
  for evaluation.
- Geolocation is a plain Python function (I2) called by member 1's worker.
- Forecasts (model, GeoTIFF, endpoint, map layer) stay entirely inside member 3's scope.
- `backend/app/main.py` registers both routers once; afterwards each member edits only their own
  router package.

## Modules

| Module | Purpose | Code | Owner |
|---|---|---|---|
| M1 Data pipeline | FIgLib sequences and splits, box datasets, datacubes; replay streams | `temporal_detection/data/`, `frame_detection/data/`, `forecasting/data/`, `scripts/<scope>/` | 1, 2, 3 |
| M2 Frame detector | YOLO smoke boxes with sliced (SAHI) inference | `src/emberwatch/frame_detection/` | 2 |
| M3 Spatio-temporal detector | Smoke probability per time step from the last N frames; alert rule with hysteresis | `src/emberwatch/temporal_detection/` | 1 |
| M4 False alarms | Taxonomy, hard-negative mining, operating-point curves, -30% study against M3 (I4) | `src/emberwatch/frame_detection/false_alarms.py` | 2 |
| M5 Geolocation | Pixel to bearing, ray / DEM intersection, uncertainty, triangulation (Stage 2) | `src/emberwatch/geolocation/` | 2 |
| M6 Spread forecasting | Next-day fire probability map; calibration; Tunisia case study | `src/emberwatch/forecasting/` | 3 |
| M7 Platform | REST / WebSocket API, PostGIS storage, workers (1); forecasts router and dashboard (3) | `backend/`, `frontend/` | 1, 3 |

## Data flow

1. A camera (replayed from FIgLib) delivers one frame per minute; the worker keeps a rolling buffer
   of the last N frames (`backend/app/workers/inference_worker.py`).
2. M3 scores the buffer tile by tile; scores are aggregated in time by the k-of-n rule with
   hysteresis (`temporal_detection/alert_rule.py`). The decision at time t uses only frames up to t.
3. When the rule fires, an `Alert` is created with box, evidence frames and confidence.
4. The worker calls M5 to convert the box to a bearing and a ground position:
   `geolocation.locate(box, camera)` (I2).
5. The alert is stored, pushed on `/ws/alerts` and shown in the dashboard as `PENDING_CONFIRMATION`
   (I3).
6. The operator confirms or dismisses (`POST /alerts/{id}/decision`).
7. For confirmed or historical fires, M6 builds the datacube around the fire and publishes a
   `Forecast` (probability GeoTIFF), shown as a map layer with its date and model version.

Offline, M2 is evaluated on the FIgLib test split (I1) and M4 compares false alarms per camera-day
of M2 + hard negatives against the M3 predictions file (I4) at equal recall.

## Interfaces

| ID | Producer → consumer | Definition | Frozen | Until then |
|---|---|---|---|---|
| I1 | 1 → 2 | `contracts/figlib_splits.csv` (`sequence_id,fire_id,camera_id,split`) | end of week 2 | example CSV gives the format |
| I2 | 2 → 1 | `emberwatch.geolocation.locate(box: Box, camera: CameraMeta) -> Location` | signature week 2, final week 6 | stub returning the camera position with a large uncertainty |
| I3 | 1 → 3 | `contracts/openapi.yaml` (alerts REST + WebSocket) | end of week 2 | frontend runs on mock JSON |
| I4 | 1 → 2 | M3 per-frame predictions on the FIgLib test split (`contracts/m3_predictions.example.csv`) | week 6 | example CSV gives the format |

Record formats (`Alert`, `Forecast`, `Location`, `Box`, `CameraMeta`) are implemented as pydantic
models in `src/emberwatch/common/contracts.py` and as JSON schemas in `contracts/`.

## Storage

PostgreSQL + PostGIS stores alerts (point geometry, SRID 4326), operator decisions (audit log) and
forecast metadata. Rasters stay on disk as GeoTIFF / COG and are referenced by path. Until the
database layer is wired, the API serves the examples from `contracts/examples/`.
