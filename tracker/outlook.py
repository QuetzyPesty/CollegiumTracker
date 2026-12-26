"""Look ahead: score judges on a future date or in changed circumstances, with the statistical model.

Today's judges and Supreme Court only. No appointments after today are assumed, and nobody
newly becomes a Chief Justice unless a scenario says so.
"""
import json

import numpy as np
import pandas as pd

from .common import DATA
from .features import COLUMNS, bench_at, sanctioned_strength, snapshot
from .model import current_bench, current_pool, logit

HORIZONS = ("y1", "y2", "ever")


def load():
    return json.loads((DATA / "model_params.json").read_text()), current_pool(), current_bench()


def _expit(x):
    return 1 / (1 + np.exp(-x))


def score(params, f):
    """Chances for each row of features, never lower for a longer time frame."""
    x = f[COLUMNS].to_numpy(float)
    out = {}
    for h in HORIZONS:
        m = params[h]
        raw = _expit((x - np.array(m["mean"])) / np.array(m["scale"]) @ np.array(m["coef"]) + m["intercept"])
        out[h] = _expit(m["slope"] * logit(raw) + m["const"])
    out = pd.DataFrame(out, index=f.index)
    out["y2"] = out[["y1", "y2"]].max(axis=1)
    out["ever"] = out[["y2", "ever"]].max(axis=1)
    return out


def features(pool, bench, t, now):
    """Features on date t for judges still serving then.

    The bench only shrinks here (no new appointments), so two things are held steady: retiring
    Supreme Court seats count as openings for one year, and court sizes stay as they are today."""
    serving = pool[pool.retires > t]
    f = snapshot(serving, bench, t)
    if t > now:
        today = snapshot(pool[pool.retires > now], bench, now)
        seated = bench_at(bench, now)
        leaving = ((seated.sc_exit > t) & (seated.sc_exit <= t + pd.DateOffset(years=1))).sum()
        f["openings"] = max(0, sanctioned_strength(t) - len(seated)) + int(leaving)
        for column in ("hc_size", "hc_expected"):
            f[column] = today.loc[f.index, column]
        f["hc_gap"] = f.hc_expected - f.hc_sc_count
    return f


def estimate(params, pool, bench, name, t, now, chief_from=None, not_chief=False, posting=None,
             seats=0, colleague=None):
    """One judge's chances on date t, or None if retired by then.

    chief_from: date the judge becomes Chief Justice. posting: "home" or "away".
    seats: change in parent-court judges on the Supreme Court. colleague: force 1 or 0."""
    i = pool.index[pool["name"] == name][0]
    if not pool.at[i, "retires"] > t:
        return None
    pool = pool.copy()
    promoted = chief_from is not None and chief_from <= t and pd.isna(pool.at[i, "cj_since"])
    if promoted:
        pool.at[i, "cj_since"] = chief_from
    if not_chief:
        pool.at[i, "cj_since"] = pd.NaT
    f = features(pool, bench, t, now)
    row = f.loc[[i]].copy()
    if promoted:
        row["away"] = 1  # Chief Justices are posted outside their parent court
    if posting:
        row["away"] = int(posting == "away")
    row["hc_sc_count"] = (row.hc_sc_count + seats).clip(lower=0)
    row["hc_gap"] = row.hc_expected - row.hc_sc_count
    if colleague is not None:
        row["collegium_same_hc"] = colleague
    return score(params, row).iloc[0].to_dict()


def trajectory(params, pool, bench, name, now, step_months=6, max_years=8, **changes):
    """The judge's chances at intervals from today until retirement."""
    rows = []
    for months in range(0, max_years * 12 + 1, step_months):
        t = now + pd.DateOffset(months=months)
        got = estimate(params, pool, bench, name, t, now, **changes)
        if got is None:
            break
        rows.append({"date": t, **got})
    return pd.DataFrame(rows)


def forecast(params, pool, bench, now, years=3, top=5):
    """For each Supreme Court seat that is open or falls due, who looks likeliest on that date."""
    seated = bench_at(bench, now)
    empty = max(0, sanctioned_strength(now) - len(seated))
    seats = [{"date": now, "retiring": None, "parent_hc": None} for _ in range(empty)]
    due = seated[(seated.sc_exit > now) & (seated.sc_exit <= now + pd.DateOffset(years=years))]
    seats += [{"date": r.sc_exit, "retiring": r.name, "parent_hc": r.parent_hc}
              for r in due.sort_values("sc_exit").itertuples()]
    taken, cache = set(), {}
    for seat in seats:
        t = max(now, seat["date"] + pd.DateOffset(days=1))
        if t not in cache:
            f = features(pool, bench, t, now)
            cache[t] = pool.loc[f.index, ["name", "parent_hc", "current_hc"]].assign(
                p=score(params, f).y1).sort_values("p", ascending=False)
        ranked = cache[t]
        seat["top"] = ranked.head(top)
        left = ranked[~ranked["name"].isin(taken)]
        seat["in_turn"] = left["name"].iloc[0]  # if earlier seats had gone to earlier leaders
        taken.add(seat["in_turn"])
        home = ranked[ranked.parent_hc == seat["parent_hc"]]
        seat["same_court"] = home.iloc[0].to_dict() if len(home) else None
    return seats
