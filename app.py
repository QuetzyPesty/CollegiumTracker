"""Supreme Court elevation tracker. Builds its own data on first start (tracker/bootstrap.py)."""
import hashlib
import html
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

# Hosting updates the files under a running server, which keeps the old `tracker` modules loaded while running
# the new app.py. Drop them when the code changes. This cannot live in `tracker` itself: that copy may be stale.
_code = hashlib.sha256(b"".join(p.read_bytes() for p in sorted((Path(__file__).parent / "tracker").glob("*.py"))))
if getattr(sys, "_tracker_code", None) != _code.hexdigest():
    for _name in [m for m in sys.modules if m == "tracker" or m.startswith("tracker.")]:
        del sys.modules[_name]
    sys._tracker_code = _code.hexdigest()

from tracker import bootstrap, outlook, paths
from tracker.common import DATA
from tracker.features import sanctioned_strength

st.set_page_config(page_title="Collegium Tracker", page_icon="⚖️", layout="wide")

MODELS = {"Statistical": ("statistical", "p"), "Decision trees": ("trees", "t")}
HORIZONS = {"Within 1 year": "y1", "Within 2 years": "y2", "Before retirement": "ever"}
BLUE, GREEN, RED = "#2f4b8f", "#2e7d32", "#c62828"
PLOT = {"displayModeBar": False}
STUDY = Path(__file__).parent / "study"  # a dated snapshot, committed with the paper
DISCLAIMER = ("This is a simple hypothetical math and stat exercise that deals in hypotheticals "
              "completely divorced from the real world.")
# Factor -> what it measures. The direction and size come from the model, never from this text.
MEANING = {
    "Years left before retiring": "High Court judges retire at 62, so this is how long there is for a "
                                  "vacancy to come up.",
    "All-India seniority": "Place among all sitting High Court judges by date of appointment (1 is most senior).",
    "Seniority within parent High Court": "Place among sitting judges who started in the same High Court.",
    "Years as a High Court judge": "Time since first appointment. It overlaps heavily with seniority, so the "
                                   "two are best read together.",
    "Chief Justice record": "Whether the judge is a Chief Justice, and for how long.",
    "Gender": "The judge's gender.",
    "Came from judicial service (not the Bar)": "Whether the judge was a lawyer or a district-court judge before.",
    "Serving outside parent High Court": "Chief Justices are normally posted outside their parent court, so "
                                         "this often travels with being one.",
    "Parent High Court's seats on the Supreme Court": "How many sitting Supreme Court judges started in the "
                                                      "same High Court, against its proportional share.",
    "Size of parent High Court": "Number of sitting judges who started in the same High Court.",
    "Parent High Court colleague on the collegium": "Whether one of the five senior-most Supreme Court judges, "
                                                    "who recommend appointments, started in the same High Court.",
    "Supreme Court openings coming up": "Vacancies expected in the next year. The same for every judge.",
}


warning = None
try:
    if not bootstrap.is_current():
        with st.status("Preparing the data. This takes about a minute.") as status:
            warning = bootstrap.ensure(status.write)
            status.update(label="Data ready" if warning is None else "Using older data", state="complete")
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
    history = json.loads((DATA / "paths.json").read_text())
    return scores, bench, courts, report, asof, history, read("scenarios.csv"), read("judgments_current.csv")


@st.cache_data
def look_ahead(stamp):
    """What is needed to score hypothetical cases, and the model's past picks."""
    return (*outlook.load(), read("backtest_picks.csv"))


@st.cache_data
def seat_forecast(stamp):
    params, pool, court_bench, _ = look_ahead(stamp)
    return outlook.forecast(params, pool, court_bench, pd.Timestamp(report["scored_on"]))


@st.cache_data
def factors(kind, horizon, stamp):
    return read(f"factors_{kind}_{horizon}.csv").set_index("name")


STAMP = (DATA / "model_report.json").stat().st_mtime
scores, bench, courts, report, asof, history, scenarios, judgment_counts = load(STAMP)
today = pd.Timestamp(report["scored_on"])
strength = sanctioned_strength(today)

# Streamlit forgets a widget's value when its page is not shown; re-assigning keeps it.
for key in list(st.session_state):
    if key.startswith("keep_"):
        st.session_state[key] = st.session_state[key]


def pct(x):
    return "<1%" if x < 0.01 else f"{x:.0%}"


def words(p):
    """A chance in everyday terms."""
    if p < 0.01:
        return "less than 1 in 100"
    if p < 0.15:
        return f"about 1 in {round(1 / p)}"
    return "almost certain" if p > 0.95 else f"about {round(p * 10)} in 10"


def expit(x):
    return 1 / (1 + np.exp(-x))


def times(c):
    """A log-odds term as a multiplier on the odds."""
    m = np.exp(abs(c))
    size = f"{m:,.0f}" if m >= 10 else f"{m:.2f}"
    return f"{'×' if c >= 0 else '÷'}{size}"


