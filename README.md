# Collegium Tracker

Estimates each sitting High Court judge's chance of being elevated to the Supreme Court of India.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python update_data.py
.venv/bin/streamlit run app.py
```

The app opens on http://localhost:3005.

## Refreshing

`update_data.py` downloads the current lists, prints which judges were added, removed or changed, refits
the models and rewrites `data/`. It stops with an error if a source's layout changes.

| Source | Used for | How current |
|--------|----------|-------------|
| [Law Inc](https://law-inc.in/all-india-seniority.html) | Sitting judges, seniority, retirement | Dated on the page |
| [OneCourt](https://onecourt.in) | Cross-check, permanent date, Bar/Service, Supreme Court bench | Rebuilt daily |
| [TCPD-IJD](https://github.com/tcpd/Judiciary-Data) | History to train on (non-commercial use only) | Ends about 2022 |
| Wikipedia | Every Supreme Court judge, to know who was elevated | Volunteer-edited |
| [eCourts open data](https://github.com/vanga/indian-high-court-judgments) | Judgment counts (CC-BY-4.0) | Synced daily |

Best future sources: OneCourt's JSON feed for day-to-day changes, checked against the Department of
Justice's monthly lists and the [collegium resolutions](https://www.sci.gov.in/collegium-resolutions/).
Law Inc and OneCourt are private sites with no stated reuse terms; ask them before relying on them.
