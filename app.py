"""Supreme Court elevation tracker. Builds its own data on first start (tracker/bootstrap.py)."""
import json

import pandas as pd
import plotly.express as px
import streamlit as st

from tracker import bootstrap
from tracker.common import DATA
from tracker.features import sanctioned_strength

st.set_page_config(page_title="Collegium Tracker", page_icon="⚖️", layout="wide")

MODELS = {"Statistical": ("statistical", "p"), "Decision trees": ("trees", "t")}
HORIZONS = {"Within 1 year": "y1", "Within 2 years": "y2", "Before retirement": "ever"}
BLUE, GREEN, RED = "#2f4b8f", "#2e7d32", "#c62828"
PLOT = {"displayModeBar": False}


@st.cache_resource(ttl=3600, show_spinner=False)
def ensure_data():
    """Shared by all visitors, so only one of them triggers a build."""
    if bootstrap.age_days() is not None and bootstrap.age_days() < bootstrap.MAX_AGE_DAYS:
        return None
    with st.status("Preparing the data. The first start takes about a minute.") as status:
        warning = bootstrap.ensure(status.write)
        status.update(label="Data ready", state="complete")
    return warning


try:
    warning = ensure_data()
except Exception as e:
    st.error(f"Could not build the data, because a source was unreachable or changed. "
             f"Reload to try again.\n\n`{type(e).__name__}: {e}`")
    st.stop()


def read(name, **kwargs):
    path = DATA / name
    return pd.read_csv(path, **kwargs) if path.exists() else None


@st.cache_data
def load(stamp):
    scores = read("scores.csv", parse_dates=["appointed", "retires", "cj_since", "permanent"])
    bench = read("sc_bench.csv", parse_dates=["appointed", "retires"])
    courts = read("courts.csv")
    report = json.loads((DATA / "model_report.json").read_text())
    asof = json.loads((DATA / "asof.json").read_text())
    community = read("community.csv")  # optional, hand-maintained
    return scores, bench, courts, report, asof, community, read("judgments_current.csv")


@st.cache_data
def factors(kind, horizon, stamp):
    return read(f"factors_{kind}_{horizon}.csv").set_index("name")


STAMP = (DATA / "model_report.json").stat().st_mtime
scores, bench, courts, report, asof, community, judgment_counts = load(STAMP)
today = pd.Timestamp(report["scored_on"])
strength = sanctioned_strength(today)

# Streamlit forgets a widget's value when its page is not shown; re-assigning keeps it.
for key in list(st.session_state):
    if key.startswith("keep_"):
        st.session_state[key] = st.session_state[key]


def pct(x):
    return "<1%" if x < 0.01 else f"{x:.0%}"


def ranked(horizon):
    return scores.sort_values(f"{prefix}_{horizon}", ascending=False)


def open_judge(name):
    st.session_state.keep_judge = name
    st.switch_page(PAGES["judge"])


def horizon_picker(key, label="Time frame"):
    st.session_state.setdefault(key, "Within 2 years")
    choice = st.segmented_control(label, list(HORIZONS), key=key, required=True)
    return choice, HORIZONS[choice]


def chances(j):
    for col, (label, h) in zip(st.columns(3), HORIZONS.items()):
        col.metric(label, pct(j[f"{prefix}_{h}"]), border=True)


def facts(j):
    known = None if community is None else community[community["name"] == j["name"]]
    cj = j.cj_since.strftime("%d %b %Y") if pd.notna(j.cj_since) else ("Acting" if j.acting_cj else "No")
    rows = {
        "Parent High Court": j.parent_hc,
        "Sitting at": j.current_hc,
        "All-India seniority": f"{j.ais}",
        "Seniority in parent High Court": f"{int(j.phc_rank)}",
        "First appointed": j.appointed.strftime("%d %b %Y"),
        "Made permanent": j.permanent.strftime("%d %b %Y") if pd.notna(j.permanent) else
                          ("Still Additional" if j.additional else "Unknown"),
        "Retires (High Court)": j.retires.strftime("%d %b %Y"),
        "Chief Justice since": cj,
        "Gender": "Woman" if j.female else "Man",
        "Came from": j.source if pd.notna(j.source) else "Unknown",
        "Caste / community": f"{known.community.iloc[0]} ([source]({known.source_url.iloc[0]}))"
                             if known is not None and len(known) else "Not recorded",
    }
    if judgment_counts is not None:
        hit = judgment_counts[judgment_counts["name"] == j["name"]]
        if len(hit):
            r = hit.iloc[0]
            rows[f"Judgments and orders in {r.year}"] = (
                f"{r.judgments:,}, more than {r.percentile:.0%} of matched judges at the same court "
                "(not used in the estimate)")
        else:
            rows["Judgments and orders"] = "Unknown"
    return "\n".join(f"- **{k}:** {v}" for k, v in rows.items())


