"""Court and transfer analysis shown on the Career paths page. Run from the repository root after update_data.py:

    .venv/bin/python -m study.analysis

Writes study/results.json (aggregates only, no judge names)."""
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import fisher_exact, norm
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

from tracker import chiefs
from tracker.common import RAW, name_similarity, same_full_name, surname_and_initials
from tracker.features import bench_at
from tracker.history import tcpd_date
from tracker.model import load_history, panel

OUT = Path(__file__).parent
FIRST, LAST = 1993, 2019   # first appointment as Chief Justice: collegium era, outcomes essentially settled
MIN_CELL = 10              # courts with fewer Chief Justices are pooled
PERMUTATIONS = 2000
SEED = 20261223
REGION = {
    "North": ["Delhi", "Punjab & Haryana", "Himachal Pradesh", "Jammu & Kashmir", "Uttarakhand", "Rajasthan",
              "Allahabad"],
    "South": ["Madras", "Kerala", "Karnataka", "Andhra Pradesh", "Telangana"],
    "West": ["Bombay", "Gujarat"],
    "East": ["Calcutta", "Patna", "Orissa", "Jharkhand", "Sikkim"],
    "Central": ["Madhya Pradesh", "Chhattisgarh"],
    "North-east": ["Gauhati", "Manipur", "Meghalaya", "Tripura"],
}
REGION_OF = {court: region for region, courts in REGION.items() for court in courts}


def wilson(k, n):
    lo, hi = proportion_confint(k, n, method="wilson")
    return {"n": int(n), "k": int(k), "rate": float(k / n), "lo": float(lo), "hi": float(hi)}


def logit_fit(y, x, groups=None):
    model = sm.GLM(y.astype(float), sm.add_constant(x.astype(float), has_constant="add"), family=sm.families.Binomial())
    if groups is None:
        return model.fit(cov_type="HC1")
    return model.fit(cov_type="cluster", cov_kwds={"groups": groups})


def odds(fit, term):
    lo, hi = fit.conf_int().loc[term]
    return {"or": float(np.exp(fit.params[term])), "lo": float(np.exp(lo)), "hi": float(np.exp(hi)),
            "p": float(fit.pvalues[term])}


def firth(y, x, term):
    """Bias-reduced (Firth) logistic regression. Unlike the ordinary kind it stays finite when a small group
    has no successes at all, as happens for one court here."""
    X = sm.add_constant(x.astype(float), has_constant="add")
    A, y = X.to_numpy(), y.to_numpy(float)
    beta = np.zeros(A.shape[1])
    for _ in range(100):
        p = 1 / (1 + np.exp(-A @ beta))
        w = p * (1 - p)
        cov = np.linalg.inv(A.T @ (A * w[:, None]))
        hat = w * np.einsum("ij,jk,ik->i", A, cov, A)
        step = cov @ (A.T @ (y - p + hat * (0.5 - p)))
        beta += np.clip(step, -1, 1)
        if np.abs(step).max() < 1e-8:
            break
    at = X.columns.get_loc(term)
    b, se = beta[at], np.sqrt(cov[at, at])
    return {"or": float(np.exp(b)), "lo": float(np.exp(b - 1.96 * se)), "hi": float(np.exp(b + 1.96 * se)),
            "p": float(2 * norm.sf(abs(b / se)))}


def elevation_dates(people, sc):
    """Match Chief Justices to the Supreme Court roster directly, independent of the biography data."""
    roster = sc.dropna(subset=["hc_appointed"])
    out = []
    for r in people.itertuples():
        found = pd.NaT
        if pd.notna(r.hc_appointed):
            gap = (roster.hc_appointed - r.hc_appointed).dt.days.abs()
            near = roster[gap <= 450]
            hit = [k for k, s in near.iterrows()
                   if (same_full_name(s["name"], r.name) or surname_and_initials(s["name"], r.name))
                   and (s.parent_hc == r.parent_hc or gap[k] <= 45)]
            if hit:
                found = roster.sc_appointed[max(hit, key=lambda k: name_similarity(roster.name[k], r.name))]
        out.append(found)
    return pd.to_datetime(pd.Series(out, people.index))


