## Summary

<!-- What does this PR change and why? -->

## Scope

- [ ] Temporal detection / alerts backend
- [ ] Frame detection / geolocation / CI
- [ ] Spread forecasting / frontend
- [ ] Shared files (`contracts/`, `src/emberwatch/common/`, `pyproject.toml`, `docker-compose.yml`, `backend/app/main.py`): whole-team review required

## Checklist

- [ ] `ruff check .` passes
- [ ] `pytest` passes
- [ ] Frontend builds (`npm run build`) if `frontend/` changed
- [ ] No data, weights or secrets committed
- [ ] Contract change: `schema_version` bumped and `contracts/README.md` updated
- [ ] New metrics or models: config and results documented

## How to test

<!-- Commands, notebooks or screenshots. -->
