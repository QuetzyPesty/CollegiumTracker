"""Turn TCPD appointment rows and the Wikipedia Supreme Court roster into two tables:
one row per historical High Court judge, and one per Supreme Court judge."""
import io
import re

import pandas as pd
import requests

from . import chiefs
from .common import DATA, RAW, court, name_similarity, name_tokens, same_full_name, surname_and_initials

TCPD = "https://raw.githubusercontent.com/tcpd/Judiciary-Data/HEAD/TCPD_IJD_Judiciary_Dataset.csv"
WIKI = {
    "wiki_sc.html": "https://en.wikipedia.org/wiki/List_of_judges_of_the_Supreme_Court_of_India",
    "wiki_sc_former.html": "https://en.wikipedia.org/wiki/List_of_former_judges_of_the_Supreme_Court_of_India",
}
YEAR = 365.25


def fetch_missing():
    RAW.mkdir(parents=True, exist_ok=True)
    for name, url in {"tcpd.csv": TCPD, **WIKI}.items():
        if not (RAW / name).exists():
            r = requests.get(url, headers={"User-Agent": "collegium-tracker/1.0"}, timeout=120)
            r.raise_for_status()
            (RAW / name).write_bytes(r.content)


def tcpd_date(value):
    """dd.mm.yyyy, tolerating mm.dd.yyyy and impossible days such as 31.06."""
    m = re.match(r"\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", str(value))
    if not m:
        return pd.NaT
    d, mth, y = map(int, m.groups())
    if mth > 12:
        d, mth = mth, d
    if not (1 <= mth <= 12 and 1 <= d <= 31 and 1850 <= y <= 2100):
        return pd.NaT
    return pd.Timestamp(y, mth, 1) + pd.Timedelta(days=min(d, pd.Timestamp(y, mth, 1).days_in_month) - 1)


def wiki_date(value):
    m = re.search(r"(\d{1,2} [A-Z][a-z]+ \d{4})", str(value))
    return pd.to_datetime(m[1], format="%d %B %Y", errors="coerce") if m else pd.NaT


def sc_roster():
    frames = []
    for name in WIKI:
        for t in pd.read_html(io.StringIO((RAW / name).read_text(encoding="utf-8"))):
            t.columns = [" ".join(map(str, dict.fromkeys(c))) if isinstance(c, tuple) else str(c) for c in t.columns]
            cols = {}
            for c in t.columns:
                low = c.lower()
                if low == "name":
                    cols["name"] = c
                elif "parent high court" in low:
                    cols["parent_raw"] = c
                elif ("hc judge" in low or "high court judge" in low) and "tenure" not in low:
                    cols["hc_appointed"] = c
                elif low.startswith("date of appointment"):
                    cols.setdefault("sc_appointed", c)
                elif low.startswith("date of retirement"):
                    cols["sc_exit"] = c
            if {"name", "parent_raw", "sc_appointed"} <= cols.keys():
                frames.append(pd.DataFrame({k: t[v] for k, v in cols.items()}))
    sc = pd.concat(frames, ignore_index=True)
    sc["name"] = sc["name"].astype(str).str.replace(r"\(.*?\)|\[.*?\]", "", regex=True).str.strip()
    for c in ("sc_appointed", "hc_appointed", "sc_exit"):
        sc[c] = sc[c].map(wiki_date)
    sc["parent_hc"] = sc.parent_raw.map(court)
    sc = sc.dropna(subset=["sc_appointed"]).drop_duplicates(["name", "sc_appointed"]).drop(columns="parent_raw")
    if len(sc) < 270:
        raise RuntimeError(f"Wikipedia Supreme Court tables changed: only {len(sc)} judges parsed")
    return sc.sort_values("sc_appointed").reset_index(drop=True)


def merge_duplicate_ids(rows):
    """TCPD sometimes gives one person two IDs. Join those with the same birth date and a shared name word."""
    alias = {}
    info = rows.dropna(subset=["dob"]).groupby("ID").agg(dob=("dob", "first"), name=("Name", "first"))
    for _, g in info.groupby("dob"):
        ids = list(g.index)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                x, y = (set(t for t in name_tokens(g.name[k]) if len(t) > 2) for k in (a, b))
                if x & y:
                    alias[b] = alias.get(a, a)
    return rows.assign(ID=rows.ID.map(lambda i: alias.get(i, i)))


