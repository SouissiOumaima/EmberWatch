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
        BUF --> M2[M2 Frame detector<br/>YOLO + SAHI]
        BUF --> M3[M3 Spatio-temporal model]
        M2 --> RULE[Alert rule<br/>k of n, hysteresis]
        M3 --> RULE
        RULE --> M5[M5 Geolocation<br/>bearing + DEM ray]
    end

    subgraph Forecasting["Forecasting branch (days)"]
        CUBE[Datacubes<br/>weather, terrain, fuel, fire] --> M6[M6 Spread model<br/>U-Net / ConvLSTM]
        M6 --> CAL[Calibration]
    end

    M5 --> API[FastAPI + PostGIS]
    CAL --> API
    API -- REST + WebSocket --> UI[React + Leaflet dashboard]
    UI -- confirm / dismiss --> API
    API -. dismissed alerts .-> M4[M4 False-alarm analysis]
```

Modules M1 to M7 and interfaces I1 to I4 are described in [docs/architecture.md](docs/architecture.md).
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
├── scripts/                dataset download scripts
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

## Branches

| Branch | Scope |
|---|---|
| `main` | Stable, demo-ready releases |
| `develop` | Integration branch, target of all pull requests |
| `feature/temporal-detection-backend` | FIgLib pipeline, spatio-temporal model (M3), alert rule, alerts API, worker, replay |
| `feature/frame-detection-geolocation` | Box datasets, YOLO + SAHI (M2), false alarms (M4), geolocation (M5), CI / Docker, ONNX export |
| `feature/spread-forecasting-frontend` | Datacubes, spread models (M6), calibration, Tunisia case study, forecasts API, dashboard |

Each branch owns its own folders (see [.github/CODEOWNERS](.github/CODEOWNERS)). Shared files
(`contracts/`, `src/emberwatch/common/`, `pyproject.toml`, `docker-compose.yml`,
`backend/app/main.py`) change only through a pull request reviewed by the whole team.
See [docs/contributing.md](docs/contributing.md).

## Team

| Member | Role | Branch |
|---|---|---|
| Member 1 (TBD) | Temporal detection and backend | `feature/temporal-detection-backend` |
| Member 2 (TBD) | Frame detection, geolocation and infrastructure | `feature/frame-detection-geolocation` |
| Member 3 (TBD) | Spread forecasting and frontend | `feature/spread-forecasting-frontend` |

## Datasets

FIgLib (HPWREN), D-Fire, HPWREN smoke boxes, Next Day Wildfire Spread, WildfireSpreadTS, Mesogeos
and Copernicus DEM. Download instructions in [data/README.md](data/README.md).