def ordinal(n):
    n = int(n)
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def factor_value(j, factor):
    """(this judge, the typical sitting judge) in words."""
    mid = scores.median(numeric_only=True)
    share = lambda column: f"{scores[column].mean():.0%} of judges"
    collegium_names = "Yes" if j.collegium_same_hc else "No"
    cj = f"Yes, {j.cj_years:.1f} years" if j.is_cj else "No"
    return {
        "Years left before retiring": (f"{j.yrs_left:.1f} years", f"{mid.yrs_left:.1f} years"),
        "All-India seniority": (ordinal(j.ai_rank), ordinal(mid.ai_rank)),
        "Seniority within parent High Court": (ordinal(j.phc_rank), ordinal(mid.phc_rank)),
        "Years as a High Court judge": (f"{j.tenure:.1f} years", f"{mid.tenure:.1f} years"),
        "Chief Justice record": (cj, "only " + share("is_cj") + " are Chief Justices"),
        "Gender": ("Woman" if j.female else "Man", share("female") + " are women"),
        "Came from judicial service (not the Bar)": ("Service" if j.service else "Bar",
                                                     share("service") + " came from service"),
        "Serving outside parent High Court": ("Yes" if j.away else "No", share("away") + " serve outside"),
        "Parent High Court's seats on the Supreme Court": (
            f"{int(j.hc_sc_count)} seats, proportional share {j.hc_expected:.1f}", f"{mid.hc_sc_count:.0f} seats"),
        "Size of parent High Court": (f"{np.exp(j.hc_size):.0f} judges", f"{np.exp(mid.hc_size):.0f} judges"),
        "Parent High Court colleague on the collegium": (collegium_names, share("collegium_same_hc") + " have one"),
        "Supreme Court openings coming up": (f"{int(j.openings)}", f"{int(mid.openings)}"),
    }[factor]


def breakdown(name, horizon):
    """This judge's factor terms, biggest first, ignoring the negligible."""
    row = factors(kind, horizon, STAMP).loc[name]
    return row[row.abs() > 0.02].sort_values(key=abs, ascending=False)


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


def fact_rows(j):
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
    return rows


def facts(j):
    return "\n".join(f"- **{k}:** {v}" for k, v in fact_rows(j).items())


def profile_page(j):
    """A one-page, printable copy of a judge's profile."""
    e = html.escape
    row = lambda *cells: "<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in cells) + "</tr>"
    terms = breakdown(j["name"], "y2").head(6)
    return f"""<!doctype html><meta charset="utf-8"><title>{e(j['name'])}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#1c2130}}
h1{{margin-bottom:0;color:{BLUE}}} table{{border-collapse:collapse;width:100%;margin-bottom:1.5rem}}
td{{border-bottom:1px solid #dde;padding:.35rem .5rem;vertical-align:top}} .note{{color:#667;font-size:13px}}</style>
<h1>{e(j['name'])}</h1><p>{e(j.parent_hc)}, sitting at {e(j.current_hc)}</p>
<p class="note">{e(DISCLAIMER)}</p>
<h2>Estimated chance of reaching the Supreme Court</h2>
<table>{''.join(row(label, pct(j[f'{prefix}_{h}'])) for label, h in HORIZONS.items())}</table>
<h2>What moves it (within 2 years)</h2>
<table>{''.join(row(f, factor_value(j, f)[0], ('raises ' if c > 0 else 'lowers ') + times(abs(c))[1:] + '×') for f, c in terms.items())}</table>
<h2>Record</h2><table>{''.join(row(k, v) for k, v in fact_rows(j).items())}</table>
<p class="note">{e(model_name)} model. Data collected {e(asof['collected'])}. Not a judgment of merit, and not official.</p>"""


def bar(x, y, height, **kwargs):
    fig = px.bar(x=x, y=y, orientation="h", **kwargs)
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=8, b=0), showlegend=False)
    fig.update_yaxes(categoryorder="array", categoryarray=list(y), title="", automargin=True)
    fig.update_xaxes(fixedrange=True)
    fig.update_yaxes(fixedrange=True)
    return fig


def watched():
    """Followed judges. They live in the session and in the watchlist page's address."""
    names = set(scores["name"])
    if "watch" not in st.session_state:
        st.session_state.watch = [n for n in st.query_params.get_all("watch") if n in names]
        if st.session_state.watch:
            st.session_state.keep_judges_view = "Watchlist"
    return [n for n in st.session_state.watch if n in names]


def follow_toggle(name):
    mine = watched()
    st.session_state.watch = [n for n in mine if n != name] if name in mine else [*mine, name]


def section(label, options, key):
    """Sub-pages. Only the chosen one runs."""
    st.session_state.setdefault(key, options[0])
    return st.segmented_control(label, options, key=key, required=True, label_visibility="collapsed")