def chief_justices(j, stints, sc):
    """One row per person first made Chief Justice (not acting) in the study window."""
    spells = chiefs.load()
    spells["jid"] = chiefs.link(spells, j)
    spells["person"] = spells.name.str.lower().str.replace(r"[^a-z]", "", regex=True) + spells.hc_appointed.astype(str)
    perm = spells[spells.acting == 0]
    c = perm.drop_duplicates("person").copy()
    c = c[c.start.dt.year.between(FIRST, LAST) & c.parent_hc.notna() & c.hc_appointed.notna()]
    c["sc_date"] = elevation_dates(c, sc)
    c = c[~(c.sc_date < c.start)]
    c["sc"] = c.sc_date.notna().astype(int)

    linked = c.jid >= 0
    for column in ("dob", "female", "service"):
        c[column] = c.jid.map(j[column]).where(linked)
    age_known = (c.hc_appointed - pd.to_datetime(c.dob)).dt.days / 365.25
    c["dob_known"] = c.dob.notna().astype(int)
    c["age_hc"] = age_known.fillna(age_known.median())
    c["age_cj"] = c.age_hc + (c.start - c.hc_appointed).dt.days / 365.25
    c["years_left"] = 62 - c.age_cj
    c["years_to_cj"] = (c.start - c.hc_appointed).dt.days / 365.25
    c["year"] = c.start.dt.year
    c["female"] = c.female.fillna(0).astype(int)
    c["service"] = c.service.fillna(0).astype(int)

    size = j.parent_hc.value_counts()
    c["parent_size"] = c.parent_hc.map(size)
    c["dest_size"] = c.court.map(size).fillna(0)
    c["away"] = (c.court != c.parent_hc).astype(int)
    c["same_region"] = (c.court.map(REGION_OF) == c.parent_hc.map(REGION_OF)).astype(int)
    c["to_larger"] = (c.dest_size > c.parent_size).astype(int)
    c["parent_on_sc"] = [int((bench_at(sc, r.start).parent_hc == r.parent_hc).any()) for r in c.itertuples()]
    c["parent_on_collegium"] = [int((bench_at(sc, r.start).head(5).parent_hc == r.parent_hc).any())
                                for r in c.itertuples()]
    acting = spells[spells.acting == 1]
    c["acted_before"] = [int(((acting.person == r.person) & (acting.start < r.start)).any()) for r in c.itertuples()]

    # Puisne postings and batch order come from the biography data (linked judges only).
    moved, youngest = [], []
    for r in c.itertuples():
        if r.jid < 0:
            moved.append(0)
            youngest.append(0)
            continue
        me = j.loc[r.jid]
        seen = stints[(stints.id == me.id) & (stints.start < r.start - pd.DateOffset(days=120))]
        moved.append(int((seen.current_hc != me.parent_hc).any()))
        batch = j[(j.parent_hc == me.parent_hc) & (j.appointed == me.appointed) & j.dob.notna()]
        youngest.append(int(len(batch) > 1 and pd.notna(me.dob) and me.dob == batch.dob.max()))
    c["moved_as_judge"], c["youngest_in_batch"] = moved, youngest
    return c.reset_index(drop=True), spells


CONTROLS = ["years_left", "year_c"]


def controls(c):
    return c.assign(year_c=(c.year - c.year.mean()) / 10)


