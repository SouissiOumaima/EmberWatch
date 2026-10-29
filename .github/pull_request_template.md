## Summary

<!-- What does this PR change and why? -->

## Scope

- [ ] Member 1: temporal detection / backend alerts (`feature/temporal-detection-backend`)
- [ ] Member 2: frame detection / geolocation / CI / Docker (`feature/frame-detection-geolocation`)
- [ ] Member 3: spread forecasting / frontend (`feature/spread-forecasting-frontend`)
- [ ] Shared files (`contracts/`, `src/emberwatch/common/`, `pyproject.toml`, `requirements/base.txt`, `docker-compose.yml`, `backend/app/main.py`, `README.md`, `docs/`): whole-team review required

## Checklist

- [ ] `ruff check .` passes
- [ ] `pytest` passes
- [ ] Frontend builds (`npm run build`) if `frontend/` changed
- [ ] No data, weights or secrets committed
- [ ] Contract change (I1 to I4): `schema_version` bumped and `contracts/README.md` updated
- [ ] New metrics or models: config and results documented

## How to test

<!-- Commands, notebooks or screenshots. -->
