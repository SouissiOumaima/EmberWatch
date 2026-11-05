# EmberWatch

Wildfire early-warning platform combining spatio-temporal smoke detection on tower-camera image
sequences, smoke geolocation, next-day fire spread forecasting and an operator dashboard with human
confirmation of every alert.

Computer Vision capstone project.

## Features

- **Spatio-temporal smoke detection**: decides from the evolution of the scene over several frames
  (FIgLib sequences), not from a single image, to detect early smoke while keeping false alarms low.
- **Frame-level detector**: YOLO baseline with sliced inference (SAHI) for small, distant plumes,
  plus a false-alarm taxonomy and hard-negative mining.
- **Geolocation**: pixel to bearing (pinhole model), ray / DEM intersection, WGS84 position with an
  uncertainty radius.
- **Spread forecasting**: next-day burned-area probability maps from geospatial datacubes (NDWS,
  WildfireSpreadTS), with calibrated probabilities.
- **Operator dashboard**: replayed camera streams, alert panel with confirm / dismiss, map with
  detection location and forecast layers.

## Architecture

```mermaid
flowchart LR
    subgraph Detection["Detection branch (minutes)"]
        CAM[Tower cameras<br/>FIgLib replay] --> BUF[Rolling frame buffer]
        BUF --> M3[M3 Spatio-temporal model]
        M3 --> RULE[Alert rule<br/>k of n, hysteresis]
        RULE --> M5[M5 Geolocation<br/>locate, bearing + DEM ray]
    end

    subgraph Frame["Frame detector (offline)"]
        BOX[D-Fire, HPWREN boxes] --> M2[M2 YOLO + SAHI]
        M2 --> M4[M4 False-alarm study]
    end

    subgraph Forecasting["Forecasting branch (days)"]
        CUBE[Datacubes<br/>weather, terrain, fuel, fire] --> M6[M6 Spread model<br/>U-Net / ConvLSTM]
        M6 --> CAL[Calibration]
    end

    M5 --> API[FastAPI + PostGIS]
    CAL --> API
    API -- REST + WebSocket --> UI[React + Leaflet dashboard]
    UI -- confirm / dismiss --> API
    M2 -. I4 baseline predictions .-> M3
```

M2 is trained on its own box datasets and evaluated on the FIgLib test split; its predictions are
the M3 baseline (I4). The only links between the three scopes are interfaces I1 to I6.

Modules M1 to M7 and interfaces I1 to I6 are described in [docs/architecture.md](docs/architecture.md).
Shared formats are defined in [contracts/](contracts/README.md).

## Repository structure

```
EmberWatch/
├── backend/app/            FastAPI app: alerts, forecasts, workers
├── configs/                YAML configs, one folder per module
├── contracts/              JSON schemas, OpenAPI, examples (shared interfaces)
├── data/                   datasets (git-ignored, see data/README.md)
├── docker/                 Dockerfiles
├── docs/                   architecture, contributing guide, model cards
├── frontend/               React + Vite + Leaflet dashboard
├── models/                 trained weights (git-ignored)
├── notebooks/              exploration notebooks, one folder per module
├── requirements/           pip requirements per scope
├── scripts/                dataset download scripts, one folder per scope
├── src/emberwatch/
│   ├── common/             data contract models, geodesy and config helpers
│   ├── temporal_detection/ FIgLib pipeline, spatio-temporal model, alert rule
│   ├── frame_detection/    box datasets, YOLO + SAHI, false alarms, ONNX export
│   ├── geolocation/        pixel to bearing, locate()
│   └── forecasting/        datacubes, baselines, spread models, calibration
└── tests/                  pytest suites, one folder per module
```

## Quick start

Requirements: Python 3.11+, Node.js 20+, Docker (optional).

```bash
git clone https://github.com/SouissiOumaima/EmberWatch.git
cd EmberWatch

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# install what your scope needs, plus the dev tools
pip install -r requirements/backend.txt -r requirements/dev.txt
pip install -r requirements/temporal_detection.txt   # or frame_detection / geolocation / forecasting
pip install -e .

ruff check .
pytest
```

Run the API (mock data from `contracts/examples/`):

```bash
uvicorn backend.app.main:app --reload --port 8000
# http://localhost:8000/health, http://localhost:8000/docs
```

Run the dashboard:

```bash
cd frontend
npm install
npm run dev                        # http://localhost:5173 (mock data by default)
```

Set `VITE_USE_MOCKS=false` in `frontend/.env` to call the API instead of the local mocks.

Full stack with Docker (PostGIS, API, dashboard):

```bash
cp .env.example .env
docker compose up --build
```

## Team & branches

| Member | Branch | Scope |
|---|---|---|
| 1 Hadil | `feature/temporal-detection-mlops` | FIgLib pipeline + splits (I1), spatio-temporal model M3 (baselines: same model on 1 frame, and YOLO + persistence from I4), alert rule + hysteresis, inference worker, replay, 10-camera test, repo / CI / Docker, ONNX + INT8 export |
| 2 Wiem | `feature/frame-detection-app` | Box datasets D-Fire + HPWREN, YOLO + SAHI (M2), persistence baseline and predictions (I4), false alarms M4 (taxonomy, hard negatives, -30% study), backend FastAPI + PostGIS, alerts API + WebSocket (I3), audit log, forecasts router, React + Leaflet dashboard |
| 3 Oumaima | `feature/geo-forecasting` | Camera metadata (I5), geolocation M5 (`locate()` = I2, pixel to bearing, ray / DEM, uncertainty), datacubes NDWS + WildfireSpreadTS, spread models M6 (persistence, LR, U-Net, ConvLSTM, calibration), forecasts (I6), Tunisia case study |

Roles follow the team plan ("Répartition des tâches", 19 October 2026).

`main` holds stable, demo-ready releases and `develop` is the integration branch, target of all
pull requests. Each feature branch owns its own folders (see [.github/CODEOWNERS](.github/CODEOWNERS)).
Shared files (`contracts/`, `src/emberwatch/common/`, `pyproject.toml`, `requirements/base.txt`,
`docker-compose.yml`, `backend/app/main.py`, `README.md`, `docs/`) change only through a pull
request reviewed by the whole team. See [docs/contributing.md](docs/contributing.md).

| Interface | From → to | Frozen |
|---|---|---|
| I1 `contracts/figlib_splits.csv` | 1 → 2 | end of week 2 |
| I2 `emberwatch.geolocation.locate(box, camera) -> Location` | 3 → 1 | signature week 2, stub until week 6 |
| I3 `contracts/openapi.yaml` alerts REST + WebSocket | 2 → 1 and frontend | end of week 2, frontend uses mocks |
| I4 YOLO + persistence predictions (format `contracts/m3_predictions.example.csv`) and weights | 2 → 1 | week 4 |
| I5 camera metadata (`contracts/examples/camera.json`) | 3 → 1 and 2 | end of week 2 |
| I6 forecasts (`contracts/examples/forecast.json` + GeoTIFF) | 3 → 2 | format week 2, real week 6 |

## Datasets

FIgLib (HPWREN), D-Fire, HPWREN smoke boxes, Next Day Wildfire Spread, WildfireSpreadTS, Mesogeos
and Copernicus DEM. Download instructions in [data/README.md](data/README.md).