def court_effects(c):
    """Does it matter which court one is made Chief Justice of?"""
    c = controls(c)
    counts = c.court.value_counts()
    c["court_group"] = c.court.where(c.court.map(counts) >= MIN_CELL, "Other (small numbers)")
    rows = []
    for court, g in c.groupby("court_group"):
        x = c[CONTROLS].assign(here=(c.court_group == court).astype(int))
        early = g[g.year <= c.year.median()]
        late = g[g.year > c.year.median()]
        rate = wilson(g.sc.sum(), len(g))
        rows.append({"court": court, **rate, "rate_lo": rate["lo"], "rate_hi": rate["hi"], **firth(c.sc, x, "here"),
                     "early": [int(early.sc.sum()), int(len(early))], "late": [int(late.sc.sum()), int(len(late))],
                     "median_years_left": float(g.years_left.median())})
    for row, q in zip(rows, multipletests([r["p"] for r in rows], method="fdr_bh")[1]):
        row["q"] = float(q)

    dummies = pd.get_dummies(c.court_group, drop_first=True, dtype=float)
    base = logit_fit(c.sc, c[CONTROLS]).llf

    def statistic(labels):
        d = pd.get_dummies(labels, drop_first=True, dtype=float).set_index(c.index)
        return 2 * (logit_fit(c.sc, pd.concat([c[CONTROLS], d], axis=1)).llf - base)

    observed = statistic(c.court_group)
    rng = np.random.default_rng(SEED)
    periods = [np.flatnonzero((c.year // 5 == p).to_numpy()) for p in sorted((c.year // 5).unique())]
    null = []
    for _ in range(PERMUTATIONS):
        shuffled = c.court_group.to_numpy().copy()
        for at in periods:
            shuffled[at] = rng.permutation(shuffled[at])
        null.append(statistic(pd.Series(shuffled)))
    return {"rows": sorted(rows, key=lambda r: -r["rate"]), "lr": float(observed), "df": int(dummies.shape[1]),
            "permutation_p": float((1 + sum(s >= observed for s in null)) / (1 + PERMUTATIONS))}


FACTORS = {
    # column: (label, kind)
    "years_left": ("Years left to 62 when made Chief Justice (per year)", "continuous"),
    "age_hc": ("Age when first appointed to a High Court (per year)", "continuous"),
    "years_to_cj": ("Years as a judge before becoming Chief Justice (per year)", "continuous"),
    "female": ("Woman", "binary"),
    "service": ("Came from judicial service", "binary"),
    "parent_size": ("Size of parent High Court (per 100 judges)", "continuous"),
    "parent_on_sc": ("Parent High Court already had a judge on the Supreme Court", "binary"),
    "parent_on_collegium": ("Parent High Court had a judge on the collegium", "binary"),
    "away": ("Made Chief Justice outside parent High Court", "binary"),
    "same_region": ("Chief Justiceship in the parent court's region", "binary"),
    "to_larger": ("Chief Justiceship of a court larger than the parent", "binary"),
    "dest_size": ("Size of the court headed (per 100 judges)", "continuous"),
    "acted_before": ("Had served as Acting Chief Justice first", "binary"),
    "moved_as_judge": ("Had been moved as an ordinary judge first", "binary"),
    "youngest_in_batch": ("Youngest of those sworn in the same day", "binary"),
}


def small_factors(c):
    """Exploratory screen. Each factor is added, alone, to years left and calendar year."""
    c = controls(c).copy()
    c["parent_size"] /= 100
    c["dest_size"] /= 100
    half = c.year <= c.year.median()
    rows = []
    for column, (label, kind) in FACTORS.items():
        # Years to CJ and age at appointment determine years left between them; adjust for year only there.
        base = ["year_c"] if column in ("years_left", "age_hc", "years_to_cj") else CONTROLS
        columns = list(dict.fromkeys([column, *base]))
        fit = logit_fit(c.sc, c[columns])
        row = {"factor": label, "key": column, "kind": kind, **odds(fit, column)}
        if kind == "binary":
            yes, no = c[c[column] == 1], c[c[column] == 0]
            row["with"], row["without"] = wilson(yes.sc.sum(), len(yes)), wilson(no.sc.sum(), len(no))
        for name, part in (("early", c[half]), ("late", c[~half])):
            try:
                row[name] = odds(logit_fit(part.sc, part[columns]), column)["or"]
            except Exception:
                row[name] = None
        rows.append(row)
    for row, q in zip(rows, multipletests([r["p"] for r in rows], method="fdr_bh")[1]):
        row["q"] = float(q)
    return rows


def adjusted_together(c):
    c = controls(c).copy()
    c["dest_size"] /= 100
    columns = ["years_left", "year_c", "parent_on_collegium", "parent_on_sc", "dest_size", "same_region", "service",
               "female"]
    fit = logit_fit(c.sc, c[columns])
    return [{"key": k, **odds(fit, k)} for k in columns]


def puisne_transfers(j, stints, sc):
    """Yearly risk of elevation for judges moved as ordinary judges, with the move counted only from when it
    happens (this avoids crediting moved judges with the years they had to survive to be moved)."""
    p = panel(j, stints, sc)
    p["moved_now"] = ((p.away == 1) & (p.is_cj == 0)).astype(int)
    x = p[["moved_now", "is_cj", "yrs_left", "under_2y", "over_6y", "log_ai_rank", "log_phc_rank", "tenure"]]
    fit = logit_fit(p.y1, x, groups=p.id)
    return {"person_years": int(len(p)), "judges": int(p.id.nunique()), "elevations": int(p.y1.sum()),
            "moved_person_years": int(p.moved_now.sum()), **odds(fit, "moved_now")}


def landmark_second_court(c, spells):
    """Among those still Chief Justice and not yet elevated a year on: had they been moved to a second court?"""
    perm = spells[spells.acting == 0]
    rows = []
    for r in c.itertuples():
        mark = r.start + pd.DateOffset(years=1)
        if r.sc_date <= mark or r.years_left < 1:
            continue
        courts = perm[(perm.person == r.person) & (perm.start <= mark)].court.nunique()
        rows.append((courts > 1, r.sc))
    d = pd.DataFrame(rows, columns=["second", "sc"])
    out = {str(k): wilson(g.sc.sum(), len(g)) for k, g in d.groupby("second")}
    out["p"] = float(fisher_exact(pd.crosstab(d.second, d.sc))[1])
    return out


def final_court(c, spells):
    """Descriptive only: the court each elevated Chief Justice headed last, against all first appointments."""
    perm = spells[spells.acting == 0]
    last = [perm[(perm.person == r.person) & (perm.start < r.sc_date)].court.iloc[-1]
            for r in c[c.sc == 1].itertuples()]
    moved = sum(a != b for a, b in zip(last, c[c.sc == 1].court))
    counts, firsts = pd.Series(last).value_counts(), c.court.value_counts()
    return {"changed_court": int(moved), "elevated": len(last),
            "rows": [{"court": k, "elevated_from": int(v), "first_appointments": int(firsts.get(k, 0))}
                     for k, v in counts.items()]}


def recording_sensitivity(audit_, j, stints):
    """If non-elevated judges' moves are under-recorded as their Chief Justice postings are, how would the
    same-stage comparison change?"""
    from tracker import paths

    factor = audit_["posting_recorded_elevated"]["rate"] / audit_["posting_recorded_others"]["rate"]
    out = []
    for years in (3, 6, 9):
        rows = {r["moved"]: r for r in paths.transfers(paths.cohort(j, stints), stints) if r["years"] == years}
        a = round(rows[True]["judges"] * rows[True]["reached_sc"])       # moved, elevated
        b = rows[True]["judges"] - a                                      # moved, not
        cc = round(rows[False]["judges"] * rows[False]["reached_sc"])
        d = rows[False]["judges"] - cc
        extra = min(d, b * (factor - 1))
        out.append({"years": years, "moved": rows[True]["reached_sc"], "unmoved": rows[False]["reached_sc"],
                    "moved_corrected": float(a / (a + b + extra)), "unmoved_corrected": float(cc / (cc + d - extra))})
    return out


def audit(j, stints, spells):
    """How complete are the biography-based records, and is that even-handed?"""
    perm = spells[(spells.acting == 0) & (spells.jid >= 0) & spells.start.dt.year.between(FIRST, LAST)]
    out = {}
    original = pd.read_csv(RAW / "tcpd.csv")
    has_cj = set(original[original.Position == "Chief Justice"].ID)
    for name, elevated in (("elevated", True), ("others", False)):
        ids = perm.jid[perm.jid.map(j.sc_appointed.notna()) == elevated]
        out[f"cj_recorded_{name}"] = wilson(sum(j.id[i] in has_cj for i in ids.unique()), ids.nunique())
        away = perm[perm.jid.isin(ids) & (perm.court != perm.parent_hc)]
        seen = [((stints.id == j.id[r.jid]) & (stints.current_hc == r.court)).any() for r in away.itertuples()]
        out[f"posting_recorded_{name}"] = wilson(sum(seen), len(seen))
    cohort = j[j.appointed.dt.year.between(1993, 2008)]
    fields = {"LLB_Institutition": "Law college", "Enrollment_Year": "Year enrolled at the Bar",
              "State_Birth": "Birth state", "Source_of_Recruitment": "Bar or service", "DOB": "Birth date"}
    out["biography"] = []
    for column, label in fields.items():
        filled = original.groupby("ID")[column].apply(lambda s: s.notna().any())
        have = cohort.id.map(filled).fillna(False).astype(float)
        out["biography"].append({"field": label, "elevated": float(have[cohort.sc_appointed.notna()].mean()),
                                 "others": float(have[cohort.sc_appointed.isna()].mean())})
    return out


def main():
    warnings.filterwarnings("ignore")
    j, stints, sc = load_history()
    c, spells = chief_justices(j, stints, sc)
    share = c.sc.mean()
    n_court = c.court.value_counts()
    typical = float(n_court[n_court >= MIN_CELL].median())
    bins = pd.cut(c.years_left, [-99, 1, 2, 3, 4, 6, 99],
                  labels=["1 or less", "1 to 2", "2 to 3", "3 to 4", "4 to 6", "over 6"])
    checked = audit(j, stints, spells)
    without_sikkim = court_effects(c[c.court != "Sikkim"])
    results = {
        "window": [FIRST, LAST],
        "sample": {"chief_justices": int(len(c)), "elevated": int(c.sc.sum()), "rate": float(share),
                   "linked": float((c.jid >= 0).mean()), "dob_known": float(c.dob_known.mean()),
                   "dob_known_elevated": float(c[c.sc == 1].dob_known.mean()),
                   "dob_known_others": float(c[c.sc == 0].dob_known.mean()), "away": float(c.away.mean())},
        "audit": checked,
        "courts_without_sikkim": without_sikkim,
        "final_court": final_court(c, spells),
        "sensitivity": recording_sensitivity(checked, j, stints),
        "years_left": [{"group": str(k), **wilson(g.sc.sum(), len(g))} for k, g in c.groupby(bins, observed=True)],
        "courts": court_effects(c),
        "courts_dob_known": court_effects(c[c.dob_known == 1]),
        "factors": small_factors(c),
        "factors_dob_known": small_factors(c[c.dob_known == 1]),
        "together": adjusted_together(c),
        "transfers": puisne_transfers(j, stints, sc),
        "second_court": landmark_second_court(c, spells),
        # Smallest gap (vs. everyone else) detectable with 80% power at the 5% level for a typical court.
        "detectable_gap": float(2.8 * np.sqrt(share * (1 - share) * (1 / typical + 1 / (len(c) - typical)))),
        "typical_court_n": typical,
    }
    (OUT / "results.json").write_text(json.dumps(results, indent=1))
    return results


if __name__ == "__main__":
    r = main()
    print(json.dumps({k: r[k] for k in ("sample", "audit", "years_left", "transfers", "second_court",
                                        "detectable_gap", "typical_court_n", "together")}))
    print(json.dumps({k: r[k] for k in ("final_court", "sensitivity", "second_court")}))
    for k in ("courts", "courts_dob_known", "courts_without_sikkim"):
        print(k, r[k]["permutation_p"], r[k]["lr"], r[k]["df"])
        for x in r[k]["rows"]:
            print(f"  {x['court']:24} {x['k']:3}/{x['n']:3} {x['rate']:.0%} OR {x['or']:.2f} [{x['lo']:.2f},{x['hi']:.2f}] p {x['p']:.3f} q {x['q']:.2f} yl {x['median_years_left']:.1f}")
    for k in ("factors", "factors_dob_known"):
        print(k)
        for x in r[k]:
            extra = f" {x['with']['rate']:.0%}({x['with']['n']}) vs {x['without']['rate']:.0%}({x['without']['n']})" if "with" in x else ""
            print(f"  {x['key']:20} OR {x['or']:.2f} [{x['lo']:.2f},{x['hi']:.2f}] p {x['p']:.4f} q {x['q']:.3f} early {x['early'] and round(x['early'],2)} late {x['late'] and round(x['late'],2)}{extra}")
