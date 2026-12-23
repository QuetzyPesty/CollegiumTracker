"""What happened to past High Court judges: the plain counts behind the app's "career paths".

Cohorts are judges appointed long enough ago that almost all have since retired or been elevated."""
import json

import numpy as np
import pandas as pd

from .common import DATA

FIRST, LAST = 1985, 2008       # appointment years with settled outcomes
SNAPSHOT_LAST = 2015           # yearly snapshots whose judges have essentially all resolved
MIN_GROUP = 15                 # smaller groups are too thin to quote
YL_EDGES, YL_NAMES = [-np.inf, 2, 4, 6, 9, np.inf], ["under 2", "2 to 4", "4 to 6", "6 to 9", "over 9"]
RANK_EDGES, RANK_NAMES = [0, 25, 60, 120, 250, np.inf], ["1-25", "26-60", "61-120", "121-250", "251 and below"]


def band(value, edges, names):
    """Name of the band (lower edge excluded, upper included) holding the value."""
    return names[int(np.searchsorted(edges, value, side="left")) - 1]


def _rows(frame, by):
    return [{"group": str(k), "judges": int(len(g)), "reached_sc": float(g.sc.mean())}
            for k, g in frame.groupby(by, observed=True, sort=False)]


def cohort(j, stints):
    c = j[j.appointed.dt.year.between(FIRST, LAST)].copy()
    c["sc"] = c.sc_appointed.notna()
    c["cj"] = c.cj_since.notna() & ~(c.cj_since > c.sc_appointed)
    s = stints.merge(c[["id", "parent_hc", "cj_since", "sc_appointed"]], on="id").sort_values("start")
    first = s[(s.current_hc != s.parent_hc) & ~(s.sc_appointed <= s.start)].groupby("id").first()
    as_cj = first.cj_since.notna() & ((first.cj_since - first.start).dt.days.abs() <= 120)
    moved = pd.Series(np.where(as_cj, "Left as Chief Justice", "Moved as an ordinary judge"), first.index)
    c["route"] = c.id.map(moved).fillna("Never left parent High Court")
    return c


def transfers(c, stints):
    """Like with like: ordinary judges appointed at 51 or younger, N years in, moved or not."""
    young = c[c.dob.notna() & ((c.appointed - c.dob).dt.days / 365.25 <= 51)]
    out = []
    for years in (3, 6, 9):
        rows = []
        for r in young.itertuples():
            t = r.appointed + pd.DateOffset(years=years)
            if not r.exit > t or r.sc_appointed <= t or r.cj_since <= t:
                continue
            seen = stints[(stints.id == r.id) & (stints.start <= t)]
            rows.append(((seen.current_hc != r.parent_hc).any(), r.sc))
        d = pd.DataFrame(rows, columns=["moved", "sc"])
        for moved, g in d.groupby("moved"):
            out.append({"years": years, "moved": bool(moved), "judges": int(len(g)), "reached_sc": float(g.sc.mean())})
    return out


def grid(j, panel):
    """Judges who stood at a given point: CJ or not, years left, all-India seniority."""
    p = panel[panel.year <= SNAPSHOT_LAST][["id", "year", "is_cj", "yrs_left", "ai_rank", "ever"]].copy()
    cj = p.id.map(j.set_index("id").cj_since)
    p["cj_later"] = (p.is_cj == 0) & (cj > pd.to_datetime(p.year.astype(str) + "-01-01"))
    p["years_left"] = pd.cut(p.yrs_left, YL_EDGES, labels=YL_NAMES).astype(str)
    p["seniority"] = pd.cut(p.ai_rank, RANK_EDGES, labels=RANK_NAMES).astype(str)

    def summarise(keys):
        out = []
        for values, g in p.drop_duplicates(["id", *keys]).groupby(keys):
            later = g[g.cj_later]
            out.append({**dict(zip(keys, values)), "judges": int(len(g)), "reached_sc": float(g.ever.mean()),
                        "later_cj": float(g.cj_later.mean()),
                        "sc_if_later_cj": float(later.ever.mean()) if len(later) else None,
                        "sc_if_never_cj": float(g[~g.cj_later].ever.mean()) if len(later) < len(g) else None})
        return out

    return {"fine": summarise(["is_cj", "years_left", "seniority"]), "coarse": summarise(["is_cj", "years_left"])}


def similar(paths, is_cj, yrs_left, ai_rank):
    """The closest group of past judges with enough members to quote, or None."""
    want = {"is_cj": int(is_cj), "years_left": band(yrs_left, YL_EDGES, YL_NAMES),
            "seniority": band(ai_rank, RANK_EDGES, RANK_NAMES)}
    for level, keys in (("fine", ("is_cj", "years_left", "seniority")), ("coarse", ("is_cj", "years_left"))):
        for row in paths["grid"][level]:
            if all(row[k] == want[k] for k in keys) and row["judges"] >= MIN_GROUP:
                return {**row, "matched_on_seniority": level == "fine", "want": want}
    return None


def build(j, stints, panel):
    c = cohort(j, stints)
    age = (c.appointed - c.dob).dt.days / 365.25
    c["age_band"] = pd.cut(age, [0, 45, 48, 51, 54, 62], labels=["45 or younger", "46-48", "49-51", "52-54", "55+"])
    c["entry"] = np.where(c.service == 1, "Judicial service", "Bar")
    c["gender"] = np.where(c.female == 1, "Women", "Men")
    up = j[j.sc_appointed >= "1998-01-01"]
    years = lambda a, b: float(((a - b).dt.days / 365.25).median())
    via_cj = up[up.cj_since < up.sc_appointed]
    ages = ((up.sc_appointed - up.dob).dt.days / 365.25).dropna()
    return {
        "cohort": {"from": FIRST, "to": LAST, "judges": int(len(c)), "chief_justices": int(c.cj.sum()),
                   "reached_sc": int(c.sc.sum()), "sc_if_cj": float(c[c.cj].sc.mean()),
                   "sc_if_not_cj": float(c[~c.cj].sc.mean()), "birth_date_known": float(c.dob_known.mean())},
        "route": _rows(c, "route"),
        "transfers": transfers(c, stints),
        "age": _rows(c.dropna(subset=["age_band"]).sort_values("age_band"), "age_band"),
        "entry": _rows(c, "entry"),
        "gender": _rows(c, "gender"),
        "parent_hc": _rows(c, "parent_hc"),
        "timing": {"elevated": int(len(up)), "were_cj_first": float(len(via_cj) / len(up)),
                   "years_hc_to_cj": years(via_cj.cj_since, via_cj.appointed),
                   "years_cj_to_sc": years(via_cj.sc_appointed, via_cj.cj_since),
                   "age_low": float(ages.quantile(.1)), "age_mid": float(ages.median()),
                   "age_high": float(ages.quantile(.9))},
        "grid": grid(j, panel),
    }


def main(j, stints, panel):
    (DATA / "paths.json").write_text(json.dumps(build(j, stints, panel), indent=1))
