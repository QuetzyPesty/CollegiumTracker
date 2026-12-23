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
    assert not s.duplicated(["name", "appointed"]).any()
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

    def broken(progress):
        raise collect.SourceChanged("moved")

    monkeypatch.setattr(bootstrap, "build", broken)
    monkeypatch.setattr(bootstrap, "age_days", lambda: 30)
    assert "30 days old" in bootstrap.ensure()
    monkeypatch.setattr(bootstrap, "age_days", lambda: None)
    with pytest.raises(collect.SourceChanged):
        bootstrap.ensure()