def overview():
    st.title("⚖️ Collegium Tracker")
    st.caption(DISCLAIMER)
    found = st.selectbox("Find a judge", ranked("y2")["name"], index=None,
                         placeholder="Type a sitting High Court judge's name")
    if found:
        open_judge(found)

    st.subheader("Leading candidates")
    label, h = horizon_picker("keep_overview_horizon")
    for place, (col, (_, j)) in enumerate(zip(st.columns(3), ranked(h).head(3).iterrows()), 1):
        with col.container(border=True):
            st.metric(f"{ordinal(place)} · {j.parent_hc}", pct(j[f"{prefix}_{h}"]))
            st.markdown(f"**{j['name']}**")
            if st.button("Open profile", key=f"top{place}", width="stretch"):
                open_judge(j["name"])
    top = ranked(h).head(12).iloc[::-1]
    fig = bar(top[f"{prefix}_{h}"] * 100, top["name"], 440, text=[pct(v) for v in top[f"{prefix}_{h}"]],
              color_discrete_sequence=[BLUE], labels={"x": f"Estimated chance, {label.lower()} (%)"})
    st.plotly_chart(fig, config=PLOT)
    st.info("High percentages have run optimistic in testing. Read them as a ranking first. "
            "The Track record page shows how often they came true.")

    st.subheader("The Supreme Court")
    upcoming = bench[bench.retires > today].sort_values("retires")
    leaving = upcoming[upcoming.retires <= today + pd.DateOffset(years=1)]
    a, b, c, d = st.columns(4)
    a.metric("Sitting High Court judges", f"{len(scores):,}", border=True)
    b.metric("Supreme Court seats filled", f"{len(bench)} of {strength}", border=True)
    c.metric("Retiring from it within a year", len(leaving), border=True)
    d.metric("Next retirement", upcoming.retires.iloc[0].strftime("%d %b %Y") if len(upcoming) else "None",
             border=True)
    if st.button("See who is likeliest for each coming seat"):
        st.switch_page(PAGES["ahead"])

    st.subheader("What past careers show")
    c, t = history["cohort"], history["timing"]
    young = {r["group"]: r["reached_sc"] for r in history["age"]}
    st.markdown(f"""
- Of {c['judges']:,} judges appointed to High Courts in {c['from']}–{c['to']}, **{c['reached_sc']}** reached the
  Supreme Court: {words(c['reached_sc'] / c['judges'])}.
- **Chief Justice is the gateway.** {c['sc_if_cj']:.0%} of those who became one went on to the Supreme Court,
  against {c['sc_if_not_cj']:.0%} of those who did not.
- **Starting young matters.** {young['45 or younger']:.0%} of those appointed at 45 or younger got there, and
  {young['52-54']:.0%} of those appointed at 52–54. (Birth dates are missing for many, so read the pattern, not the exact rates.)
- **It is a late move.** Half of those elevated were older than {t['age_mid']:.0f}, typically about
  {t['years_hc_to_cj']:.0f} years on a High Court before becoming Chief Justice.
""")
    if st.button("See career paths"):
        st.switch_page(PAGES["patterns"])


def rankings():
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


def explain(j, name, h, label):
    """The numbers behind the graph, in words and then line by line."""
    terms = breakdown(name, h)
    shown = j[f"{prefix}_{h}"]
    st.subheader("Reading the graph")
    up, down = terms[terms > 0].head(3), terms[terms < 0].head(3)
    for heading, part, verb in (("Working in favour", up, "multiplies"), ("Working against", down, "divides")):
        if not len(part):
            continue
        st.markdown(f"**{heading}**")
        for factor, c in part.items():
            mine, typical = factor_value(j, factor)
            without = expit(np.log(shown / (1 - shown)) - c) if 0 < shown < 1 else shown
            st.markdown(f"- **{factor}: {mine}** (typical: {typical}). {MEANING[factor]} "
                        f"It {verb} the odds by about **{times(c)[1:]}**. Without it the chance would be "
                        f"about **{pct(without)}** instead of **{pct(shown)}**.")

    st.markdown("**All the factors, step by step**")
    table = pd.DataFrame({"Factor": terms.index,
                          "This judge": [factor_value(j, f)[0] for f in terms.index],
                          "Typical judge": [factor_value(j, f)[1] for f in terms.index],
                          "Effect on odds": [times(c) for c in terms]})
    if kind == "statistical":
        start = report["models"][kind][h]["start"]
        everything = factors(kind, h, STAMP).loc[name]
        small = everything.sum() - terms.sum()
        running = start + terms.cumsum()
        table["Running chance"] = [pct(expit(v)) for v in running]
        final = expit(start + everything.sum())
        st.dataframe(table, hide_index=True, width="stretch")
        st.markdown(f"""
**The arithmetic.** *Odds* are the chance it happens divided by the chance it does not: a 20% chance is odds
of 0.25, and 50% is odds of 1. A judge who is exactly average on every factor starts at odds of
**{np.exp(start):.4f}** ({pct(expit(start))}). Each factor multiplies or divides those odds; together they come to
**{times(everything.sum())}**, leaving odds of **{np.exp(start + everything.sum()):.3f}**. Turning odds back into a
chance (odds ÷ (1 + odds)) gives **{pct(final)}**.""")
        if abs(small) > 0.02:
            st.caption(f"Factors too small to list change the odds by a further {times(small)}.")
        if shown - final > 0.005:
            st.caption(f"The figure shown is {pct(shown)}: a longer time frame is never given a lower chance "
                       "than a shorter one.")
    else:
        st.dataframe(table, hide_index=True, width="stretch")
        st.caption("Decision trees combine factors, so these effects are approximate and do not multiply out "
                   "exactly. Choose the Statistical model for step-by-step arithmetic.")


