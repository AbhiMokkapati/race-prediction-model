# F1 Race Predictor

Model-driven Formula 1 predictions: win and podium probabilities, a predicted
qualifying grid, real-telemetry race replays, season driver/constructor stats,
and a backtest of how the model has actually performed.

- **Backend** - FastAPI + SQLite (`backend/`), serving cached predictions and
  running slow FastF1 fetches as background jobs.
- **Models** - two LightGBM rankers (race order, qualifying order) turned into
  probabilities with a Plackett-Luce model (`ranking.py`). The original
  Winner/Podium/Pole classifiers are kept as a rollback path.
- **Frontend** - React + Vite (`frontend/`).

## Run locally

```bash
pip install -r requirements.txt
cd frontend && npm install && cd ..
python scripts/launch.py        # backend :8000, frontend :5173
```

The first load of a race fetches data from FastF1 and can take a while; results
are cached in `cache/app.db`.

## Retrain

```bash
python scripts/retrain_all.py   # rebuilds training_data.csv, retrains all models
```

Bump the version in `SEASON_FORM_CACHE_PATH` (`data_collection.py`) whenever the
meaning of a cached form feature changes.

## Hosted (read-only) deployment

The hosted app never recomputes anything. Predictions are computed locally and
shipped as a snapshot:

```bash
python scripts/publish_snapshot.py --push   # compute, write deploy/, commit + push
```

- Backend (Render, `render.yaml`): `READ_ONLY=1` refuses all writes, hides
  `/docs`, and rate-limits per IP (`RATE_LIMIT_PER_IP`, `RATE_LIMIT_GLOBAL`).
  Set `CORS_ORIGINS` to the frontend's origin.
- Frontend (Vercel, `frontend/vercel.json`): proxies `/api` to the backend.

## Tests

```bash
python -m pytest tests
cd frontend && npm test
```

## License

MIT - see [LICENSE](LICENSE).
