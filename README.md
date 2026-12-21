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

## Temporal detection (M3) and the replay worker

Member 1's part: from a FIgLib sequence to an alert on the dashboard. Details:
[model card](docs/model_cards/m3_temporal_detector.md),
[report chapter](docs/rapport/m3_detection_temporelle.md),
[FIgLib dataset card](docs/dataset_cards/figlib_m1.md),
[integration guide](docs/integration.md).

**Models.** A ResNet-34 tile encoder scores the 45 tiles (224 px) of each 1040 × 1856 frame; the
baseline takes the best tile, M3 adds an LSTM per tile over the last 5 frames and a transformer
across the tiles. An alert rule with hysteresis, calibrated on validation, turns the frame scores
into alerts. The demo uses the baseline encoder in ONNX FP32 with the best-F1 calibrated rule
(2 of 4 frames, on 0.75, re-armed below 0.55), because M3 does not beat it on test.

**Results on the FIgLib test split** (74 sequences of fires not seen in training, 32 of them from cameras not seen in training):

| Model, rule | Detected | Sequence F1 | False alarms / camera-day | Mean / median delay |
|---|---|---|---|---|
| Baseline, 2 of 3 at 0.70 | 67 / 74 | 0.893 | 7.8 | 8.1 / 5.0 min |
| **Baseline, calibrated rule (demo)** | 67 / 74 | 0.893 | 5.5 | 8.1 / 5.0 min |
| M3 (5 frames), 2 of 3 at 0.95 | 67 / 74 | 0.876 | 8.3 | 8.1 / 5.0 min |

Specification: sequence F1 ≥ 0.80 met; mean delay ≤ 5 min **not met** (8.1 min; half of the
detected fires within 5 min). 10 cameras replayed at twice the real load on a laptop CPU: decision
≤ 8.5 s after a frame, alert card painted in the browser 0.1 to 0.3 s later (limits 10 s and 10 s).

**Files needed in `models/`** (not in Git): `baseline_best.pt` (Kaggle dataset
`ljhadil/emberwatch-baseline-v1`, `baseline/best.pt`), `alert_rules.json`
(`python -m emberwatch.temporal_detection.calibrate_alert_rule`) and `onnx/`
(`python -m emberwatch.temporal_detection.export_onnx`). Preprocessed frames in
`data/interim/figlib_1040x1856/` (Kaggle `ljhadil/figlib-1040x1856-part1` and `-part2`).

**Replay 10 test cameras into the API and the dashboard** (API and dashboard started as in Quick
start; on Windows use `127.0.0.1`, `localhost` adds about 2 s per request):

```bash
python -m backend.app.workers.inference_worker \
    --frames-root data/interim/figlib_1040x1856 \
    --encoder models/baseline_best.pt --alert-rule models/alert_rules.json --onnx models/onnx \
    --cameras 10 --speed 2 --api-url http://127.0.0.1:8000 --dated-calibrations
```

`--speed 2` replays at twice real time, `--dry-run alerts.jsonl` writes the alerts to a file
instead of the API, `--m3 models/m3_t5_best.pt` switches M3 on, `--dated-calibrations` applies the
camera aim of the day where member 3 measured it (Whittier 2017). With Docker, the `worker`
service of `docker-compose.yml` runs the same configuration (`docker compose --profile demo up`).
The worker checks every frame (missing, dark, uniform, gap, camera moved), signals a degraded
camera instead of scoring it, and writes a report with the decision delays.

## Geolocation (M5) and spread forecasting (M6)

Member 3's part. Details: [M5 chapter](docs/rapport/m5_geolocalisation.md),
[M6 chapter](docs/rapport/m6_prevision.md), [Tunisia case study](docs/rapport/etude_de_cas.md),
interfaces I2, I5 and I6 in [contracts/README.md](contracts/README.md), forecasting data in
[data/README.md](data/README.md).

**Geolocation (M5).** `emberwatch.geolocation.locate(box, camera)` (I2) turns the smoke box of a
camera image into a WGS84 position with an uncertainty radius: pixel to bearing and elevation
(pinhole model, camera metadata in `cameras.json` = I5), then a ray cast on the Copernicus GLO-30
DEM up to 40 km (method `DEM_RAY`). With no DEM tile, or when the ray hits nothing, it returns the
camera position with 10 km of uncertainty (`CAMERA_POSITION`). `camera_calibrations.json` lists the
dated heading and tilt of the sequences whose camera aim differs from `cameras.json` (Whittier 2017
so far); `calibrations.calibrated_camera` applies it, `locate()` itself does not read it.

