"""Supreme Court elevation tracker. Reads the files written by update_data.py."""
import json

import pandas as pd
import plotly.express as px
import streamlit as st

from tracker.common import DATA
from tracker.features import sanctioned_strength

st.set_page_config(page_title="Collegium Tracker", page_icon="⚖️", layout="wide")

MODELS = {"Statistical (default)": ("statistical", "p"), "Decision trees": ("trees", "t")}
HORIZONS = {"Within 1 year": "y1", "Within 2 years": "y2", "Before retirement": "ever"}


@st.cache_data
def load(stamp):
    scores = pd.read_csv(DATA / "scores.csv", parse_dates=["appointed", "retires", "cj_since", "permanent"])
    bench = pd.read_csv(DATA / "sc_bench.csv", parse_dates=["appointed", "retires"])
    courts = pd.read_csv(DATA / "courts.csv")
    report = json.loads((DATA / "model_report.json").read_text())
    path = DATA / "community.csv"  # optional, hand-maintained
    community = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=["name", "community", "source_url"])
    asof = json.loads((DATA / "asof.json").read_text())
    return scores, bench, courts, report, community, asof


@st.cache_data
def factors(kind, horizon, stamp):
    return pd.read_csv(DATA / f"factors_{kind}_{horizon}.csv").set_index("name")


if not (DATA / "scores.csv").exists():
    st.error("No data yet. Run `python update_data.py` first.")
    st.stop()

STAMP = (DATA / "model_report.json").stat().st_mtime
scores, bench, courts, report, community, asof = load(STAMP)
today = pd.Timestamp(report["scored_on"])

st.title("⚖️ Collegium Tracker")
st.caption(f"Sitting High Court judges and their estimated chance of reaching the Supreme Court. "
           f"Data collected {asof['collected']}. Estimates from public records, not predictions of merit "
           f"and not official.")

model_name = st.sidebar.radio("Model", list(MODELS), help="Both are tested on the Accuracy tab.")
kind, prefix = MODELS[model_name]


def pct(x):
    return "<1%" if x < 0.01 else f"{x:.0%}"


tab_rank, tab_judge, tab_compare, tab_courts, tab_collegium, tab_accuracy = st.tabs(
    ["Rankings", "Judge", "Compare", "High Courts", "Collegium & vacancies", "Accuracy"])

with tab_rank:
    c1, c2, c3, c4 = st.columns([2, 2, 1, 1])
    horizon_label = c1.selectbox("Rank by", list(HORIZONS), index=1)
    court_pick = c2.multiselect("Parent High Court", sorted(scores.parent_hc.unique()))
    only_women = c3.checkbox("Women only")
    only_cj = c4.checkbox("Chief Justices only")
    c5, c6 = st.columns(2)
    query = c5.text_input("Search by name")
    min_years = c6.slider("At least this many years before retirement", 0.0, 10.0, 0.0, 0.5)

    view = scores
    if court_pick:
        view = view[view.parent_hc.isin(court_pick)]
    if only_women:
        view = view[view.female == 1]
    if only_cj:
        view = view[view.cj_since.notna()]
    if query:
        view = view[view["name"].str.contains(query, case=False, regex=False)]
    view = view[view.yrs_left >= min_years].sort_values(f"{prefix}_{HORIZONS[horizon_label]}", ascending=False)

    table = pd.DataFrame({
        "Judge": view["name"],
        "Parent HC": view.parent_hc,
        "Sitting at": view.current_hc,
        **{label: view[f"{prefix}_{h}"] * 100 for label, h in HORIZONS.items()},
        "All-India seniority": view.ais,
        "Years left": view.yrs_left.round(1),
        "Chief Justice": view.cj_since.notna(),
        "Gender": view.female.map({1: "Woman", 0: "Man"}),
        "From": view.source.fillna("Unknown"),
    })
    st.write(f"{len(view)} of {len(scores)} judges")
    st.dataframe(table, hide_index=True, width="stretch", height=560, column_config={
        label: st.column_config.NumberColumn(format="%.0f%%") for label in HORIZONS})
    st.download_button("Download this list (CSV)", table.to_csv(index=False), "elevation_estimates.csv")