def comparable(j):
    st.subheader("Judges who stood where this one stands")
    group = paths.similar(history, j.is_cj, j.yrs_left, j.ai_rank)
    if group is None:
        st.write("Too few past judges were in this position to say anything.")
        return
    want = group["want"]
    who = "Chief Justices" if j.is_cj else "judges who were not yet Chief Justice"
    seniority = f", with all-India seniority {want['seniority']}" if group["matched_on_seniority"] else ""
    st.markdown(f"Among **{group['judges']}** past {who} with {want['years_left']} years left{seniority}, "
                f"**{group['reached_sc']:.0%}** later reached the Supreme Court ({words(group['reached_sc'])}).")
    if not j.is_cj and group["later_cj"] > 0 and group["sc_if_later_cj"] is not None:
        st.markdown(f"""
- **{group['later_cj']:.0%}** of them later became a Chief Justice; of those, **{group['sc_if_later_cj']:.0%}**
  reached the Supreme Court.
- Of those who never became one, **{group['sc_if_never_cj'] or 0:.0%}** did.""")
    st.caption("A plain head-count from judges serving in 1998–2015, separate from the model above. When the two "
               "disagree a lot, treat the estimate with extra doubt.")


def scenario_builder(j, name):
    params, pool, court_bench, _ = look_ahead(STAMP)
    st.subheader("Build a scenario")
    a, b = st.columns(2)
    changes, moves = {}, {"Never": None, "Today": 0, "In 6 months": 6, "In 1 year": 12, "In 2 years": 24}
    if j.is_cj:
        if a.toggle("Imagine this judge were not a Chief Justice", key=f"wi_cj_{name}"):
            changes["not_chief"] = True
        months = 0
    else:
        moves = {k: v for k, v in moves.items() if v is None or v < j.yrs_left * 12}
        months = moves[a.selectbox("Becomes a Chief Justice", list(moves), key=f"wi_cj_{name}")]
        if months is not None:
            changes["chief_from"] = today + pd.DateOffset(months=months)
    posting = b.selectbox("Posting", ["As now", "At the parent High Court", "At another High Court"],
                          key=f"wi_post_{name}")
    if posting != "As now":
        changes["posting"] = "home" if posting == "At the parent High Court" else "away"
    seats = a.slider("Change in parent High Court judges on the Supreme Court", -2, 2, 0, key=f"wi_seats_{name}")
    if seats:
        changes["seats"] = seats
    colleague = b.selectbox("Parent High Court colleague on the collegium", ["As now", "Yes", "No"],
                            key=f"wi_col_{name}")
    if colleague != "As now":
        changes["colleague"] = int(colleague == "Yes")
    st.caption("The model knows only whether a judge serves outside the parent High Court, not which court.")

    when = today + pd.DateOffset(months=months or 0)
    before = outlook.estimate(params, pool, court_bench, name, when, today)
    after = outlook.estimate(params, pool, court_bench, name, when, today, **changes)
    if before is None or after is None:
        st.write("This judge will have retired by then.")
        return
    st.markdown(f"**With these changes, judged {'today' if not months else 'on ' + when.strftime('%d %b %Y')}**")
    for col, (label, h) in zip(st.columns(3), HORIZONS.items()):
        move = (after[h] - before[h]) * 100
        col.metric(label, pct(after[h]), f"{move:+.0f} points" if round(move) else None, border=True)

    st.subheader("Where the chance is heading")
    label, h = horizon_picker("keep_path", "Chance shown")
    lines = [outlook.trajectory(params, pool, court_bench, name, today).assign(Path="As things stand")]
    if changes:
        lines.append(outlook.trajectory(params, pool, court_bench, name, today, **changes).assign(Path="Your scenario"))
    data = pd.concat(lines)
    data["chance"] = data[h] * 100
    fig = px.line(data, x="date", y="chance", color="Path", markers=True,
                  color_discrete_map={"As things stand": BLUE, "Your scenario": GREEN},
                  labels={"date": "Judged on", "chance": f"{label} (%)"})
    fig.update_layout(height=340, margin=dict(l=0, r=0, t=8, b=0), legend=dict(orientation="h", title="", y=1.15))
    fig.update_yaxes(rangemode="tozero", fixedrange=True)
    fig.update_xaxes(fixedrange=True)
    st.plotly_chart(fig, config=PLOT)
    st.caption("Each point asks the statistical model again on that date, up to retirement or eight years. It "
               "assumes no new appointments and no new Chief Justices beyond your scenario, so later points are "
               "rougher.")


