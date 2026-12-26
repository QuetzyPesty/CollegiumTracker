import json

import pandas as pd
import pytest

from tracker import collect, common, history
from tracker.features import COLUMNS, snapshot


@pytest.mark.parametrize("raw, expected", [
    ("Punjab and Haryana High Court", "Punjab & Haryana"),
    ("High Court of Judicature at Hyderabad for the State of Telangana and the State of Andhra Pradesh",
     "Andhra Pradesh"),
    ("Odisha", "Orissa"),
    ("Bar (direct)", None),
])
def test_court_names(raw, expected):
    assert common.court(raw) == expected


def test_one_shared_word_is_not_the_same_person():
    assert not common.same_full_name("K.V. Aravind", "Aravind Kumar")
    assert common.same_full_name("Ashwani Kumar Mishra", "Justice Ashwani Kumar Mishra")


@pytest.mark.parametrize("a, b, same", [
    ("Mr. Justice G.S. Singhvi, ACJ", "Ganpat Singh Singhvi", True),
    ("Thiru. Justice P. Sathasivam", "Palanisamy Sathasivam", True),
    ("Justice A.K. Sikri", "Palanisamy Sathasivam", False),
])
def test_initials_match(a, b, same):
    assert common.surname_and_initials(a, b) is same


@pytest.mark.parametrize("raw, expected", [
    ("21.01.1961", "1961-01-21"), ("01.21.1961", "1961-01-21"),
    ("31.06.2006", "2006-06-30"), ("2021", None),
])
def test_history_dates(raw, expected):
    got = history.tcpd_date(raw)
    assert pd.isna(got) if expected is None else got == pd.Timestamp(expected)


def test_changed_source_fails_loudly():  # SPEC 11
    with pytest.raises(collect.SourceChanged):
        collect.parse_lawinc("<html><table><tr><th>Name</th></tr></table></html>")


def test_refresh_reports_differences():  # SPEC 11
    row = dict(name="A", appointed="2015-01-01", parent_hc="Delhi", current_hc="Delhi",
               retires="2030-01-01", cj_since=None)
    old = pd.DataFrame([row, {**row, "name": "B"}])
    new = pd.DataFrame([{**row, "current_hc": "Patna"}, {**row, "name": "C"}])
    added, removed, changed = collect.diff(old, new)
    assert (added, removed) == (["C"], ["B"])
    assert changed == [("A", "current_hc", "Delhi", "Patna")]


def test_snapshot_seniority_and_representation():
    t = pd.Timestamp("2020-01-01")
    pool = pd.DataFrame({
        "parent_hc": ["Delhi", "Delhi", "Patna"], "current_hc": ["Delhi", "Patna", "Patna"],
        "appointed": pd.to_datetime(["2010-01-01", "2012-01-01", "2011-01-01"]),
        "retires": pd.to_datetime(["2021-01-01", "2030-01-01", "2025-01-01"]),
        "female": [0, 1, 0], "service": [0, 0, 1],
        "cj_since": pd.to_datetime(["2019-01-01", None, None]),
    })
    sc = pd.DataFrame({"parent_hc": ["Delhi"], "sc_appointed": pd.to_datetime(["2015-01-01"]),
                       "sc_exit": pd.to_datetime(["2020-06-01"])})
    f = snapshot(pool, sc, t)
    assert f.ai_rank.tolist() == [1, 3, 2]
    assert f.phc_rank.tolist() == [1, 2, 1]
    assert f.is_cj.tolist() == [1, 0, 0]
    assert f.away.tolist() == [0, 1, 0]
    assert f.hc_sc_count.tolist() == [1, 1, 0]
    assert f.openings.iloc[0] == 34 - 1 + 1  # empty posts plus the one retirement due
    assert not f[COLUMNS].isna().any().any()