def bar(x, y, height, **kwargs):
    fig = px.bar(x=x, y=y, orientation="h", **kwargs)
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=8, b=0), showlegend=False)
    fig.update_yaxes(categoryorder="array", categoryarray=list(y), title="", automargin=True)
    fig.update_xaxes(fixedrange=True)
    fig.update_yaxes(fixedrange=True)
    return fig


def overview():
    st.title("⚖️ Collegium Tracker")
    st.caption("Which sitting High Court judges are likeliest to reach the Supreme Court of India. "
               "Estimates from public records, not a judgment of merit, and not official.")
    leaving = bench[(bench.retires > today) & (bench.retires <= today + pd.DateOffset(years=1))]
    upcoming = bench[bench.retires > today].sort_values("retires")
    a, b, c, d = st.columns(4)
    a.metric("Sitting High Court judges", f"{len(scores):,}", border=True)
    b.metric("Supreme Court seats filled", f"{len(bench)} of {strength}", border=True)
    c.metric("Retiring from it within a year", len(leaving), border=True)
    d.metric("Next retirement", upcoming.retires.iloc[0].strftime("%d %b %Y") if len(upcoming) else "None",
             border=True)

    st.subheader("Leading candidates")
    label, h = horizon_picker("keep_overview_horizon")
    top = ranked(h).head(12).iloc[::-1]
    fig = bar(top[f"{prefix}_{h}"] * 100, top["name"], 440, text=[pct(v) for v in top[f"{prefix}_{h}"]],
              color_discrete_sequence=[BLUE], labels={"x": f"Estimated chance, {label.lower()} (%)"})
    st.plotly_chart(fig, config=PLOT)
    left, right = st.columns([3, 1], vertical_alignment="bottom")
    pick = left.selectbox("Look one up", ranked(h)["name"], index=None, placeholder="Type a judge's name")
    if right.button("Open profile", disabled=pick is None, width="stretch"):
        open_judge(pick)
    st.info("High percentages have run optimistic in testing. Read them as a ranking first. "
            "The Method page shows how often they came true.")


def rankings():
    st.header("All judges")
    a, b = st.columns([3, 2])
    query = a.text_input("Search by name", key="keep_query")
    with b:
        label, h = horizon_picker("keep_rank_horizon", "Rank by")
    with st.expander("Filters"):
        a, b = st.columns(2)
        court_pick = a.multiselect("Parent High Court", sorted(scores.parent_hc.unique()), key="keep_courts")
        min_years = b.slider("At least this many years before retirement", 0.0, 10.0, step=0.5, key="keep_years")
        only_women = a.checkbox("Women only", key="keep_women")
        only_cj = b.checkbox("Chief Justices only", key="keep_cj")

    view = ranked(h)
    if court_pick:
        view = view[view.parent_hc.isin(court_pick)]
    if only_women:
        view = view[view.female == 1]
    if only_cj:
        view = view[view.cj_since.notna()]
    if query:
        view = view[view["name"].str.contains(query.strip(), case=False, regex=False)]
    view = view[view.yrs_left >= min_years]

    table = pd.DataFrame({
        "Judge": view["name"],
        **{name: view[f"{prefix}_{k}"] * 100 for name, k in HORIZONS.items()},
        "Parent HC": view.parent_hc,
        "Sitting at": view.current_hc,
        "Seniority": view.ais,
        "Years left": view.yrs_left.round(1),
        "Chief Justice": view.cj_since.notna(),
        "Gender": view.female.map({1: "Woman", 0: "Man"}),
        "From": view.source.fillna("Unknown"),
    })
    st.write(f"{len(view)} of {len(scores)} judges")
    config = {name: st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100)
              for name in HORIZONS}
    config["Judge"] = st.column_config.TextColumn(pinned=True)
    picked = st.dataframe(table, hide_index=True, width="stretch", height=520, column_config=config,
                          on_select="rerun", selection_mode="single-row").selection.rows
    a, b = st.columns(2)
    if picked and picked[0] < len(view):
        name = view["name"].iloc[picked[0]]
        if a.button(f"Open {name}", type="primary"):
            open_judge(name)
    else:
        a.caption("Tick a row to open that judge's profile.")
    b.download_button("Download this list (CSV)", table.to_csv(index=False), "elevation_estimates.csv")


