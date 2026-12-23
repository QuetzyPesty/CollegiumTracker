"""Every High Court Chief Justice, from Wikipedia's list of former Chief Justices.

The list covers judges whether or not they later reached the Supreme Court, which the biography-based
history data does not do evenly."""
import io
import re

import pandas as pd
import requests

from .common import RAW, court, name_similarity, surname_and_initials

URL = "https://en.wikipedia.org/wiki/List_of_former_chief_justices_of_the_high_courts_of_India"


def _date(value):
    m = re.search(r"(\d{1,2} [A-Z][a-z]+ \d{4})", str(value))
    return pd.to_datetime(m[1], format="%d %B %Y", errors="coerce") if m else pd.NaT


def fetch_missing():
    path = RAW / "wiki_cj.html"
    if not path.exists():
        r = requests.get(URL, headers={"User-Agent": "collegium-tracker/1.0"}, timeout=120)
        r.raise_for_status()
        path.write_bytes(r.content)


def load():
    """One row per spell as (Acting) Chief Justice."""
    from bs4 import BeautifulSoup

    fetch_missing()
    soup = BeautifulSoup((RAW / "wiki_cj.html").read_text(encoding="utf-8"), "html.parser")
    out = []
    for table in soup.select("table.wikitable"):
        heading = table.find_previous(["h2", "h3"]).get_text(strip=True)
        at = court(heading)
        if "High Court" not in heading or at is None or "arranged" in heading:
            continue
        t = pd.read_html(io.StringIO(str(table)))[0]
        t.columns = [str(c[-1] if isinstance(c, tuple) else c).lower() for c in t.columns]
        pick = lambda *words: [c for c in t.columns if all(w in c for w in words)]
        appointed = pick("date of", "appointment")
        if not appointed or not pick("parent"):
            continue
        for _, r in t.iterrows():
            out.append({
                "name": re.sub(r"\[.*?\]|\(.*?\)", "", str(r["name"])).strip(),
                "court": at,
                "start": _date(r[appointed[0]]),
                "parent_hc": court(r[pick("parent")[0]]),
                "hc_appointed": _date(r[appointed[1]]) if len(appointed) > 1 else pd.NaT,
                "acting": int(not re.match(r"\s*\d", str(r.iloc[0]))),
            })
    d = pd.DataFrame(out).dropna(subset=["start"]).drop_duplicates(["name", "court", "start"])
    if len(d) < 800:
        raise RuntimeError(f"Chief Justice list changed: only {len(d)} rows parsed")
    return d.sort_values("start").reset_index(drop=True)


def link(spells, judges):
    """The index in `judges` for each spell, matched on appointment date and name; -1 if none."""
    out = []
    for s in spells.itertuples():
        found = -1
        if pd.notna(s.hc_appointed):
            gap = (judges.appointed - s.hc_appointed).dt.days.abs()
            near = judges[(gap <= 450) & ((judges.parent_hc == s.parent_hc) | (gap <= 45))]
            near = near[pd.Series([surname_and_initials(n, s.name) for n in near.name], near.index, dtype=bool)]
            if len(near):
                score = pd.Series({k: name_similarity(n, s.name) - gap[k] / 1000 for k, n in near.name.items()},
                                  dtype=float)
                found = score.idxmax()
        out.append(found)
    return pd.Series(out, spells.index)