def hc_judges():
    d = pd.read_csv(RAW / "tcpd.csv")
    d["dob"] = d.DOB.map(tcpd_date)
    d["start"] = d.Start_Date_Appointment.map(tcpd_date)
    d["end"] = d.End_Date_Appointment.map(tcpd_date)
    d = merge_duplicate_ids(d)
    d["court"] = d.Court.map(court)
    judges, stints = [], []
    for jid, g in d.groupby("ID"):
        h = g[g.court.notna() & g.start.notna()].sort_values("start")
        if h.empty:
            continue
        appointed = h.start.iloc[0]
        dob = g.dob.dropna().mode()
        dob = dob.iloc[0] if len(dob) else pd.NaT
        if pd.notna(dob) and not 35 <= (appointed - dob).days / YEAR <= 62:
            dob = pd.NaT
        retired = g[(g.court.notna()) & (g.Reason_Leaving_Appointment == "Formal Retirement")].end.max()
        retires = dob + pd.DateOffset(years=62) if pd.notna(dob) else retired
        # An open-ended row means still serving when TCPD collected it.
        exit_ = pd.NaT if h.end.isna().any() else h.end.max()
        cj = h[h.Position == "Chief Justice"].start.min()
        judges.append({
            "id": jid,
            "name": max(h.Name.astype(str), key=len),
            "parent_hc": h.court.iloc[0],
            "appointed": appointed,
            "dob": dob,
            "retires": retires,
            "female": int((g.Sex == "F").any()),
            "service": int((g.Source_of_Recruitment == "SERVICE").any()),
            "open_exit": exit_,
            "cj_since": cj,
        })
        stints += [{"id": jid, "start": r.start, "current_hc": r.court} for r in h.itertuples()]
    return fill_retirement(pd.DataFrame(judges)), pd.DataFrame(stints).drop_duplicates()


def fill_retirement(j):
    """Where no birth or retirement date is published, assume the typical age on appointment
    for that entry route. No "was missing" flag is kept: records are fuller for judges who
    reached the Supreme Court, so missingness would leak the answer."""
    age = (j.appointed - j.dob).dt.days / YEAR
    typical = age.groupby(j.service).median()
    estimate = (j.appointed + pd.to_timedelta((62 - j.service.map(typical)) * YEAR, unit="D")).astype(j.appointed.dtype)
    j["retires"] = j.retires.astype(j.appointed.dtype)
    j["open_exit"] = j.open_exit.astype(j.appointed.dtype)
    j["dob_known"] = j.dob.notna().astype(int)
    j["retires"] = j.retires.fillna(estimate)
    j["exit"] = j.open_exit.fillna(j.retires)
    j["exit"] = j[["exit", "retires"]].min(axis=1)
    return j.drop(columns="open_exit")


def link(judges, sc):
    """Attach the Supreme Court appointment date to the matching High Court judge."""
    judges = judges.assign(sc_appointed=pd.NaT)
    missed, matched_on_surname = [], []
    for s in sc.itertuples():
        if pd.isna(s.hc_appointed) or s.parent_hc is None:
            continue  # direct from the Bar
        gap = (judges.appointed - s.hc_appointed).dt.days.abs()
        own = judges[judges.parent_hc == s.parent_hc]  # narrow first: name matching is the slow part
        exact = own[[same_full_name(n, s.name) for n in own.name]]
        if len(exact):
            i = gap[exact.index].idxmin()
            if gap[i] > 730:  # TCPD start date is wrong; take the roster's.
                judges.loc[i, "appointed"] = s.hc_appointed
        else:
            near = judges[(gap <= 450) & ((judges.parent_hc == s.parent_hc) | (gap <= 45))]
            near = near[pd.Series([surname_and_initials(n, s.name) for n in near.name], near.index, dtype=bool)]
            if near.empty:
                missed.append(s.name)
                continue
            score = pd.Series({k: name_similarity(n, s.name) - gap[k] / 1000 + 0.2 * (near.parent_hc[k] == s.parent_hc)
                               for k, n in near.name.items()}, dtype=float)
            i = score.idxmax()
            matched_on_surname.append((s.name, judges.name[i]))
        judges.loc[i, "sc_appointed"] = s.sc_appointed
        judges.loc[i, "exit"] = s.sc_appointed
    return judges, missed, matched_on_surname


def add_chief_justices(judges):
    """The biographies miss many Chief Justice spells, so add those from the full list of Chief Justices."""
    spells = chiefs.load()
    spells = spells[spells.acting == 0]
    jid = chiefs.link(spells, judges)
    first = spells[jid >= 0].groupby(jid[jid >= 0]).start.min()
    listed = pd.Series(first.reindex(judges.index), judges.index).astype(judges.cj_since.dtype)
    return judges.assign(cj_since=pd.concat([judges.cj_since, listed], axis=1).min(axis=1))


def main():
    fetch_missing()
    sc = sc_roster()
    judges, stints = hc_judges()
    judges = add_chief_justices(judges)
    judges, missed, loose = link(judges, sc)
    pd.DataFrame(loose, columns=["roster", "tcpd"]).to_csv(DATA / "loose_links.csv", index=False)
    recent = sc[(sc.sc_appointed >= "1998-01-01") & sc.hc_appointed.notna()]
    found = judges.sc_appointed.ge("1998-01-01").sum()
    print(f"Supreme Court roster: {len(sc)}; elevations from a High Court since 1998: {len(recent)}, linked {found}")
    print("Not linked:", [n for n in missed if n in set(recent.name)])
    judges.to_csv(DATA / "history_judges.csv", index=False)
    stints.to_csv(DATA / "history_stints.csv", index=False)
    sc.to_csv(DATA / "sc_history.csv", index=False)
    print(f"{len(judges)} High Court judges; birth date known for {judges.dob.notna().mean():.0%}, "
          f"among those elevated {judges[judges.sc_appointed.notna()].dob.notna().mean():.0%}, "
          f"service entry {judges.service.mean():.0%}")


if __name__ == "__main__":
    main()