def judge():
    names = ranked("y2")["name"].tolist()
    wanted = st.query_params.get("judge")
    if "keep_judge" not in st.session_state and wanted in names:
        st.session_state.keep_judge = wanted
    if st.session_state.get("keep_judge") not in names:
        st.session_state.keep_judge = names[0]
    picked = st.selectbox("Judge", names, key="keep_judge")
    st.query_params["judge"] = picked  # makes the address shareable
    j = scores[scores["name"] == picked].iloc[0]
    st.header(picked)
    st.caption(f"{j.parent_hc} · sitting at {j.current_hc} · {j.yrs_left:.1f} years to retirement")
    chances(j)
    left, right = st.columns([2, 3])
    with left:
        st.subheader("Record")
        st.markdown(facts(j))
    with right:
        st.subheader("What moves the estimate")
        _, h = horizon_picker("keep_explain", "Explain")
        row = factors(kind, h, STAMP).loc[picked]
        row = row[row.abs() > 0.02].sort_values()
        fig = bar(row.values, row.index, 400, color=["Raises" if v > 0 else "Lowers" for v in row.values],
                  color_discrete_map={"Raises": GREEN, "Lowers": RED},
                  labels={"x": "Lowers  ←  effect against the average judge  →  Raises"})
        st.plotly_chart(fig, config=PLOT)
        st.caption("Factors overlap (seniority and Chief Justice status move together), so read them as "
                   "how the model weighs this judge, not as causes.")
    st.caption("Sources: [Law Inc](https://law-inc.in/all-india-seniority.html) (seniority, retirement), "
               "[OneCourt](https://onecourt.in/High_Court_Judges) (permanent date, Bar or Service), "
               "[eCourts open data](https://github.com/vanga/indian-high-court-judgments) (judgment counts, "
               "CC-BY-4.0: uploaded records, not an official disposal rate; some courts are missing).")


def compare():
    st.header("Compare two judges")
    names = ranked("y2")["name"].tolist()
    a, b = st.columns(2)
    picks = [a.selectbox("First judge", names, index=0), b.selectbox("Second judge", names, index=1)]
    for col, name in zip((a, b), picks):
        j = scores[scores["name"] == name].iloc[0]
        for label, h in HORIZONS.items():
            col.metric(label, pct(j[f"{prefix}_{h}"]), border=True)
        col.markdown(facts(j))


def high_courts():
    st.header("High Courts on the Supreme Court")
    parents = scores.parent_hc.value_counts()
    t = courts.set_index("court")
    t["judges from this HC"] = parents.reindex(t.index).fillna(0).astype(int)
    t["on Supreme Court"] = bench.parent_hc.value_counts().reindex(t.index).fillna(0).astype(int)
    t["proportional share"] = (t["judges from this HC"] / len(scores) * strength).round(1)
    t["gap"] = (t["on Supreme Court"] - t["proportional share"]).round(1)
    gap = t.gap.sort_values(ascending=False)
    fig = bar(gap.values, gap.index, 620, color=["Above" if v > 0 else "Below" for v in gap.values],
              color_discrete_map={"Above": BLUE, "Below": RED},
              labels={"x": "Seats above or below a proportional share"})
    st.plotly_chart(fig, config=PLOT)
    best = ranked("y2").groupby("parent_hc", sort=False).first()
    t["leading candidate"] = best["name"]
    t["their 2-year chance"] = best[f"{prefix}_y2"].map(pct)
    t = t.rename(columns={"sanctioned": "sanctioned HC posts", "working": "judges sitting there"})
    st.dataframe(t.rename_axis("High Court").sort_values("gap").rename(columns={"gap": "above (+) or below (-)"}),
                 width="stretch", column_config={"_index": st.column_config.Column(pinned=True)})
    st.caption("Proportional share is this tracker's yardstick (share of sitting High Court judges times "
               "Supreme Court strength). It is not an official quota.")


