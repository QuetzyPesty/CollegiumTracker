"""Fit elevation models on yearly snapshots, test them on later years, score today's judges.

Two model kinds: "statistical" (logistic regression, the default) and "trees" (gradient boosting).

A row is "judge J serving on 1 January of year T"; the label says whether J reached the
Supreme Court within one year, two years, or ever.
"""
import json
from datetime import date

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.preprocessing import StandardScaler

from . import paths
from .common import DATA, code_version
from .features import COLUMNS, FACTORS, bench_at, sanctioned_strength, snapshot

FIRST_YEAR = 1998       # collegium system settled (Third Judges case)
LAST_SNAPSHOT = 2022    # TCPD was collected in 2022-23; later snapshots are incomplete
EVER_LAST_TRAIN = 2015  # judges serving then have essentially all resolved
HORIZONS = {"y1": 1, "y2": 2, "ever": None}
BASELINE = ["log_ai_rank", "log_phc_rank", "tenure"]


def load_history():
    dates = ["appointed", "dob", "retires", "exit", "cj_since", "sc_appointed"]
    j = pd.read_csv(DATA / "history_judges.csv", parse_dates=dates)
    stints = pd.read_csv(DATA / "history_stints.csv", parse_dates=["start"])
    sc = pd.read_csv(DATA / "sc_history.csv", parse_dates=["sc_appointed", "sc_exit", "hc_appointed"])
    return j, stints, sc


def panel(j, stints, sc):
    frames = []
    for year in range(FIRST_YEAR, LAST_SNAPSHOT + 1):
        t = pd.Timestamp(year, 1, 1)
        pool = j[(j.appointed <= t) & (j.exit > t) & ~(j.sc_appointed <= t)].copy()
        now = stints[stints.start <= t].sort_values("start").groupby("id").current_hc.last()
        pool["current_hc"] = pool.id.map(now).fillna(pool.parent_hc)
        f = snapshot(pool, sc, t)
        f["id"], f["year"], f["dob_known"] = pool.id, year, pool.dob_known
        for name, years in HORIZONS.items():
            end = t + pd.DateOffset(years=years) if years else pd.Timestamp.max
            f[name] = ((pool.sc_appointed > t) & (pool.sc_appointed <= end)).astype(int)
        frames.append(f)
    return pd.concat(frames, ignore_index=True)


def fit(train, label, columns=COLUMNS, kind="statistical"):
    x, y = train[columns].to_numpy(float), train[label]
    if kind == "trees":
        model = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.03, max_iter=150,
                                               min_samples_leaf=100, random_state=0).fit(x, y)
        return None, model, columns
    scaler = StandardScaler().fit(x)
    model = LogisticRegression(C=0.5, max_iter=5000).fit(scaler.transform(x), y)
    return scaler, model, columns


def predict(fitted, frame):
    scaler, model, columns = fitted
    x = frame[columns].to_numpy(float)
    return model.predict_proba(x if scaler is None else scaler.transform(x))[:, 1]


def logit(p):
    p = np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def calibrator(predicted, outcome):
    """Correct over- or under-confidence using predictions made on years the model had not seen."""
    m = LogisticRegression(C=1e6, max_iter=5000).fit(logit(predicted).reshape(-1, 1), outcome)
    def correct(p):
        return m.predict_proba(logit(p).reshape(-1, 1))[:, 1]

    # log-odds after correction = slope * before + constant
    correct.slope, correct.const = float(m.coef_[0][0]), float(m.intercept_[0])
    return correct


def evaluate(test):
    """Ranking quality over several test snapshots, each scored by a model trained on the past."""
    def top(score, n):
        hit = test.sort_values(score, ascending=False).groupby("year").head(n)
        return float(hit.label.sum() / test.label.sum())

    out = {}
    for score in ("model", "baseline"):
        out[score] = {
            "auc": float(roc_auc_score(test.label, test[score])),
            "avg_precision": float(average_precision_score(test.label, test[score])),
            "brier": float(brier_score_loss(test.label, test[score])),
            "found_in_top20": top(score, 20),
            "found_in_top50": top(score, 50),
        }
    bins = pd.cut(test.model, [0, .01, .03, .1, .2, .4, 1], include_lowest=True)
    out["calibration"] = [
        {"predicted": float(g.model.mean()), "actual": float(g.label.mean()), "rows": int(len(g))}
        for _, g in test.groupby(bins, observed=True)
    ]
    out["elevations"], out["rows"] = int(test.label.sum()), int(len(test))
    out["base_rate"] = float(test.label.mean())
    return out


