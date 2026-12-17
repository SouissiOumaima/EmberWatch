# Member 2's modules: install, data, training, evaluation, backend, frontend, demo

How to run everything member 2 owns: the frame detector M2, the false-alarm work M4, the alerts
backend and the dashboard. Commands are run from the repository root unless stated otherwise.
On Windows use `python -m pip`, never `pip` alone (it may point to another Python).

| Topic | Details elsewhere |
|---|---|
| Model M2 | `docs/model_cards/m2_frame_detector.md` |
| False alarms M4 | `docs/model_cards/m4_false_alarms.md` |
| Datasets | `docs/dataset_cards/dfire_smoke.md`, `docs/dataset_cards/figlib_m2.md` |
| API | `docs/api.md` |
| Defence demo | `docs/demo.md` |

## 1. Install

```
python -m pip install -r requirements/frame_detection.txt -r requirements/backend.txt -r requirements/dev.txt
python -m pip install -e .
cd frontend && npm install && cd ..
```

- `requirements/frame_detection.txt`: Ultralytics (YOLO; it also brings PyTorch and
  matplotlib), SAHI, imagehash, ONNX.
- For a GPU, install the PyTorch build for your CUDA version first (pytorch.org).
- `requirements/backend.txt`: FastAPI, SQLAlchemy / GeoAlchemy2, psycopg, Pillow (forecast
  GeoTIFFs).
- The browser tests use the installed Google Chrome (`channel: 'chrome'`): no Playwright browser
  download is needed.

## 2. Prepare the data (not in Git, under `data/`)