def collegium():
    st.header("Collegium and vacancies")
    serving = bench.sort_values(["appointed", "rank"])
    st.subheader("Current collegium for Supreme Court appointments")
    st.dataframe(serving.head(5)[["name", "parent_hc", "appointed", "retires"]].rename(columns={
        "name": "Judge", "parent_hc": "Parent HC", "appointed": "On Supreme Court since", "retires": "Retires"}),
        hide_index=True, width="stretch",
        column_config={c: st.column_config.DateColumn(format="DD MMM YYYY")
                       for c in ("On Supreme Court since", "Retires")})
    st.subheader("Retirements in the next three years")
    window = bench[(bench.retires > today) & (bench.retires <= today + pd.DateOffset(years=3))]
    rows = []
    for r in window.sort_values("retires").itertuples():
        after = serving[serving.retires > r.retires].head(5)
        rows.append({"Date": r.retires, "Retiring": r.name,
                     "Parent HC": r.parent_hc if pd.notna(r.parent_hc) else "Bar",
                     "Collegium just after": ", ".join(after["name"].str.replace("Justice ", "")),
                     "Their parent HCs": ", ".join(after.parent_hc.fillna("Bar"))})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"Date": st.column_config.DateColumn(format="DD MMM YYYY")})
    st.caption("Future collegiums assume no early exits; judges appointed later would be junior to these.")


def method():
    st.header("How well it has worked")
    results = report["models"][kind]
    st.write("Each test year is scored by a model that saw only earlier outcomes.")
    lines = []
    for label, h in HORIZONS.items():
        r = results[h]
        for who, key in ((f"{model_name} model", "model"), ("Seniority only", "baseline")):
            m = r[key]
            lines.append({"Question": label, "Method": who,
                          "Test years": f"{r['test_years'][0]}–{r['test_years'][-1]}",
                          "Elevated judges found in top 20": f"{m['found_in_top20']:.0%}",
                          "Found in top 50": f"{m['found_in_top50']:.0%}",
                          "Ranking score (AUC, 0.5 = chance)": f"{m['auc']:.3f}"})
    st.dataframe(pd.DataFrame(lines), hide_index=True, width="stretch")
    st.subheader("Does a stated chance come true that often?")
    label, h = horizon_picker("keep_method_horizon")
    cal = pd.DataFrame(results[h]["calibration"])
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
""")


PAGES = {
    "overview": st.Page(overview, title="Overview", icon="⚖️", default=True),
    "rankings": st.Page(rankings, title="Rankings", url_path="rankings"),
    "judge": st.Page(judge, title="Judge", url_path="judge"),
    "compare": st.Page(compare, title="Compare", url_path="compare"),
    "courts": st.Page(high_courts, title="High Courts", url_path="high-courts"),
    "collegium": st.Page(collegium, title="Collegium", url_path="collegium"),
    "method": st.Page(method, title="Method", url_path="method"),
}
page = st.navigation(list(PAGES.values()), position="top")

st.session_state.setdefault("keep_model", "Statistical")
model_name = st.sidebar.radio("Model", list(MODELS), key="keep_model",
                              help="Both are tested on the Method page.")
kind, prefix = MODELS[model_name]
st.sidebar.caption(f"Data collected {asof['collected']}. Refreshes when a week old.")
if warning:
    st.warning(warning)

page.run()

st.divider()
st.caption("Non-commercial project. History: “TCPD Judiciary (TCPD-IJD), 1950–2021”, Trivedi Centre for "
           "Political Data, Ashoka University (no endorsement implied), and Wikipedia's lists of Supreme "
           "Court judges.")