def backtest(p, label, kind):
    tests = []
    if label == "ever":
        splits = [(p.year <= 2006, p.year == y) for y in (2009, 2012, 2015)]
    else:
        # Only outcomes already observed on 1 January of the test year are used for training.
        splits = [(p.year <= y - HORIZONS[label], p.year == y) for y in range(2008, LAST_SNAPSHOT + 1)]
    for train_mask, test_mask in splits:
        train, test = p[train_mask], p[test_mask].copy()
        test["raw"] = predict(fit(train, label, kind=kind), test)
        test["baseline"] = predict(fit(train, label, BASELINE), test)
        test["label"] = test[label]
        tests.append(test)
    test = pd.concat(tests)
    # Each year is corrected using the other test years only.
    test["model"] = test.raw
    for year in test.year.unique():
        other, here = test.year != year, test.year == year
        test.loc[here, "model"] = calibrator(test.raw[other], test.label[other])(test.raw[here])
    result = evaluate(test)
    result["birth_date_known_only"] = evaluate(test[test.dob_known == 1])
    result["test_years"] = sorted(int(y) for y in test.year.unique())
    return result, calibrator(test.raw, test.label), test


def picks(test, j):
    """For the time machine: each test year's top 20, and everyone who was in fact elevated."""
    test = test.sort_values(["year", "model"], ascending=[True, False]).copy()
    test["rank"] = test.groupby("year").cumcount() + 1
    test = test[(test["rank"] <= 20) | (test.label == 1)]
    who = j.set_index("id")
    return pd.DataFrame({
        "year": test.year, "rank": test["rank"], "name": test.id.map(who["name"]),
        "parent_hc": test.id.map(who.parent_hc), "p": test.model, "reached": test.label,
        "sc_year": test.id.map(who.sc_appointed.dt.year),
    })


def current_pool():
    dates = ["appointed", "retires", "cj_since"]
    cur = pd.read_csv(DATA / "judges_current.csv", parse_dates=dates)
    cur["service"] = (cur.source == "Service").astype(int)
    return cur


def current_bench():
    b = pd.read_csv(DATA / "sc_bench.csv", parse_dates=["appointed", "retires"])
    return b.rename(columns={"appointed": "sc_appointed", "retires": "sc_exit"})


def contributions(fitted, frame):
    """How far each factor moves a judge's odds, compared with judges sitting today.

    Statistical model: its exact log-odds terms. Trees: swap the factor's values for those
    of other sitting judges and measure the average change."""
    scaler, model, columns = fitted
    if scaler is not None:
        z = scaler.transform(frame[columns].to_numpy(float))
        part = pd.DataFrame((z - z.mean(axis=0)) * model.coef_[0], columns=columns, index=frame.index)
        return pd.DataFrame({name: part[cols].sum(axis=1) for name, cols in FACTORS.items()})
    base = logit(predict(fitted, frame))
    others = frame[columns].sample(60, random_state=0).to_numpy(float)
    x, out = frame[columns].to_numpy(float), {}
    for name, cols in FACTORS.items():
        at = [columns.index(c) for c in cols]
        swapped = np.repeat(x, len(others), axis=0)
        swapped[:, at] = np.tile(others[:, at], (len(x), 1))
        moved = logit(model.predict_proba(swapped)[:, 1]).reshape(len(x), len(others))
        out[name] = base - moved.mean(axis=1)
    return pd.DataFrame(out, index=frame.index)


KINDS = {"statistical": "p", "trees": "t"}


def scenarios(fitted, correct, cur, bench, f, t):
    """The same judge under changed circumstances. These show how the model responds, not cause and effect."""
    made_cj = f.assign(is_cj=1, cj_years=0.0, away=1)  # Chief Justices are posted outside their parent court
    not_cj = f.assign(is_cj=0, cj_years=0.0)
    later = t + pd.DateOffset(years=1)
    still = cur[cur.retires > later]
    cases = {
        "Made Chief Justice today": made_cj[f.is_cj == 0],
        "If not a Chief Justice": not_cj[f.is_cj == 1],
        "One year from now, nothing else changed": snapshot(still, bench, later),
        "One more judge from the parent High Court on the Supreme Court": f.assign(
            hc_sc_count=f.hc_sc_count + 1, hc_gap=f.hc_gap - 1),
        "No parent High Court colleague on the collegium": f[f.collegium_same_hc == 1].assign(collegium_same_hc=0),
        "A parent High Court colleague on the collegium": f[f.collegium_same_hc == 0].assign(collegium_same_hc=1),
    }
    return {name: pd.Series(correct(predict(fitted, frame)), index=frame.index)
            for name, frame in cases.items() if len(frame)}


