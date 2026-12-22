# Task ledger

| id | goal | status | verify | commit |
|----|------|--------|--------|--------|
| T1 | Current judge data (Law Inc + OneCourt) | done | `.venv/bin/python -m tracker.collect` | see git log |
| T2 | Historical training panel (TCPD + Wikipedia SC list) | done | `.venv/bin/python -m tracker.history` | see git log |
| T3 | Model and walk-forward backtest | done | `.venv/bin/python -m tracker.model` | see git log |
| T4 | Streamlit app | done | `npm test` | see git log |
| T5 | Judgment counts, only if reliable | done | backtest comparison: no gain, shown only | see git log |