| Step | Command | Output |
|---|---|---|
| D-Fire archive | Download it from <https://github.com/gaiasd/DFireDataset>, extract it to `data/raw/dfire/` (`download_dfire.py` only accepts `--archive` for now) | `data/raw/dfire/data/{train,val,test}` |
| D-Fire → YOLO, smoke only, report | `python scripts/frame_detection/prepare_dfire.py` | `data/processed/smoke_boxes/` and `report.json` (near-duplicates, overlap check) |
| FIgLib val and test frames | `python scripts/temporal_detection/download_figlib.py --splits contracts/figlib_splits.csv --preprocess --only <ids>` (member 1's script; `--only` with the val and test ids saves disk space) | `data/interim/figlib_1040x1856/` |
| FIgLib train frames for mining | Same command with the ids of `data/interim/figlib_train_mining.txt` | same folder |

Check the free disk space first: a preprocessed FIgLib sequence takes about 31 MB.

## 3. Train M2

```
python scripts/frame_detection/train_yolo.py            # see --help: epochs, batch, device
```

The checkpoint used everywhere is `runs/frame_detection/yolov8s_smoke-2/weights/best.pt`
(epoch 61). On a 6 GB GPU, keep the batch at 16 or less; the first run crashed on memory at
epoch 69.

## 4. Evaluate

| What | Command | Output |
|---|---|---|
| D-Fire test, complete and without near-duplicates, and throughput | `python scripts/frame_detection/eval_dfire.py` | `data/processed/smoke_boxes/eval_dfire_report.json` |
| SAHI time on FIgLib | `python scripts/frame_detection/time_sahi_figlib.py --device cuda:0 --frames 50` | printed |
| YOLO + SAHI detections on FIgLib (cached, resumable) | `python scripts/frame_detection/predict_figlib.py --split val test` | `data/interim/frame_detection/figlib_detections_{val,test}.csv` |
| Persistence rule chosen on val, test metrics, I4 file | `python scripts/frame_detection/persistence_figlib.py` | `data/processed/frame_detection/` (`persistence_selection.json`, `figlib_persistence_report.{json,md}`, `frame_predictions.csv`) |
| Analysis curves and operating points (M4) | `python scripts/frame_detection/analysis_figlib.py` | `docs/figures/*.png`, `data/processed/frame_detection/figlib_analysis.{json,md}` |
| False-positive gallery | `python scripts/frame_detection/error_gallery_figlib.py` | `data/interim/frame_detection/gallery/` |
| Validation sample and agreement | `python scripts/frame_detection/gallery_validation.py sample`, then `... agreement --sample <csv>` | same folder |
| Hard-negative mining (train) | `python scripts/frame_detection/predict_figlib.py --split train --allow-missing --before-offset -600`, then `python scripts/frame_detection/mine_hard_negatives.py` | `data/interim/frame_detection/hard_negatives/` (tiles, `revue_tuiles.csv`, `revue.html`) |
| M2 vs M3 comparison | `python scripts/frame_detection/compare_m2_m3.py --m3 <predictions_test.csv> --m3-val <predictions_val.csv>` | `data/processed/frame_detection/comparison_m2_m3/` |
| Single-frame scores as I4 (for member 1's protocol) | `python scripts/frame_detection/export_frame_i4.py` | `data/processed/frame_detection/frame_predictions_frame_{val,test}.csv` (+ `.sha256`) |
| M2 with member 1's evaluation code | `python scripts/frame_detection/m3_protocol_figlib.py` | `data/processed/frame_detection/m3_protocol_report.{json,md}` |
| Four detectors with member 1's protocol (M4) | `python scripts/frame_detection/m4_protocol_compare.py --hadil-dir ../data/interim/hadil_m3 --check-metrics ../data/interim/hadil_m3/m3_t5_metrics.json` | `data/processed/frame_detection/m4_protocol_comparison.{json,md}` |
| Fine-tuning set (lot 2.8, after the tile review) | `python scripts/frame_detection/build_hn_dataset.py` | `data/processed/smoke_boxes_hn/` (hard links, `manifest.json`) |
| Fine-tuning from best.pt | `python scripts/frame_detection/train_yolo.py --data data/processed/smoke_boxes_hn/dataset.yaml --model runs/frame_detection/yolov8s_smoke-2/weights/best.pt --optimizer SGD --lr0 0.001 --epochs 20 --batch 8 --workers 2 --save-period 1 --name yolov8s_smoke_hn` | `runs/frame_detection/yolov8s_smoke_hn/` |
| Equal-recall comparison (lot 2.8) | `python scripts/frame_detection/predict_figlib.py --split val test --weights <best.pt> --out data/interim/frame_detection/<run>`, then `python scripts/frame_detection/eval_hn_figlib.py --candidate data/interim/frame_detection/<run>` | `<run>/eval_hn.json` |

Rules kept by every script: thresholds come from val only; test is read once the choices are
frozen; train is only used for mining.

## 5. Backend

```
uvicorn backend.app.main:app --port 8000                 # in-memory store, example alert
```

| Variable | Default | Role |
|---|---|---|
| `ALERTS_BACKEND` | `memory` | `postgres` for the PostGIS store (needs `fix/alerts-models` merged) |
| `DATABASE_URL` | local PostGIS | `docker compose up -d db` starts one |

The PostGIS store has not been tested against a real database on member 2's machine (Docker
Desktop answers with an engine error 500). The PostGIS tests exist
(`tests/test_alerts_create_postgres.py` on `feature/m4-taxonomy`); running them on a real database
is handed over to member 1.
| `CORS_ORIGINS` | `http://localhost:5173` | dashboard origin |
| `CAMERAS_FILE` | `src/emberwatch/geolocation/cameras.json` | I5 file for `/cameras` |
| `DATA_DIR`, `FORECASTS_DIR` | `data/`, `data/forecasts/` | forecast records and GeoTIFFs |

Interactive docs: <http://localhost:8000/docs>. Reference with examples: `docs/api.md`.

## 6. Frontend

```
cd frontend
npm run dev                                    # mock data (VITE_USE_MOCKS defaults to true)
```

Against the backend (PowerShell):

```
$env:VITE_USE_MOCKS = "false"; $env:VITE_API_URL = "http://localhost:8000"; npm run dev
```

Open <http://localhost:5173>. `VITE_EVIDENCE_BASE_URL` sets the base URL of the evidence frames.

## 7. Tests

```
python -m ruff check src/emberwatch/frame_detection scripts/frame_detection tests/frame_detection backend/app/alerts backend/app/forecasts
python -m pytest tests -q
cd frontend
npm test                # Vitest
npm run build
npm run test:e2e        # Playwright: starts the backend on port 8765 and Vite on 5174 by itself
```

The browser test writes its screenshots to `data/interim/screenshots/`.

## 8. Demo

See `docs/demo.md`: replay of FIgLib test sequences through YOLO + SAHI + 2-of-5 persistence,
which creates an alert in the backend and shows it on the dashboard in real time.

```
python scripts/frame_detection/demo_replay.py --wait          # API on :8000, frames on :8001
python scripts/frame_detection/demo_replay.py --wait --cached # without GPU
```