names = scores.sort_values(f"{prefix}_y2", ascending=False)["name"].tolist()


def judgment_line(name):
    path = DATA / "judgments_current.csv"
    if not path.exists():
        return {}
    counts = pd.read_csv(path)
    hit = counts[counts["name"] == name]
    if not len(hit):
        return {"Judgments and orders": "Unknown"}
    r = hit.iloc[0]
    return {f"Judgments and orders in {r.year}": f"{r.judgments:,}, more than {r.percentile:.0%} of matched "
                                                 "judges at the same High Court (not used in the estimate)"}


def facts(j):
    known = community[community["name"] == j["name"]]
    cj = j.cj_since.strftime("%d %b %Y") if pd.notna(j.cj_since) else ("Acting" if j.acting_cj else "No")
    rows = {
        "Parent High Court": j.parent_hc,
        "Sitting at": j.current_hc,
        "All-India seniority": f"{j.ais}",
        "Seniority within parent High Court": f"{int(j.phc_rank)}",
        "First appointed": j.appointed.strftime("%d %b %Y"),
        "Made permanent": j.permanent.strftime("%d %b %Y") if pd.notna(j.permanent) else
                          ("Still Additional" if j.additional else "Unknown"),
        "Retires (High Court)": j.retires.strftime("%d %b %Y"),
        "Chief Justice since": cj,
        "Gender": "Woman" if j.female else "Man",
        "Came from": j.source if pd.notna(j.source) else "Unknown",
        "Caste / community": f"{known.community.iloc[0]} ([source]({known.source_url.iloc[0]}))"
                             if len(known) else "Not recorded (add sourced entries to data/community.csv: name,community,source_url)",
        **judgment_line(j["name"]),
    }
    return "\n".join(f"- **{k}:** {v}" for k, v in rows.items())


def factor_chart(name, horizon):
    row = factors(kind, horizon, STAMP).loc[name]
    row = row[row.abs() > 0.02].sort_values()
    fig = px.bar(x=row.values, y=row.index, orientation="h",
                 color=["Raises" if v > 0 else "Lowers" for v in row.values],
                 color_discrete_map={"Raises": "#2e7d32", "Lowers": "#c62828"},
                 labels={"x": "Effect on the odds, against the average sitting judge", "y": "", "color": ""})
    fig.update_layout(height=380, margin=dict(l=0, r=0, t=10, b=0))
    fig.update_yaxes(categoryorder="array", categoryarray=list(row.index))
    return fig


with tab_judge:
    picked = st.selectbox("Judge", names)
    j = scores[scores["name"] == picked].iloc[0]
    st.subheader(picked)
    for col, (label, h) in zip(st.columns(3), HORIZONS.items()):
        col.metric(label, pct(j[f"{prefix}_{h}"]))
    left, right = st.columns([2, 3])
    left.markdown(facts(j))
    with right:
        which = st.radio("Explain", ["Within 2 years", "Before retirement"], horizontal=True)
        st.plotly_chart(factor_chart(picked, HORIZONS[which]), width="stretch")
        st.caption("Factors overlap (seniority and Chief Justice status move together), so read them as "
                   "how the model weighs this judge, not as causes.")
    st.caption("Sources: [Law Inc](https://law-inc.in/all-india-seniority.html) (seniority, retirement), "
               "[OneCourt](https://onecourt.in/High_Court_Judges) (permanent date, Bar or Service), "
               "[eCourts open data](https://github.com/vanga/indian-high-court-judgments) (judgment counts, CC-BY-4.0: "
               "uploaded records, not an official disposal rate; coverage differs by court and Madhya Pradesh is missing).")

with tab_compare:
    a, b = st.columns(2)
    first = a.selectbox("First judge", names, index=0)
    second = b.selectbox("Second judge", names, index=1)
    for col, name in ((a, first), (b, second)):
        j = scores[scores["name"] == name].iloc[0]
        for label, h in HORIZONS.items():
            col.metric(label, pct(j[f"{prefix}_{h}"]))
        col.markdown(facts(j))