def what_if(j, name):
    scenario_builder(j, name)
    st.subheader("Quick checks")
    rows = scenarios[scenarios["name"] == name]
    table = pd.DataFrame({"If": ["As things stand", *rows.scenario],
                          "Within 2 years": [pct(j.p_y2), *map(pct, rows.y2)],
                          "Before retirement": [pct(j.p_ever), *map(pct, rows.ever)],
                          "Change within 2 years": ["", *[f"{(v - j.p_y2) * 100:+.0f} points" for v in rows.y2]]})
    st.dataframe(table, hide_index=True, width="stretch")
    st.caption("From the statistical model. It shows how the estimate responds, not what would cause what.")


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
    a, b = st.columns(2)
    a.button("★ Following" if picked in watched() else "☆ Follow", key="follow", width="stretch",
             on_click=follow_toggle, args=(picked,))
    b.download_button("Download one-page profile", profile_page(j), f"{picked}.html", "text/html", width="stretch")
    chances(j)
    place = int((scores[f"{prefix}_y2"] > j[f"{prefix}_y2"]).sum()) + 1
    terms = breakdown(picked, "y2")
    helps, hurts = terms[terms > 0], terms[terms < 0]
    summary = (f"Within two years the chance is **{words(j[f'{prefix}_y2'])}**, which places this judge "
               f"**{ordinal(place)}** of {len(scores)}.")
    if len(helps):
        summary += f" The biggest help: **{helps.index[0]}**."
    if len(hurts):
        summary += f" The biggest drag: **{hurts.index[0]}**."
    st.markdown(summary)

    overview_tab, why, change, record = st.tabs(["Summary", "Why", "What if", "Record"])
    with overview_tab:
        comparable(j)
    with why:
        st.subheader("What moves the estimate")
        label, h = horizon_picker("keep_explain", "Explain")
        row = breakdown(picked, h).iloc[::-1]
        fig = bar(row.values, row.index, 80 + 34 * len(row),
                  color=["Raises" if v > 0 else "Lowers" for v in row.values],
                  color_discrete_map={"Raises": GREEN, "Lowers": RED},
                  labels={"x": "Lowers  ←  compared with the average judge  →  Raises"})
        st.plotly_chart(fig, config=PLOT)
        st.caption("Longer bars matter more. A bar of 0.7 doubles or halves the odds; a bar of 2.3 changes them "
                   "about tenfold.")
        explain(j, picked, h, label)
    with change:
        what_if(j, picked)
    with record:
        st.markdown(facts(j))
        st.caption("Sources: [Law Inc](https://law-inc.in/all-india-seniority.html) (seniority, retirement), "
                   "[OneCourt](https://onecourt.in/High_Court_Judges) (permanent date, Bar or Service), "
                   "[eCourts open data](https://github.com/vanga/indian-high-court-judgments) (judgment counts, "
                   "CC-BY-4.0: uploaded records, not an official disposal rate; some courts are missing).")


def compare():
    names = ranked("y2")["name"].tolist()
    a, b = st.columns(2)
    picks = [a.selectbox("First judge", names, index=0), b.selectbox("Second judge", names, index=1)]
    for col, name in zip((a, b), picks):
        j = scores[scores["name"] == name].iloc[0]
        for label, h in HORIZONS.items():
            col.metric(label, pct(j[f"{prefix}_{h}"]), border=True)
        col.markdown(facts(j))
    if picks[0] == picks[1]:
        return
    st.subheader("Where they differ (within 2 years)")
    both = factors(kind, "y2", STAMP).loc[picks]
    gap = (both.iloc[0] - both.iloc[1])
    gap = gap[gap.abs() > 0.05].sort_values(key=abs, ascending=False)
    if not len(gap):
        st.write("The model sees little difference between them.")
        return
    rows = [scores[scores["name"] == n].iloc[0] for n in picks]
    st.dataframe(pd.DataFrame({
        "Factor": gap.index,
        picks[0]: [factor_value(rows[0], f)[0] for f in gap.index],
        picks[1]: [factor_value(rows[1], f)[0] for f in gap.index],
        "Favours": [picks[0] if v > 0 else picks[1] for v in gap],
        "By (odds)": [times(abs(v))[1:] + "×" for v in gap],
    }), hide_index=True, width="stretch")
    st.markdown(f"The biggest single difference is **{gap.index[0]}**, in favour of "
                f"**{picks[0] if gap.iloc[0] > 0 else picks[1]}**. {MEANING[gap.index[0]]}")


def watchlist():
    names = watched()
    add = st.selectbox("Follow a judge", [n for n in ranked("y2")["name"] if n not in names], index=None,
                       placeholder="Type a name to add")
    if add:
        follow_toggle(add)
        st.rerun()
    if not names:
        st.write("You are not following anyone yet. Add a name above, or press Follow on a judge's profile.")
        return
    view = ranked("y2")
    view = view[view["name"].isin(names)]
    later = scenarios[scenarios.scenario == "One year from now, nothing else changed"].set_index("name").y2
    table = pd.DataFrame({
        "Judge": view["name"],
        **{label: view[f"{prefix}_{h}"].map(pct) for label, h in HORIZONS.items()},
        "Within 2 years, asked a year from now": [pct(later[n]) if n in later else "Retired" for n in view["name"]],
        "Years left": view.yrs_left.round(1),
    })
    st.dataframe(table, hide_index=True, width="stretch", column_config={
        "Judge": st.column_config.TextColumn(pinned=True)})
    a, b = st.columns([3, 1], vertical_alignment="bottom")
    pick = a.selectbox("Open or remove", view["name"], key="watch_pick")
    with b:
        if st.button("Open profile", key="watch_open", width="stretch"):
            open_judge(pick)
        st.button("Stop following", width="stretch", on_click=follow_toggle, args=(pick,))
    st.query_params["watch"] = names
    st.caption("Bookmark this page to keep your list: the names are in its address. The look a year ahead "
               "comes from the statistical model.")


def judges():
    st.header("Judges")
    watched()
    view = section("View", ["All judges", "Compare", "Watchlist"], "keep_judges_view")
    {"All judges": rankings, "Compare": compare, "Watchlist": watchlist}[view]()


