"""Fetch the sitting High Court judges and the Supreme Court bench.

Law Inc is the main list (retirement, parent High Court, seniority); OneCourt adds
permanent date and Bar/Service entry and acts as the cross-check.
"""
import json
import re
import sys
from datetime import date

import pandas as pd
import requests
from bs4 import BeautifulSoup

from .common import DATA, RAW, court, name_similarity, same_full_name

URLS = {
    "lawinc.html": "https://law-inc.in/all-india-seniority.html",
    "onecourt_hc.json": "https://onecourt.in/data/judges/hc.json",
    "onecourt_sc.json": "https://onecourt.in/data/judges/sc.json",
}


class SourceChanged(RuntimeError):
    pass


def fetch(name, url):
    r = requests.get(url, headers={"User-Agent": "collegium-tracker/1.0"}, timeout=60)
    r.raise_for_status()
    r.encoding = "utf-8"
    (RAW / name).write_text(r.text, encoding="utf-8")


def iso(d):
    m = re.search(r"(\d\d)\.(\d\d)\.(\d{4})", d or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def parse_lawinc(text):
    soup = BeautifulSoup(text, "html.parser")
    table = next((t for t in soup.find_all("table") if "AIS" in t.get_text()[:200]), None)
    if table is None:
        raise SourceChanged("Law Inc: seniority table not found")
    head = [th.get_text(" ", strip=True).replace("↕", "").strip() for th in table.find_all("th")]
    want = ["AIS", "PHC-S", "SHC-S", "Hon'ble Justice", "Sitting HC", "PHC", "Appointment", "Retirement", "Remarks"]
    if head[: len(want)] != want:
        raise SourceChanged(f"Law Inc: columns changed: {head}")
    rows = []
    for tr in table.find_all("tr")[1:]:
        c = [" ".join(td.get_text(" ", strip=True).split()) for td in tr.find_all("td")]
        if len(c) < 9:
            continue
        ais, phcs, shcs, raw, sitting, parent, appt, ret, rem = c[:9]
        female = bool(re.search(r"\((Smt|Ms|Mrs|Kum|Kumari|Miss)\.?\)", raw))
        additional = bool(re.search(r"\bAddl\.", raw))
        name = re.sub(r"\((Smt|Ms|Mrs|Kum|Kumari|Miss)\.?\)|\[[A-Z]\]|\b(Acting )?Chief Justice\b|\bAddl\.", "", raw)
        cj = re.search(r"^(Acting )?Chief Justice w\.e\.f\.", rem)
        rows.append({
            "name": " ".join(name.split()),
            "parent_hc": court(parent),
            "current_hc": court(sitting),
            "appointed": iso(appt),
            "retires": iso(ret),
            "female": int(female),
            "additional": int(additional),
            "cj_since": iso(rem) if cj and not cj[1] else None,
            "acting_cj": int(bool(cj and cj[1])),
            "ais": int(ais),
            "remarks": rem,
        })
    df = pd.DataFrame(rows)
    bad = df[df[["parent_hc", "current_hc", "appointed", "retires"]].isna().any(axis=1)]
    if len(df) < 500 or len(bad):
        raise SourceChanged(f"Law Inc: {len(df)} rows, {len(bad)} unreadable:\n{bad.head()}")
    return df


def onecourt_judges(payload):
    return [dict(j, court=court(c["name"])) for c in payload["courts"].values() for j in c["judges"]]


def merge(law, one):
    """Attach OneCourt fields by court + name/date similarity. Unmatched rows stay blank."""
    pool = list(one)
    law = law.assign(source=None, permanent=None, in_onecourt=0)
    for i, a in law.iterrows():
        best, score = None, 0.0
        for k, b in enumerate(pool):
            if b["court"] != a.current_hc:
                continue
            s = name_similarity(a["name"], b["name"]) + 0.4 * (b["appointed"] == a.appointed)
            if s > score:
                best, score = k, s
        if score >= 0.95:
            b = pool.pop(best)
            law.loc[i, ["source", "permanent", "in_onecourt"]] = [b.get("source"), b.get("permanent"), 1]
    return law, pool


def distinct_names(law):
    """Different judges can share a name, and the app looks judges up by it."""
    shared = law["name"].duplicated(keep=False)
    label = law["name"].where(~shared, law["name"] + " (" + law.parent_hc + ")")
    again = label.duplicated(keep=False)
    return law.assign(name=label.where(~again, label.str[:-1] + ", " + law.appointed.str[:4] + ")"))


def diff(old, new):
    key = lambda d: {(r["name"], r.appointed): r for _, r in d.iterrows()}
    a, b = key(old), key(new)
    changed = [
        (k[0], f, a[k][f], b[k][f])
        for k in a.keys() & b.keys()
        for f in ("parent_hc", "current_hc", "retires", "cj_since")
        if str(a[k][f]) != str(b[k][f]) and not (pd.isna(a[k][f]) and pd.isna(b[k][f]))
    ]
    return sorted(k[0] for k in b.keys() - a.keys()), sorted(k[0] for k in a.keys() - b.keys()), changed


def main(offline=False):
    RAW.mkdir(parents=True, exist_ok=True)
    if not offline:
        for name, url in URLS.items():
            fetch(name, url)
    law = parse_lawinc((RAW / "lawinc.html").read_text(encoding="utf-8"))
    hc = json.loads((RAW / "onecourt_hc.json").read_text())
    sc = json.loads((RAW / "onecourt_sc.json").read_text())["supremeCourt"]
    bench = pd.DataFrame(sc["judges"])
    bench["parent_hc"] = bench["parentHC"].map(court)

    # A judge already sworn into the Supreme Court is no longer a High Court judge.
    elevated = [
        i for i, a in law.iterrows()
        if any(a.parent_hc == b.parent_hc and same_full_name(a["name"], b.name)
               for b in bench.itertuples())
    ]
    for i in elevated:
        print(f"Dropping {law.loc[i, 'name']}: now on the Supreme Court")
    law = law.drop(index=elevated)

    law, unmatched = merge(law, onecourt_judges(hc))
    law = distinct_names(law)
    courts = pd.DataFrame(
        [{"court": court(c["name"]), "sanctioned": c["sanctioned"]} for c in hc["courts"].values()]
    )
    courts["working"] = courts.court.map(law.current_hc.value_counts()).fillna(0).astype(int)

    out = DATA / "judges_current.csv"
    if out.exists():
        added, removed, changed = diff(pd.read_csv(out), law)
        print(f"Since last run: +{len(added)} -{len(removed)} ~{len(changed)}")
        for line in [*(f"  added {n}" for n in added), *(f"  removed {n}" for n in removed),
                     *(f"  changed {n}: {f} {x} -> {y}" for n, f, x, y in changed)]:
            print(line)
    law.sort_values("ais").to_csv(out, index=False)
    bench[["rank", "name", "dob", "appointed", "retires", "parent_hc"]].to_csv(DATA / "sc_bench.csv", index=False)
    courts.sort_values("court").to_csv(DATA / "courts.csv", index=False)
    (DATA / "asof.json").write_text(json.dumps({"collected": date.today().isoformat(),
                                                "onecourt_asof": hc["meta"].get("asOn")}))
    print(f"{len(law)} sitting judges; {int(law.in_onecourt.sum())} matched to OneCourt; "
          f"{len(unmatched)} only in OneCourt: {[u['name'] for u in unmatched]}")


if __name__ == "__main__":
    main(offline="--offline" in sys.argv)
