# Contributing

## Branches

- `main`: stable releases only, updated from `develop` at milestones (interface freeze in week 2,
  final interfaces in week 6, final demo in week 8).
- `develop`: integration branch. All pull requests target `develop`.
- One feature branch per member (team plan, PDF "Répartition des tâches"), each owning its folders
  (see `.github/CODEOWNERS` and [architecture.md](architecture.md)).:

| Member | Branch | Scope |
|---|---|---|
| 1 Hadil | `feature/temporal-detection-mlops` | FIgLib pipeline + splits, M3, alert rule, inference worker + replay, repo / CI / Docker, ONNX + INT8 |
| 2 Wiem | `feature/frame-detection-app` | Box datasets, YOLO + SAHI (M2), false alarms (M4), backend FastAPI + PostGIS, alerts API + WebSocket, forecasts router, dashboard |
| 3 Oumaima | `feature/geo-forecasting` | Camera metadata, geolocation (M5), datacubes, spread models (M6), Tunisia case study |

Short-lived sub-branches (`feature/temporal-detection-mlops-replay`, ...) are fine; merge them
back into the scope branch.

Stay inside your folders. Shared files (`contracts/`, `src/emberwatch/common/`, `pyproject.toml`,
`requirements/base.txt`, `requirements/dev.txt`, `docker-compose.yml`, `backend/app/main.py`,
`README.md`, `docs/`) change only through a dedicated pull request to `develop` reviewed by the
whole team. Need a new dependency? Add it to your own `requirements/<scope>.txt`.

## Interfaces

The only cross-member dependencies are I1 to I6 (see [contracts/README.md](../contracts/README.md)).
Work against the example or mock until the interface is frozen; never import another member's
package except `emberwatch.geolocation.locate` (I2) from member 1's worker.

| ID | From → to | Frozen | Mock until then |
|---|---|---|---|
| I1 FIgLib splits | 1 → 2 | end of week 2 | `contracts/figlib_splits.example.csv` |
| I2 `locate()` | 3 → 1 | signature week 2, final week 6 | none: final version in `src/emberwatch/geolocation/locate.py` (ray / DEM) |
| I3 alerts OpenAPI | 2 → 1 and frontend | end of week 2 | `frontend/src/mocks/alerts.json` |
| I4 YOLO + persistence predictions, weights | 2 → 1 | week 4 | `contracts/m3_predictions.example.csv` (format) |
| I5 camera metadata | 3 → 1 and 2 | end of week 2 | `contracts/examples/camera.json` |
| I6 forecasts | 3 → 2 | format week 2, real week 6 | `contracts/examples/forecast.json` |

## Workflow

1. Work on your feature branch (or a sub-branch of it), inside your folders.
2. Open a pull request from your feature branch to `develop`.
3. CI runs; another member reviews (whole team for shared files).
4. Merge into `develop`.
5. At each milestone, `develop` is merged into `main` once the demo runs end to end.

## Pull requests

- Rebase on `develop` (or merge `develop` into your branch) before opening the PR.
- Keep PRs focused; fill in the template.
- CI must be green (ruff, pytest, frontend build).
- At least one review from another member; whole-team review for shared files.
- Contract changes bump `schema_version` and update `contracts/README.md`.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/), short, in English:

```
feat(forecasting): add persistence baseline
fix(api): handle missing camera id
feat(geolocation): add pixel to bearing conversion
fix(frame-detection): handle empty tiles
docs(contracts): describe I4 predictions file
```

Types: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `ci`, `perf`.
Scopes: `temporal-detection`, `frame-detection`, `geolocation`, `forecasting`, `api`, `worker`,
`frontend`, `contracts`, `ci`, `docker`.

## Running checks locally

```bash
pip install -r requirements/backend.txt -r requirements/dev.txt
pip install -e .
ruff check .            # ruff check . --fix to apply safe fixes
pytest                  # or pytest tests/forecasting
cd frontend && npm ci && npm run build
```

## Code style

- Python 3.11, type hints on public functions, short docstrings.
- Imports of heavy libraries (torch, ultralytics, rasterio) inside the modules that need them, so
  tests of other scopes do not require them.
- Configs in `configs/<scope>/`, never hard-coded paths or hyperparameters.
- No data, weights, notebooks outputs with large images, or secrets in Git.
- Log experiments with MLflow (`mlruns/` is git-ignored); summarise final models in `docs/model_cards/`.
