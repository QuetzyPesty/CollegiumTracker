"""Features for one snapshot date. The same function builds training rows from history
and scores today's judges, so the two cannot drift apart."""
import numpy as np
import pandas as pd

YEAR = 365.25
COLLEGIUM_SIZE = 5

# Plain-language factor -> the model columns that make it up.
FACTORS = {
    "Years left before retiring": ["yrs_left", "under_2y", "over_6y"],
    "All-India seniority": ["log_ai_rank"],
    "Seniority within parent High Court": ["log_phc_rank"],
    "Years as a High Court judge": ["tenure"],
    "Chief Justice record": ["is_cj", "cj_years"],
    "Gender": ["female"],
    "Came from judicial service (not the Bar)": ["service"],
    "Serving outside parent High Court": ["away"],
    "Parent High Court's seats on the Supreme Court": ["hc_sc_count", "hc_gap"],
    "Size of parent High Court": ["hc_size"],
    "Parent High Court colleague on the collegium": ["collegium_same_hc"],
    "Supreme Court openings coming up": ["openings"],
}
COLUMNS = [c for cols in FACTORS.values() for c in cols]


def sanctioned_strength(t):
    """Judges including the CJI; the steps are the statutory increases."""
    for start, n in (("2026-05-01", 38), ("2019-08-01", 34), ("2009-02-01", 31)):
        if t >= pd.Timestamp(start):
            return n
    return 26


def bench_at(sc, t):
    return sc[(sc.sc_appointed <= t) & (sc.sc_exit > t)].sort_values("sc_appointed")


def openings(bench, t):
    leaving = ((bench.sc_exit > t) & (bench.sc_exit <= t + pd.DateOffset(years=1))).sum()
    return max(0, sanctioned_strength(t) - len(bench)) + int(leaving)


def snapshot(pool, sc, t):
    """pool: High Court judges serving on t. sc: every Supreme Court judge."""
    bench = bench_at(sc, t)
    f = pd.DataFrame(index=pool.index)
    yl = (pool.retires - t).dt.days / YEAR
    f["yrs_left"] = yl
    f["under_2y"] = np.maximum(0, 2 - yl)
    f["over_6y"] = np.maximum(0, yl - 6)
    f["tenure"] = (t - pool.appointed).dt.days / YEAR
    f["ai_rank"] = pool.appointed.rank(method="min")
    f["phc_rank"] = pool.groupby("parent_hc").appointed.rank(method="min")
    f["log_ai_rank"] = np.log(f.ai_rank)
    f["log_phc_rank"] = np.log(f.phc_rank)
    cj = pool.cj_since.notna() & (pool.cj_since <= t)
    f["is_cj"] = cj.astype(int)
    f["cj_years"] = np.where(cj, ((t - pool.cj_since).dt.days / YEAR).clip(0, 5), 0)
    f["female"] = pool.female
    f["service"] = pool.service
    f["away"] = (pool.current_hc != pool.parent_hc).astype(int)
    seats = bench.parent_hc.value_counts()
    size = pool.parent_hc.value_counts()
    f["hc_sc_count"] = pool.parent_hc.map(seats).fillna(0)
    share = pool.parent_hc.map(size) / len(pool)
    f["hc_expected"] = share * sanctioned_strength(t)
    f["hc_gap"] = f.hc_expected - f.hc_sc_count  # positive = under-represented
    f["hc_size"] = np.log(pool.parent_hc.map(size))
    collegium = set(bench.head(COLLEGIUM_SIZE).parent_hc.dropna())
    f["collegium_same_hc"] = pool.parent_hc.isin(collegium).astype(int)
    f["openings"] = openings(bench, t)
    return f