with tab_courts:
    seats = bench.parent_hc.value_counts()
    strength = sanctioned_strength(today)
    parents = scores.parent_hc.value_counts()
    by_court = courts.set_index("court")
    by_court["judges from this HC"] = parents
    by_court["on Supreme Court"] = seats.reindex(by_court.index).fillna(0).astype(int)
    by_court["proportional share"] = (by_court["judges from this HC"] / len(scores) * strength).round(1)
    by_court["above (+) or below (-) share"] = (by_court["on Supreme Court"] - by_court["proportional share"]).round(1)
    best = scores.sort_values(f"{prefix}_y2", ascending=False).groupby("parent_hc").first()
    by_court["leading candidate"] = best["name"]
    by_court["their 2-year chance"] = best[f"{prefix}_y2"].map(pct)
    by_court = by_court.rename(columns={"sanctioned": "sanctioned HC posts", "working": "judges sitting there"})
    st.dataframe(by_court.rename_axis("High Court").sort_values("above (+) or below (-) share"),
                 width="stretch", height=900)
    st.caption("Proportional share is this tracker's yardstick (share of sitting High Court judges times "
               "Supreme Court strength). It is not an official quota.")

with tab_collegium:
    serving = bench.sort_values(["appointed", "rank"])
    st.subheader("Current collegium for Supreme Court appointments")
    st.dataframe(serving.head(5)[["name", "parent_hc", "appointed", "retires"]].rename(columns={
        "name": "Judge", "parent_hc": "Parent HC", "appointed": "On Supreme Court since", "retires": "Retires"}),
        hide_index=True, width="stretch",
        column_config={c: st.column_config.DateColumn() for c in ("On Supreme Court since", "Retires")})
    st.write(f"Supreme Court: {len(bench)} sitting of {strength} posts.")
    st.subheader("Vacancies from retirements, next three years")
    rows = []
    for r in bench[(bench.retires > today) & (bench.retires <= today + pd.DateOffset(years=3))] \
            .sort_values("retires").itertuples():
        after = serving[serving.retires > r.retires].head(5)
        rows.append({"Date": r.retires.date(), "Retiring": r.name,
                     "Parent HC": r.parent_hc if pd.notna(r.parent_hc) else "Bar",
                     "Collegium just after": ", ".join(after["name"].str.replace("Justice ", "")),
                     "Their parent HCs": ", ".join(after.parent_hc.fillna("Bar"))})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("Future collegiums assume no early exits; judges appointed later would be junior to these.")

with tab_accuracy:
    st.subheader("How well this has worked on years the model had not seen")
    results = report["models"][kind]
    lines = []
    for label, h in HORIZONS.items():
        r = results[h]
        for who, key in ((model_name, "model"), ("Seniority only", "baseline")):
            m = r[key]
            lines.append({"Question": label, "Method": who,
                          "Test years": f"{r['test_years'][0]}–{r['test_years'][-1]}",
                          "Elevated judges found in top 20": f"{m['found_in_top20']:.0%}",
                          "Found in top 50": f"{m['found_in_top50']:.0%}",
                          "Ranking score (AUC, 0.5 = chance)": f"{m['auc']:.3f}"})
    st.dataframe(pd.DataFrame(lines), hide_index=True, width="stretch")
    st.subheader("Does a stated chance come true that often?")
    which = st.selectbox("Question", list(HORIZONS), index=1)
    cal = pd.DataFrame(results[HORIZONS[which]]["calibration"])
    st.dataframe(pd.DataFrame({"Average chance stated": cal.predicted.map(pct),
                               "Share actually elevated": cal.actual.map(pct), "Cases": cal.rows}),
                 hide_index=True, width="stretch")
    st.markdown("""
**Read the numbers with these limits**
- High estimates have run optimistic: check the last rows of the table above.
- Training history ends in 2022, the latest year the historical dataset covers completely.
- About 45% of past judges have no published birth date; their retirement date is assumed.
- The model knows nothing about judgments, integrity concerns, government objections or private consultations.
- Caste, religion and region within a state are not modelled.
- Judgment counts were tested as a predictor on 2014–2022 and did not improve the results, so they are not used.

History: TCPD Judiciary (TCPD-IJD), 1950–2021, Trivedi Centre for Political Data, Ashoka University
(non-commercial use), and Wikipedia's lists of Supreme Court judges.
""")
