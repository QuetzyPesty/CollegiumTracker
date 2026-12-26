# Task ledger

| id | goal | status | verify | commit |
|----|------|--------|--------|--------|
| T1 | Current judge data (Law Inc + OneCourt) | done | `.venv/bin/python -m tracker.collect` | see git log |
| T2 | Historical training panel (TCPD + Wikipedia SC list) | done | `.venv/bin/python -m tracker.history` | see git log |
| T3 | Model and walk-forward backtest | done | `.venv/bin/python -m tracker.model` | see git log |
| T4 | Streamlit app | done | `npm test` | see git log |
| T5 | Judgment counts, only if reliable | done | backtest comparison: no gain, shown only | see git log |
| T6 | Five-page layout, tabbed judge profile, download | done | `npm test` | see git log |
| T7 | Seat forecast, scenario builder, trajectory | done | `.venv/bin/pytest -q tests && npm test` | see git log |
| T8 | Time machine and watchlist | done | `.venv/bin/pytest -q tests && npm test` | see git log |
