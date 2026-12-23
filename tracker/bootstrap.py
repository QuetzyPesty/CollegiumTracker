"""Build the data when the app needs it: a fresh deploy has no data/ folder, and it goes stale."""
import json
from datetime import date

from . import collect, history, judgments, model
from .common import DATA

MAX_AGE_DAYS = 7
MARKER = DATA / "model_report.json"  # written last by the model step
NEEDED = (MARKER, DATA / "paths.json", DATA / "scenarios.csv")  # an older build lacks some of these


def age_days():
    """Days since the judge lists were collected, or None if there is no complete build."""
    if not all(path.exists() for path in NEEDED):
        return None
    collected = date.fromisoformat(json.loads((DATA / "asof.json").read_text())["collected"])
    return (date.today() - collected).days


def build(progress=lambda message: None):
    progress("Fetching the judge lists")
    collect.main()
    progress("Linking past judges to Supreme Court appointments")
    history.main()
    progress("Fitting and testing the models")
    model.main()
    year = date.today().year - 1
    progress(f"Counting {year} judgments")
    try:
        judgments.main([year])
        judgments.current(year)
    except Exception as e:  # optional information, never worth failing the app for
        print(f"Judgment counts skipped: {e}")


def ensure(progress=lambda message: None):
    """Build or refresh if needed. Returns a warning to show, or None.
    With older data to fall back on, a failed refresh is reported, not raised."""
    age = age_days()
    if age is not None and age < MAX_AGE_DAYS:
        return None
    try:
        build(progress)
    except Exception as e:
        if age is None:
            raise
        return f"Refresh failed, showing data that is {age} days old. ({type(e).__name__}: {e})"
    return None