def seats():
    st.subheader("Seat forecast")
    st.write("For each Supreme Court seat open now or falling due in the next three years: who the model would "
             "rate highest on that date.")
    st.warning("This is the most speculative page. The model was tested on who got elevated, never on who filled "
               "a particular seat. It assumes no new appointments and no new Chief Justices before each date, "
               "which favours judges who are Chief Justices today.")
    found = seat_forecast(STAMP)
    named = lambda row: f"{row['name']} ({pct(row['p'])})"
    table = pd.DataFrame([{
        "Seat falls due": s["date"],
        "Who is leaving": s["retiring"] or "Empty now",
        "Likeliest": named(s["top"].iloc[0]),
        "Then": ", ".join(named(r) for _, r in s["top"].iloc[1:3].iterrows()),
        "Best from the same High Court": named(s["same_court"]) if s["same_court"] else "–",
        "If seats went in turn": s["in_turn"],
    } for s in found])
    st.dataframe(table, hide_index=True, width="stretch",
                 column_config={"Seat falls due": st.column_config.DateColumn(format="DD MMM YYYY")})
    st.caption("Percentages are the chance of elevation within a year of that date, for any seat, not for this "
               "one. “In turn” hands each seat to the highest-rated judge not already given an earlier one.")
    label = lambda i: f"{found[i]['date']:%d %b %Y} · {found[i]['retiring'] or 'empty seat'}"
    i = st.selectbox("Look closer at one seat", range(len(found)), format_func=label)
    if i is None:
        return
    top = found[i]["top"]
    st.dataframe(pd.DataFrame({"Judge": top["name"], "Parent HC": top.parent_hc, "Sitting at": top.current_hc,
                               "Within a year of that date": top.p.map(pct)}), hide_index=True, width="stretch")