def main(today=None):
    t = pd.Timestamp(today or date.today())
    j, stints, sc = load_history()
    p = panel(j, stints, sc)
    cur = current_pool()
    bench = current_bench()
    f = snapshot(cur, bench, t)

    scores, report = cur.copy(), {"models": {}}
    changed, params, past = {}, {}, []
    for kind, prefix in KINDS.items():
        report["models"][kind] = {}
        for label in HORIZONS:
            last = EVER_LAST_TRAIN if label == "ever" else LAST_SNAPSHOT
            fitted = fit(p[p.year <= last], label, kind=kind)
            result, correct, test = backtest(p, label, kind)
            if label != "y1":
                past.append(picks(test, j).assign(kind=kind, horizon=label))
            scores[f"{prefix}_{label}"] = correct(predict(fitted, f))
            report["models"][kind][label] = result
            if kind == "statistical":
                result["coefficients"] = dict(zip(COLUMNS, map(float, fitted[1].coef_[0])))
            c = contributions(fitted, f) * correct.slope
            if kind == "statistical":
                # Exact: log-odds = this shared starting point + the judge's factor terms.
                result["start"] = float((logit(scores[f"{prefix}_{label}"]) - c.sum(axis=1)).median())
                changed[label] = scenarios(fitted, correct, cur, bench, f, t)
                scaler, fitted_model, _ = fitted  # enough to score a hypothetical judge in the app
                params[label] = {"mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
                                 "coef": fitted_model.coef_[0].tolist(),
                                 "intercept": float(fitted_model.intercept_[0]),
                                 "slope": correct.slope, "const": correct.const}
            c.insert(0, "name", cur["name"])
            c.to_csv(DATA / f"factors_{kind}_{label}.csv", index=False)
        # The horizons are fitted separately; keep the obvious ordering.
        scores[f"{prefix}_y2"] = scores[[f"{prefix}_y1", f"{prefix}_y2"]].max(axis=1)
        scores[f"{prefix}_ever"] = scores[[f"{prefix}_y2", f"{prefix}_ever"]].max(axis=1)

    # Keep the model's inputs beside each judge so the app can say what they were.
    scores = scores.join(f[[c for c in f.columns if c not in scores.columns]])
    rows = []
    for what in changed["y2"]:
        both = pd.DataFrame({label: changed[label][what] for label in HORIZONS})
        both["y2"] = both[["y1", "y2"]].max(axis=1)
        both["ever"] = both[["y2", "ever"]].max(axis=1)
        rows.append(both.assign(name=cur.loc[both.index, "name"], scenario=what))
    pd.concat(rows).to_csv(DATA / "scenarios.csv", index=False)
    paths.main(j, stints, p)
    (DATA / "model_params.json").write_text(json.dumps(params))
    pd.concat(past).to_csv(DATA / "backtest_picks.csv", index=False)
    scores.sort_values("p_y2", ascending=False).to_csv(DATA / "scores.csv", index=False)
    report.update(scored_on=str(t.date()), training_rows=int(len(p)),
                  sc_vacancies=max(0, sanctioned_strength(t) - len(bench_at(bench, t))))
    (DATA / "model_report.json").write_text(json.dumps(report, indent=1))
    (DATA / "built_by.txt").write_text(code_version())

    for kind, horizons in report["models"].items():
        for label, r in horizons.items():
            m, b = r["model"], r["baseline"]
            print(f"{kind:11} {label:4}: AUC {m['auc']:.3f} (seniority only {b['auc']:.3f}) | "
                  f"top20 {m['found_in_top20']:.0%} ({b['found_in_top20']:.0%}) | "
                  f"top50 {m['found_in_top50']:.0%} ({b['found_in_top50']:.0%}) | "
                  f"AUC birth-date-known {r['birth_date_known_only']['model']['auc']:.3f}")
            print("      predicted/actual:", [(round(c['predicted'], 2), round(c['actual'], 2)) for c in r["calibration"]])
    print("totals:", scores[[f"{a}_{b}" for a in "pt" for b in HORIZONS]].sum().round(1).to_dict())
    show = ["name", "parent_hc", "yrs_left", "ai_rank", "p_y1", "p_y2", "p_ever", "t_y2", "t_ever"]
    print(scores.sort_values("p_y2", ascending=False)[show].head(12).round(2).to_string(index=False))
    print(scores.sort_values("t_ever", ascending=False)[show].head(12).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
