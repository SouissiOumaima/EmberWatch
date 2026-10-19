# Contributing

## Branches

- `main`: stable releases only, updated from `develop` at milestones.
- `develop`: integration branch. All pull requests target `develop`.
- One feature branch per scope, each owning its folders (see `.github/CODEOWNERS`):
  - `feature/temporal-detection-backend`
  - `feature/frame-detection-geolocation`
  - `feature/spread-forecasting-frontend`

Short-lived sub-branches (`feature/temporal-detection-backend-replay`, ...) are fine; merge them
back into the scope branch.

Stay inside your folders. Shared files (`contracts/`, `src/emberwatch/common/`, `pyproject.toml`,
`docker-compose.yml`, `backend/app/main.py`) change only through a dedicated pull request to
`develop` reviewed by the whole team. Need a new dependency? Add it to your own
`requirements/<scope>.txt`.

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
test(geolocation): cover bearing wrap-around
docs(contracts): describe I4 predictions file
```

Types: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `ci`, `perf`.
Scopes: `temporal`, `frame`, `geolocation`, `forecasting`, `api`, `frontend`, `contracts`, `ci`, `docker`.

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