def test_outputs_are_complete_and_coherent():
    s = pd.read_csv(common.DATA / "scores.csv")
    courts = pd.read_csv(common.DATA / "courts.csv")
    bench = pd.read_csv(common.DATA / "sc_bench.csv")
    assert len(s) == courts.working.sum()  # SPEC 1
    assert not s[["name", "parent_hc", "retires", "appointed", "ais"]].isna().any().any()  # SPEC 2
    assert s["name"].is_unique
    assert not any(common.same_full_name(a, b) for a in s["name"] for b in bench["name"])
    for prefix in "pt":
        y1, y2, ever = (s[f"{prefix}_{h}"] for h in ("y1", "y2", "ever"))
        assert ((0 <= y1) & (y1 <= y2) & (y2 <= ever) & (ever <= 1)).all()
    report = json.loads((common.DATA / "model_report.json").read_text())  # SPEC 6
    for results in report["models"].values():
        for r in results.values():
            assert r["model"]["auc"] > r["baseline"]["auc"]


def test_failed_refresh_keeps_old_data_but_first_build_fails_loudly(monkeypatch):  # SPEC 11
    from tracker import bootstrap

    calls = []

    def broken(progress):
        calls.append(1)
        raise collect.SourceChanged("moved")

    monkeypatch.setattr(bootstrap, "build", broken)
    monkeypatch.setattr(bootstrap, "is_current", lambda: False)
    monkeypatch.setattr(bootstrap, "_failed", {"at": float("-inf"), "warning": None})
    monkeypatch.setattr(bootstrap, "usable", lambda: True)
    monkeypatch.setattr(bootstrap, "age_days", lambda: 30)
    assert "30 days old" in bootstrap.ensure()
    assert "30 days old" in bootstrap.ensure() and len(calls) == 1  # no retry on every page load
    monkeypatch.setattr(bootstrap, "usable", lambda: False)
    with pytest.raises(collect.SourceChanged):
        bootstrap.ensure()


@pytest.mark.parametrize("change", ["missing file", "older code", "old data"])
def test_data_from_an_earlier_version_is_rebuilt(tmp_path, monkeypatch, change):  # SPEC 12
    from datetime import date, timedelta

    from tracker import bootstrap

    monkeypatch.setattr(bootstrap, "DATA", tmp_path)
    for name in bootstrap.NEEDED:
        (tmp_path / name).write_text(json.dumps({"collected": date.today().isoformat()}))
    (tmp_path / "built_by.txt").write_text(common.code_version())
    assert bootstrap.is_current()
    if change == "missing file":
        (tmp_path / "paths.json").unlink()
    elif change == "older code":
        (tmp_path / "built_by.txt").write_text("something else")
    else:
        old = date.today() - timedelta(days=bootstrap.MAX_AGE_DAYS)
        (tmp_path / "asof.json").write_text(json.dumps({"collected": old.isoformat()}))
    assert not bootstrap.is_current()


@pytest.mark.parametrize("value, expected", [(1.9, "under 2"), (2.0, "under 2"), (2.1, "2 to 4"), (30, "over 9")])
def test_bands_include_their_upper_edge(value, expected):
    from tracker import paths
    assert paths.band(value, paths.YL_EDGES, paths.YL_NAMES) == expected


def test_thin_groups_are_not_quoted():
    from tracker import paths
    cell = dict(is_cj=0, years_left="2 to 4", judges=3)
    wide = dict(is_cj=0, years_left="2 to 4", judges=40)
    data = {"grid": {"fine": [{**cell, "seniority": "1-25"}], "coarse": [wide]}}
    got = paths.similar(data, 0, 3.0, 10)
    assert got["judges"] == 40 and not got["matched_on_seniority"]
    assert paths.similar(data, 1, 3.0, 10) is None


def test_breakdown_arithmetic_adds_up():  # SPEC 14
    import numpy as np
    s = pd.read_csv(common.DATA / "scores.csv").set_index("name")
    report = json.loads((common.DATA / "model_report.json").read_text())
    for h in ("y1", "y2", "ever"):
        f = pd.read_csv(common.DATA / f"factors_statistical_{h}.csv").set_index("name")
        built = 1 / (1 + np.exp(-(report["models"]["statistical"][h]["start"] + f.sum(axis=1))))
        shown = s.loc[built.index, f"p_{h}"]
        assert (shown - built > -1e-6).all()  # only ever raised by the shorter-horizon floor
        if h == "y1":
            assert np.allclose(shown, built, atol=1e-6)


