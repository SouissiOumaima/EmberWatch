# Architecture

EmberWatch has two analytic branches sharing one platform: a minute-scale detection branch working
on camera sequences and a day-scale forecasting branch working on geospatial datacubes. The work is
split between three members so that each one owns a vertical slice and depends on
the others only through six interfaces defined in [`contracts/`](../contracts/README.md).

## Team split

The split follows the team plan ("Répartition des tâches", PDF of 19 October 2026). Each member owns
a complete data chain, one deep-learning model to defend and one link of the end-to-end demo.

| Member | Branch | Modules | Owned folders |
|---|---|---|---|
| 1 Hadil | `feature/temporal-detection-mlops` | M1 (FIgLib), M3, alert rule, inference worker and replay, repo / CI / Docker, ONNX + INT8 export | `src/emberwatch/temporal_detection/`, `backend/app/workers/`, `configs/temporal_detection/`, `notebooks/temporal_detection/`, `tests/temporal_detection/`, `scripts/temporal_detection/`, `.github/`, `docker/` |
| 2 Wiem | `feature/frame-detection-app` | M1 (box datasets), M2, M4, M7 platform: backend FastAPI + PostGIS, alerts API + WebSocket, audit log, forecasts router, React + Leaflet dashboard | `src/emberwatch/frame_detection/`, `backend/app/alerts/`, `backend/app/forecasts/`, `backend/app/db.py`, `backend/app/config.py`, `frontend/`, `configs/frame_detection/`, `notebooks/frame_detection/`, `tests/frame_detection/`, `scripts/frame_detection/` |
| 3 Oumaima | `feature/geo-forecasting` | M1 (datacubes), M5 geolocation and camera metadata, M6, Tunisia case study | `src/emberwatch/geolocation/`, `src/emberwatch/forecasting/`, `configs/forecasting/`, `notebooks/forecasting/`, `tests/geolocation/`, `tests/forecasting/`, `scripts/forecasting/` |

Each member also owns `requirements/<scope>.txt`. Shared files (`contracts/`,
`src/emberwatch/common/`, `pyproject.toml`, `requirements/base.txt`, `requirements/dev.txt`,
`docker-compose.yml`, `backend/app/main.py`, `README.md`, `docs/`) are changed only through a pull
request reviewed by the whole team. Ownership is enforced by `.github/CODEOWNERS`.

Rules that keep the coupling low:

- M3 never imports from `frame_detection` (checked by `tests/temporal_detection/test_independence.py`).
  It has two baselines: the same model on a single frame (ablation), and the YOLO + persistence
  baseline required by the specification, read from the I4 predictions file, not imported.
- M2 is trained on its own data (D-Fire, HPWREN boxes); it only reads the FIgLib split file (I1)
  for evaluation.
- Geolocation is a plain Python function (I2), owned by member 3 and called by member 1's worker.
- Forecasts (model, GeoTIFF) are member 3's; the forecasts router and the map layer are member 2's,
  fed by I6.
- `backend/app/main.py` registers both routers once; afterwards each member edits only their own
  package.

## Modules

| Module | Purpose | Code | Owner |
|---|---|---|---|
| M1 Data pipeline | FIgLib sequences and splits, box datasets, datacubes; replay streams | `temporal_detection/data/`, `frame_detection/data/`, `forecasting/data/`, `scripts/<scope>/` | 1, 2, 3 |
| M2 Frame detector | YOLO smoke boxes with sliced (SAHI) inference | `src/emberwatch/frame_detection/` | 2 |
| M3 Spatio-temporal detector | Smoke probability per time step from the last N frames; alert rule with hysteresis | `src/emberwatch/temporal_detection/` | 1 |
| M4 False alarms | Taxonomy, hard-negative mining, -30% false alarms per camera-day at equal recall, comparison with M3 predictions | `src/emberwatch/frame_detection/false_alarms.py` | 2 |
| M5 Geolocation | Camera metadata, pixel to bearing, ray / DEM intersection, uncertainty, triangulation (Stage 2) | `src/emberwatch/geolocation/` | 3 |
| M6 Spread forecasting | Next-day fire probability map; calibration; Tunisia case study | `src/emberwatch/forecasting/` | 3 |
| M7 Platform | REST / WebSocket API, PostGIS storage, audit log, forecasts router and dashboard (2); inference worker and replay (1) | `backend/`, `frontend/` | 1, 2 |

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
of M2 + hard negatives against the frame baseline at equal recall, and compares with the M3
predictions shared in week 6 (same format as I4).

## Interfaces

| ID | Producer → consumer | Definition | Frozen | Until then |
|---|---|---|---|---|
| I1 | 1 → 2 | `contracts/figlib_splits.csv` (`sequence_id,fire_id,camera_id,split`) | end of week 2 | example CSV gives the format |
| I2 | 3 → 1 | `emberwatch.geolocation.locate(box: Box, camera: CameraMeta) -> Location` | signature week 2, final week 6 | stub returning the camera position with a large uncertainty |
| I3 | 2 → 1 and frontend | `contracts/openapi.yaml` (alerts REST + WebSocket) | end of week 2 | worker writes JSON, frontend runs on mock JSON |
| I4 | 2 → 1 | YOLO + persistence per-frame predictions on the FIgLib test split, detector weights | week 4 | `contracts/m3_predictions.example.csv` gives the format |
| I5 | 3 → 1 and 2 | camera metadata (`CameraMeta`) | end of week 2 | `contracts/examples/camera.json` |
| I6 | 3 → 2 | forecasts (`Forecast` JSON + GeoTIFF) | format week 2, real week 6 | `contracts/examples/forecast.json` |

Record formats (`Alert`, `Forecast`, `Location`, `Box`, `CameraMeta`) are implemented as pydantic
models in `src/emberwatch/common/contracts.py` and as JSON schemas in `contracts/`.

## Storage

PostgreSQL + PostGIS stores alerts (point geometry, SRID 4326), operator decisions (audit log) and
forecast metadata. Rasters stay on disk as GeoTIFF / COG and are referenced by path. Until the
database layer is wired, the API serves the examples from `contracts/examples/`.