```bash
python scripts/geolocation/download_dem.py --dry-run   # list the 22 tiles and their sizes
python scripts/geolocation/download_dem.py             # into data/raw/dem, 650 MiB (683 MB)
export EMBERWATCH_DEM_DIR=/path/to/dem                 # optional, another DEM folder
python scripts/geolocation/known_fires.py              # error of locate() on known fires
```

Windows PowerShell: `$env:EMBERWATCH_DEM_DIR = "D:\dem"`.

**Spread forecasting (M6).** Datacubes from NDWS and WildfireSpreadTS (downloads in
[data/README.md](data/README.md)); persistence, logistic regression, a U-Net (last day) and a
ConvLSTM (5 days) trained on WildfireSpreadTS fold 1 (train 2018-2019, early stopping 2020, test
2021); temperature and bias calibration; export of a next-day forecast as probability GeoTIFF +
JSON (I6). Install with `pip install -r requirements/forecasting.txt` and `pip install -e .`.

```bash
python -m emberwatch.forecasting.train_wildfirespreadts --config configs/forecasting/convlstm.yaml --mode baselines
# ConvLSTM and U-Net training commands: section 9 of docs/rapport/m6_prevision.md
python scripts/forecasting/wsts_fold1_report.py           # results table and figures
python scripts/forecasting/calibrate_wildfirespreadts.py  # temperature + bias, saved in the checkpoints
python scripts/forecasting/export_forecast.py \
    --checkpoint models/forecasting/wildfirespreadts_convlstm_T5_vegetation.pt \
    --fire data/processed/wildfirespreadts_full/2021/fire_25639187.h5 \
    --issued-for 2021-10-13 --input-days 5 --out reports/forecasting/sample
```

The export writes `forecasts/<fire_event_id>_<date>_prob.tif` and `..._forecast.json` under
`--out`; the record says `calibrated: true` when the checkpoint holds a calibration. The Tunisia case
study is qualitative (VIIRS detections, no model run): `python scripts/forecasting/tunisia_case_study.py`.

**Headline results** (details and limits in the chapters):

| | Result |
|---|---|
| Geolocation, 5 FIgLib fires with a known location | median error 11.2 km (13.7 km when always returning the camera position) |
| Geolocation, Whittier 2017, real detector box, calibrated camera | against point B (Wikipedia, consistent with the visible plume): **8.1 km → 3.6 km**; against CAL FIRE: 10.0 km → 2.5 km, partly a coincidence because the CAL FIRE point is more than 600 px from the visible plume |
| Forecasting, WildfireSpreadTS fold 1, test 2021, AP on fire pixels | ConvLSTM 0.519, U-Net 0.514, logistic regression 0.403, persistence 0.287 |
| Calibration of the forecast probabilities | ECE 0.0006 for both networks (0.079 and 0.081 before) |

Both are small studies: the geolocation sample is 5 sequences (the bottom-centre anchor was chosen on
them) plus one quasi-independent test, and the forecasting result is one fold and one seed.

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
| I2 `emberwatch.geolocation.locate(box, camera) -> Location` | 3 → 1 | signature week 2, final week 6 (done) |
| I3 `contracts/openapi.yaml` alerts REST + WebSocket | 2 → 1 and frontend | end of week 2, frontend uses mocks |
| I4 YOLO + persistence predictions (format `contracts/m3_predictions.example.csv`) and weights | 2 → 1 | week 4 |
| I5 camera metadata (`contracts/examples/camera.json`) | 3 → 1 and 2 | end of week 2 |
| I6 forecasts (`contracts/examples/forecast.json` + GeoTIFF) | 3 → 2 | format week 2, real week 6 |

## Datasets

FIgLib (HPWREN), D-Fire, HPWREN smoke boxes, Next Day Wildfire Spread, WildfireSpreadTS, Mesogeos
and Copernicus DEM. Download instructions in [data/README.md](data/README.md).

FIgLib frames are under CC BY-NC 4.0 (non-commercial use):
*Data courtesy of HPWREN, University of California San Diego (https://www.hpwren.ucsd.edu/).*
FIgLib: Dewangan et al. (2022), *Remote Sensing* 14(4), 1007. HPWREN data are not intended to be
used as a decision-making tool, or as a replacement for such tools: EmberWatch alerts are
confirmed or dismissed by an operator. Dataset cards: [docs/dataset_cards/](docs/dataset_cards/).