def test_judges_who_share_a_name_get_distinct_labels():
    law = pd.DataFrame({"name": ["A Kumar", "A Kumar", "B Singh", "B Singh", "C Rao"],
                        "parent_hc": ["Patna", "Delhi", "Patna", "Patna", "Delhi"],
                        "appointed": ["2015-01-01", "2016-01-01", "2017-01-01", "2025-01-01", "2018-01-01"]})
    assert collect.distinct_names(law)["name"].tolist() == [
        "A Kumar (Patna)", "A Kumar (Delhi)", "B Singh (Patna, 2017)", "B Singh (Patna, 2025)", "C Rao"]


def test_court_odds_stay_finite_when_nobody_was_elevated():
    analysis = pytest.importorskip("study.analysis")
    x = pd.DataFrame({"here": [1] * 10 + [0] * 40})
    y = pd.Series([0] * 10 + [1, 0] * 20)
    got = analysis.firth(y, x, "here")
    assert 0 < got["lo"] < got["or"] < 1 and got["hi"] < float("inf")


def test_paper_numbers_match_the_results():  # SPEC 17
    r = json.loads((common.ROOT / "study" / "results.json").read_text())
    paper = common.ROOT / "study" / "paper.md"
    if not paper.exists():
        pytest.skip("the draft paper is kept locally")
    text = paper.read_text()
    assert f"{r['sample']['chief_justices']} judges" in text
    assert f"p = {r['courts']['permutation_p']:.3f}" in text
    for row in r["courts"]["rows"]:
        assert f"| {row['court']} | {row['k']}/{row['n']} |" in text
        assert 0 <= row["rate_lo"] <= row["rate"] + 1e-9 <= row["rate_hi"] + 1e-9 <= 1.01


@pytest.fixture(scope="module")
def ahead():
    from tracker import outlook
    report = json.loads((common.DATA / "model_report.json").read_text())
    scores = pd.read_csv(common.DATA / "scores.csv").set_index("name")
    return (outlook, *outlook.load(), pd.Timestamp(report["scored_on"]), scores)


def test_scoring_today_again_gives_the_published_chances(ahead):  # SPEC 19
    outlook, params, pool, bench, now, scores = ahead
    f = outlook.features(pool, bench, now, now)
    got = outlook.score(params, f).set_index(pool.loc[f.index, "name"])
    for h in outlook.HORIZONS:
        assert got[h].to_numpy() == pytest.approx(scores.loc[got.index, f"p_{h}"].to_numpy(), abs=1e-6)


def test_scenarios_change_only_what_they_say(ahead):  # SPEC 19
    outlook, params, pool, bench, now, scores = ahead
    name = scores[scores.cj_since.isna() & (scores.yrs_left > 3)].index[0]
    plain = outlook.estimate(params, pool, bench, name, now, now)
    assert outlook.estimate(params, pool, bench, name, now, now, chief_from=now + pd.DateOffset(years=1)) == plain
    assert outlook.estimate(params, pool, bench, name, now, now, chief_from=now)["ever"] > plain["ever"]
    assert outlook.estimate(params, pool, bench, name, now + pd.DateOffset(years=40), now) is None
    path = outlook.trajectory(params, pool, bench, name, now)
    assert path.date.iloc[-1] < pd.Timestamp(scores.loc[name, "retires"])


def test_seat_forecast_names_only_judges_still_serving(ahead):  # SPEC 18
    outlook, params, pool, bench, now, _ = ahead
    seats = outlook.forecast(params, pool, bench, now)
    assert [s["date"] for s in seats] == sorted(s["date"] for s in seats)
    assert len({s["in_turn"] for s in seats}) == len(seats)  # nobody is given two seats
    retires = pool.set_index("name").retires
    for s in seats:
        assert (retires[s["top"]["name"]] > s["date"]).all()
        assert s["top"].p.is_monotonic_decreasing
        assert s["same_court"] is None or s["same_court"]["parent_hc"] == s["parent_hc"]


def test_time_machine_picks_are_ranked_and_complete():  # SPEC 20
    q = pd.read_csv(common.DATA / "backtest_picks.csv")
    for _, g in q.groupby(["kind", "horizon", "year"]):
        assert g["rank"].is_unique and set(range(1, 21)) <= set(g["rank"])
        assert ((g["rank"] <= 20) | (g.reached == 1)).all()
        assert g[g.reached == 1].sc_year.notna().all()
        assert (g[g.reached == 1].sc_year >= g[g.reached == 1].year).all()
