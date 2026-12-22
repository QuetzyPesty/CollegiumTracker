"""Judgments per High Court judge per year, from the open eCourts dataset (CC-BY-4.0):
https://github.com/vanga/indian-high-court-judgments

A count of published judgments and orders naming the judge. It is not an official disposal rate:
courts differ widely in what they upload."""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import duckdb
import pandas as pd
import requests

from .common import DATA, court, same_full_name, surname_and_initials

BASE = "https://indian-high-court-judgments.s3.ap-south-1.amazonaws.com/"
CODES = "https://raw.githubusercontent.com/vanga/indian-high-court-judgments/HEAD/court-codes.json"


def files(year):
    out, token = [], None
    while True:
        params = {"list-type": 2, "prefix": f"metadata/parquet/year={year}/"}
        if token:
            params["continuation-token"] = token
        text = requests.get(BASE, params=params, timeout=60).text
        out += re.findall(r"<Key>([^<]+)", text)
        more = re.search(r"<NextContinuationToken>([^<]+)", text)
        if not more:
            return out
        token = more[1]


def count(key):
    con = duckdb.connect()
    con.execute("install httpfs; load httpfs")
    for attempt in range(3):
        try:
            df = con.execute(f"select court, judge, count(*) n from read_parquet('{BASE}{key}') group by 1, 2").df()
            break
        except duckdb.Error:
            if attempt == 2:
                raise
    df["year"] = int(re.search(r"year=(\d{4})", key)[1])
    return df


def current(year):
    """Write each sitting judge's count for one full year."""
    counts = pd.read_csv(DATA / "judgment_counts.csv")
    judges = pd.read_csv(DATA / "judges_current.csv", parse_dates=["appointed"])
    judges = judges[judges.appointed < f"{year}-01-01"]  # on the bench for the whole year
    roster = pd.DataFrame({"key": judges.index, "name": judges["name"], "hc": judges.current_hc})
    got = per_judge(counts[counts.year == year], roster)
    out = pd.DataFrame([{"name": judges.loc[k, "name"], "year": year, "judgments": n, "percentile": round(p, 2)}
                        for k, (n, p) in got.items()])
    out.to_csv(DATA / "judgments_current.csv", index=False)
    print(f"{year}: matched {len(out)} of {len(judges)} judges who served the whole year")
    return out, judges


def main(years):
    path = DATA / "judgment_counts.csv"
    old = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=["court", "judge", "n", "year"])
    frames = [old[~old.year.isin(years)]]
    for year in years:
        with ThreadPoolExecutor(8) as pool:
            got = list(pool.map(count, files(year)))
        frames += got
        print(year, len(got), "files", sum(int(g.n.sum()) for g in got), "judgments", flush=True)
        pd.concat(frames).to_csv(path, index=False)


def per_judge(counts, roster):
    """roster: rows of (key, name, hc) for judges who could have sat in that year.
    Returns {key: (judgments, percentile within the High Court)}; unmatched judges are absent."""
    out = {}
    path = DATA / "court_codes.json"
    if not path.exists():
        path.write_text(requests.get(CODES, timeout=60).text)
    codes = json.loads(path.read_text())
    names = {code.replace("~", "_"): court(name) for code, name in codes.items()}
    counts = counts.dropna(subset=["judge"]).assign(hc=counts.court.map(names))
    for hc, g in counts.groupby("hc"):
        here = roster[roster.hc == hc]
        totals = {}
        for names, n in zip(g.judge, g.n):
            for one in re.split(r",|\band\b|&", str(names)):
                totals[one.strip().upper()] = totals.get(one.strip().upper(), 0) + n
        found = {}
        for text, n in totals.items():
            hits = [r.key for r in here.itertuples() if same_full_name(r.name, text)]
            if not hits:
                hits = [r.key for r in here.itertuples() if surname_and_initials(r.name, text)]
            if len(hits) == 1:  # an ambiguous name is left unmatched
                found[hits[0]] = found.get(hits[0], 0) + n
        if found:
            ranks = pd.Series(found).rank(pct=True)
            out.update({k: (int(found[k]), float(ranks[k])) for k in found})
    return out


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]])
