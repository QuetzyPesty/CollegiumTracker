# Collegium Tracker

Estimates each sitting High Court judge's chance of being elevated to the Supreme Court of India.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python update_data.py --judgments=2025
npm start
```

The app opens on http://localhost:3005.

| Page | What is there |
|------|---------------|
| Home | Find a judge, leading candidates, the Supreme Court at a glance |
| Judges | Full list, two-judge comparison, your watchlist |
| Look ahead | Seat-by-seat forecast, the collegium |
| Patterns | Career paths and High Court representation |
| Track record | Time machine over past years, how the model is tested |

A judge's profile explains the estimate, runs what-if scenarios and downloads as one page. The forecast and
scenarios are untested uses of the model; treat them as exploration.

## Hosting on Streamlit Community Cloud

Point the app at this repository, the branch you want and `app.py`. No secrets are needed. The first visit
builds the data (about a minute); it is rebuilt when a week old. A public app shows these estimates for named
judges to anyone, and the history dataset is for non-commercial use only.

## Refreshing

`update_data.py` downloads the current lists, prints which judges were added, removed or changed, refits
the models and rewrites `data/`. `data/` is not committed: the sources are not ours to redistribute. It stops with an error if a source's layout changes.

| Source | Used for | How current |
|--------|----------|-------------|
| [Law Inc](https://law-inc.in/all-india-seniority.html) | Sitting judges, seniority, retirement | Dated on the page |
| [OneCourt](https://onecourt.in) | Cross-check, permanent date, Bar/Service, Supreme Court bench | Rebuilt daily |
| [TCPD-IJD](https://github.com/tcpd/Judiciary-Data) | History to train on (non-commercial use only) | Ends about 2022 |
| Wikipedia | Every Supreme Court judge and High Court Chief Justice | Volunteer-edited |
| [eCourts open data](https://github.com/vanga/indian-high-court-judgments) | Judgment counts (CC-BY-4.0) | Synced daily |

Best future sources: OneCourt's JSON feed for day-to-day changes, checked against the Department of
Justice's monthly lists and the [collegium resolutions](https://www.sci.gov.in/collegium-resolutions/).
Law Inc and OneCourt are private sites with no stated reuse terms; ask them before relying on them.

## Data citation

"TCPD Judiciary (TCPD-IJD), 1950–2021", Trivedi Centre for Political Data, Ashoka University.
Codebook: "TCPD Judiciary (TCPD-IJD), 1950-2021 Codebook 1.0", same publisher. Non-commercial use only;
the Centre does not endorse this project.
