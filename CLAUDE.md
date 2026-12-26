# Collegium Tracker

Estimates each sitting Indian High Court judge's chance of elevation to the Supreme Court.
Python 3, pandas, scikit-learn, Streamlit. Personal, non-commercial use (the history dataset requires it).

## Where to look
- `app.py`: the Streamlit app; reads only files in `data/`.
- `update_data.py`: refresh entry point.
- `tracker/bootstrap.py`: the app builds or weekly-refreshes `data/` itself (needed on Streamlit hosting).
- `tracker/collect.py`: current judges (Law Inc, OneCourt).
- `tracker/history.py`: past judges (TCPD) linked to Supreme Court appointments (Wikipedia).
- `tracker/features.py`: one feature function shared by training and scoring.
- `tracker/model.py`: two model kinds, backtest, per-judge factors.
- `tracker/outlook.py`: future dates, what-if scenarios and the seat forecast (statistical model only).
- `tracker/paths.py`: head-counts of past careers; writes `data/paths.json`.
- `tracker/judgments.py`: judgment counts; shown in the app, not used by the models.
- `tracker/chiefs.py`: every High Court Chief Justice (Wikipedia), used to fill gaps in the biographies.
- `study/`: `analysis.py` writes `results.json` (aggregates only), which the app reads. A draft paper and its
  generator sit beside it locally, ignored by git: never commit or push them without being asked.
- `data/`: generated, never committed (public repo; sources are not ours to redistribute). Build with `update_data.py`.
- `tests/`: `test_tracker.py` (pytest), `smoke.spec.js` (Playwright).
- `SPEC.md`: acceptance criteria. `STATE.md`: task ledger. `README.md`: sources and setup.

## Run / test
- `.venv/bin/python update_data.py` (`--offline`, `--judgments=YEAR`)
- `npm start` (port 3005; `PORT` overrides)
- `.venv/bin/python -m study.analysis`
- `.venv/bin/pytest -q` and `npm test` (dev packages: `requirements-dev.txt`)

## Gotchas
- Never put server or port settings in `.streamlit/config.toml`: Streamlit hosting cannot reach the app.
- TCPD is complete only to about 2022 (`LAST_SNAPSHOT` in `model.py`).
- OneCourt's "retires" date for Additional Judges is the end of their term; use Law Inc for retirement.
- Never drop or match a judge on one shared name word (`same_full_name`).
- Unknown values stay unknown in the app.