def time_machine():
    st.subheader("Time machine")
    st.write("Go back to 1 January of a past year. See whom the model would have named, using only what had "
             "happened by then, and who actually made it.")
    past = look_ahead(STAMP)[3]
    past = past[past.kind == kind]
    a, b = st.columns(2)
    horizon = a.segmented_control("Outcome", ["Within 2 years", "Ever"], default="Within 2 years", required=True,
                                  key="keep_tm_outcome")
    past = past[past.horizon == ("y2" if horizon == "Within 2 years" else "ever")]
    years = sorted(past.year.unique())
    if st.session_state.get("keep_tm_year") not in years:
        st.session_state.keep_tm_year = years[len(years) // 2]
    year = b.selectbox("Year", years, key="keep_tm_year")
    past = past[past.year == year]
    top, made = past[past["rank"] <= 20], past[past.reached == 1]
    hits = int(top.reached.sum())
    a, b, c = st.columns(3)
    a.metric("Of its top 20, elevated", f"{hits}", border=True)
    b.metric("Elevated in all", f"{len(made)}", border=True)
    c.metric("Of those, it had in the top 20", f"{hits} of {len(made)}", border=True)

    def show(rows):
        st.dataframe(pd.DataFrame({
            "Rank": rows["rank"], "Judge": rows["name"], "Parent HC": rows.parent_hc, "Chance given": rows.p.map(pct),
            "What happened": [f"✅ Elevated in {int(y)}" if r else
                              (f"Elevated later, in {int(y)}" if pd.notna(y) else "Not elevated")
                              for r, y in zip(rows.reached, rows.sc_year)],
        }), hide_index=True, width="stretch")

    st.markdown(f"**The model's top 20 on 1 January {year}**")
    show(top)
    missed = made[made["rank"] > 20]
    if len(missed):
        st.markdown("**Those it missed**")
        show(missed)
    st.caption("The ranking was made without knowledge of later years. The percentages are adjusted using the "
               "model's record in the other test years." + (
                   " “Ever” can only be tested on 2009, 2012 and 2015." if horizon == "Ever" else ""))


def rate_chart(rows, title, names=None):
    order = rows[::-1]
    labels = [f"{r['group']} ({r['judges']:,} judges)" for r in order]
    fig = bar([r["reached_sc"] * 100 for r in order], labels, 90 + 36 * len(order),
              text=[pct(r["reached_sc"]) for r in order], color_discrete_sequence=[BLUE],
              labels={"x": title})
    st.plotly_chart(fig, config=PLOT)


def career_paths():
    c, t = history["cohort"], history["timing"]
    st.write(f"What happened to the {c['judges']:,} judges appointed to High Courts from {c['from']} to "
             f"{c['to']}. These are head-counts, not model estimates.")
    axis = "Reached the Supreme Court (%)"

    st.subheader("The funnel")
    a, b, d = st.columns(3)
    a.metric("Appointed to a High Court", f"{c['judges']:,}", border=True)
    b.metric("Became a Chief Justice", f"{c['chief_justices']:,}", border=True)
    d.metric("Reached the Supreme Court", f"{c['reached_sc']:,}", border=True)
    st.markdown(f"Becoming a Chief Justice takes the odds from **{words(c['sc_if_not_cj'])}** to "
                f"**{words(c['sc_if_cj'])}**. Of the {t['elevated']} elevated since 1998, "
                f"{t['were_cj_first']:.0%} were Chief Justice first. The typical path was about "
                f"{t['years_hc_to_cj']:.0f} years as a High Court judge, then {t['years_cj_to_sc']:.1f} years as "
                f"Chief Justice.")

    st.subheader("Does being moved to another High Court hurt?")
    rows = history["transfers"]
    table = []
    for years in sorted({r["years"] for r in rows}):
        pair = {r["moved"]: r for r in rows if r["years"] == years}
        if True in pair and False in pair:
            table.append({"After this many years": years,
                          "Had been moved": f"{pair[True]['reached_sc']:.0%} of {pair[True]['judges']}",
                          "Had not been moved": f"{pair[False]['reached_sc']:.0%} of {pair[False]['judges']}",
                          "gap": pair[True]["reached_sc"] - pair[False]["reached_sc"]})
    table = pd.DataFrame(table)
    worst = table.gap.abs().max()
    if worst < 0.05:
        answer = "**No clear difference in the raw records, but that cannot be taken at face value.**"
    else:
        answer = ("**There is a gap at some stages**, lower for moved judges." if table.gap.min() <= -0.05
                  else "**Moved judges did somewhat better** at some stages.")
    st.markdown(f"{answer} Each row looks at ordinary judges (not yet Chief Justice), appointed at 51 or "
                "younger, at the same point in their careers, and asks who reached the Supreme Court.")
    st.dataframe(table.drop(columns="gap"), hide_index=True, width="stretch")
    st.caption("The biographies record moves less completely for judges who were not elevated, which can hide "
               "a penalty. Why a transfer happened is not recorded either. The moved groups are small.")
    st.markdown("Without matching, the routes look very different, probably because moves and Chief Justice "
                "postings happen to judges who have already lasted and risen:")
    rate_chart(history["route"], axis)

    court_study()

    st.subheader("Age when first appointed")
    rate_chart(history["age"], axis)
    st.caption(f"Birth dates are known for {c['birth_date_known']:.0%} of this group, more often for those who "
               "rose, so the rates are probably too high. The pattern is the point.")

    a, b = st.columns(2)
    with a:
        st.subheader("Lawyer or district judge")
        rate_chart(history["entry"], axis)
    with b:
        st.subheader("Men and women")
        rate_chart(history["gender"], axis)

    st.subheader("Where you stand matters")
    st.write("Share who later reached the Supreme Court, by years left before retiring and all-India seniority, "
             "for judges who were not yet Chief Justice and for Chief Justices. A dash means too few to say.")
    for cj, title in ((0, "Not yet Chief Justice"), (1, "Already Chief Justice")):
        cells = {(r["years_left"], r["seniority"]): r for r in history["grid"]["fine"] if r["is_cj"] == cj}
        grid = pd.DataFrame(
            [[f"{cells[(y, n)]['reached_sc']:.0%}" if (y, n) in cells and cells[(y, n)]["judges"] >= paths.MIN_GROUP
              else "–" for n in paths.RANK_NAMES] for y in paths.YL_NAMES],
            index=pd.Index([f"{y} years" for y in paths.YL_NAMES], name="Years left"),
            columns=[f"Seniority {n}" for n in paths.RANK_NAMES])
        st.markdown(f"**{title}**")
        st.dataframe(grid, width="stretch")

    st.subheader("By parent High Court")
    courts_rows = sorted(history["parent_hc"], key=lambda r: -r["reached_sc"])
    rate_chart([r for r in courts_rows if r["judges"] >= paths.MIN_GROUP], axis)


def court_study():
    """Findings from study/, which tests them more strictly than the counts above."""
    path = STUDY / "results.json"
    if not path.exists():
        return
    r = json.loads(path.read_text())
    st.subheader("Does it matter which High Court a judge is sent to head?")
    courts, sens = r["courts"], {x["years"]: x for x in r["sensitivity"]}
    st.markdown(f"""
**Maybe a little, but no single court can be shown to matter.** Among {r['sample']['chief_justices']} judges first
made Chief Justice in {r['window'][0]}–{r['window'][1]}, rates differ by court more than chance would usually
give. Most of that comes from one court with no elevations; without it the difference could easily be chance. With
about {r['typical_court_n']:.0f} judges per court, only a gap of around {r['detectable_gap'] * 100:.0f} points would
show up reliably.""")
    rows = courts["rows"]
    st.dataframe(pd.DataFrame({"First court headed": [x["court"] for x in rows],
                               "Elevated": [f"{x['k']} of {x['n']}" for x in rows],
                               "Share": [pct(x["rate"]) for x in rows],
                               "Typical years left": [round(x["median_years_left"], 1) for x in rows]}),
                 hide_index=True, width="stretch")
    st.caption("A low share need not mean the posting hurts: a court may be given to judges already unlikely to "
               "rise. These are associations, not causes.")
    six = sens[6]
    st.markdown(f"**Allowing for the missing transfer records**, ordinary judges moved within six years would have "
                f"reached the Supreme Court {pct(six['moved_corrected'])} of the time against "
                f"{pct(six['unmoved_corrected'])} for those not moved. That rests on an assumption that cannot be "
                "tested here.")
    paper = STUDY / "paper.docx"
    if paper.exists():
        st.download_button("Download the full working paper (Word)", paper.read_bytes(),
                           "high_court_postings_working_paper.docx")


def high_courts():
    st.subheader("High Courts on the Supreme Court")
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
    past = {r["group"]: r["reached_sc"] for r in history["parent_hc"]}
    t["past judges who reached it"] = [pct(past[c]) if c in past else "–" for c in t.index]
    best = ranked("y2").groupby("parent_hc", sort=False).first()
    t["leading candidate"] = best["name"]
    t["their 2-year chance"] = best[f"{prefix}_y2"].map(pct)
    t = t.rename(columns={"sanctioned": "sanctioned HC posts", "working": "judges sitting there"})
    st.dataframe(t.rename_axis("High Court").sort_values("gap").rename(columns={"gap": "above (+) or below (-)"}),
                 width="stretch", column_config={"_index": st.column_config.Column(pinned=True)})
    st.caption("Proportional share is this tracker's yardstick (share of sitting High Court judges times "
               "Supreme Court strength). It is not an official quota.")


def collegium():
    st.write("The collegium is the Chief Justice of India and the four next most senior Supreme Court judges. "
             "It recommends who joins the Court, so who sits on it, and when seats open, both matter.")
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
    st.subheader("How it works, and how well")
    st.markdown("""
1. **Learn from the past.** For each year from 1998, take every High Court judge then sitting, and note who
   later reached the Supreme Court.
2. **Find the patterns.** The model weighs seniority, years left, Chief Justice record and the other factors.
3. **Apply them today.** Each sitting judge is scored on the same factors.
4. **Check honestly.** It is tested on years it had not seen, against simply ranking by seniority.
""")
    results = report["models"][kind]
    label, h = horizon_picker("keep_method_horizon")
    r = results[h]
    m, base = r["model"], r["baseline"]
    st.subheader("Does it pick the right people?")
    a, b = st.columns(2)
    a.metric("Of every 10 judges elevated, in its top 20", f"{m['found_in_top20'] * 10:.1f}",
             f"{(m['found_in_top20'] - base['found_in_top20']) * 10:+.1f} against seniority alone", border=True)
    b.metric("Of every 10 judges elevated, in its top 50", f"{m['found_in_top50'] * 10:.1f}",
             f"{(m['found_in_top50'] - base['found_in_top50']) * 10:+.1f} against seniority alone", border=True)
    st.caption(f"Tested on {r['test_years'][0]}–{r['test_years'][-1]}, about {r['rows'] // len(r['test_years'])} "
               "judges each year.")
    st.subheader("When it gives a chance, does it come true that often?")
    cal = pd.DataFrame(r["calibration"])
    st.dataframe(pd.DataFrame({"When it said about": cal.predicted.map(pct),
                               "It actually happened": cal.actual.map(pct), "Times tested": cal.rows}),
                 hide_index=True, width="stretch")
    with st.expander("Technical detail"):
        st.write(f"Model: {model_name}. AUC {m['auc']:.3f} against {base['auc']:.3f} for seniority alone "
                 f"(0.5 is chance). Brier score {m['brier']:.4f} against {base['brier']:.4f} (lower is better). "
                 f"{r['elevations']} elevations in {r['rows']:,} test cases.")
    st.markdown("""
**Limits**
- High estimates have run optimistic: compare the last rows of the table above.
- Training history ends in 2022, the latest year the historical dataset covers completely.
- About 45% of past judges have no published birth date; their retirement date is assumed.
- The model knows nothing about judgments, integrity concerns, government objections or private consultations.
- Judgment counts were tested as a predictor on 2014–2022 and did not improve the results, so they are not used.
""")


def ahead():
    st.header("Look ahead")
    {"Seat forecast": seats, "Collegium": collegium}[section("View", ["Seat forecast", "Collegium"], "keep_ahead")]()


def patterns():
    st.header("Past patterns")
    views = {"Career paths": career_paths, "High Courts": high_courts}
    views[section("View", list(views), "keep_patterns")]()


def record():
    st.header("Track record")
    views = {"Time machine": time_machine, "How it works": method}
    views[section("View", list(views), "keep_record")]()


PAGES = {
    "overview": st.Page(overview, title="Home", icon="⚖️", default=True),
    "judges": st.Page(judges, title="Judges", url_path="judges"),
    "ahead": st.Page(ahead, title="Look ahead", url_path="look-ahead"),
    "patterns": st.Page(patterns, title="Patterns", url_path="patterns"),
    "record": st.Page(record, title="Track record", url_path="track-record"),
    "judge": st.Page(judge, title="Judge", url_path="judge", visibility="hidden"),
}
page = st.navigation(list(PAGES.values()), position="top")

st.session_state.setdefault("keep_model", "Statistical")
model_name = st.sidebar.radio("Model", list(MODELS), key="keep_model",
                              help="Both are tested on the Track record page. Seat forecasts and scenarios use the statistical one.")
kind, prefix = MODELS[model_name]
st.sidebar.caption(f"Data collected {asof['collected']}. Refreshes when a week old.")
if warning:
    st.warning(warning)

page.run()

st.divider()
st.caption("Non-commercial project. History: “TCPD Judiciary (TCPD-IJD), 1950–2021”, Trivedi Centre for "
           "Political Data, Ashoka University (no endorsement implied), and Wikipedia's lists of Supreme "
           "Court judges.")
