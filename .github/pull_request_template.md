## Summary

<!-- What does this PR change and why? -->

## Scope

- [ ] 1 Hadil: temporal detection / FIgLib / worker / CI and Docker / ONNX (`feature/temporal-detection-mlops`)
- [ ] 2 Wiem: frame detection / false alarms / backend API / frontend (`feature/frame-detection-app`)
- [ ] 3 Oumaima: geolocation / spread forecasting / camera metadata (`feature/geo-forecasting`)
- [ ] Shared files (`contracts/`, `src/emberwatch/common/`, `pyproject.toml`, `requirements/base.txt`, `docker-compose.yml`, `backend/app/main.py`, `README.md`, `docs/`): whole-team review required

## Checklist

- [ ] `ruff check .` passes
- [ ] `pytest` passes
- [ ] Frontend builds (`npm run build`) if `frontend/` changed
- [ ] No data, weights or secrets committed
- [ ] Contract change (I1 to I6): `schema_version` bumped and `contracts/README.md` updated
- [ ] New metrics or models: config and results documented

## How to test

<!-- Commands, notebooks or screenshots. -->
