"""Build the data when the app needs it: a fresh deploy has no data/ folder, and it goes stale."""
import json
import threading
import time
from datetime import date

from . import collect, history, judgments, model
from .common import DATA, code_version

MAX_AGE_DAYS = 7
RETRY_SECONDS = 3600  # after a failed refresh, do not hammer the sources on every page load
NEEDED = ("model_report.json", "paths.json", "scenarios.csv", "asof.json", "model_params.json",
          "backtest_picks.csv")

_lock = threading.Lock()  # one visitor builds; the others wait for it
_failed = {"at": float("-inf"), "warning": None}


def usable():
    """Every file the app reads is there, even if old."""
    return all((DATA / name).exists() for name in NEEDED)


def age_days():
    """Days since the judge lists were collected, or None if there is no complete build."""
    if not usable():
        return None
    return (date.today() - date.fromisoformat(json.loads((DATA / "asof.json").read_text())["collected"])).days


def is_current():
    """Checked on every page load, never cached: hosting swaps the code under a running server."""
    age = age_days()
    stamp = DATA / "built_by.txt"
    return age is not None and age < MAX_AGE_DAYS and stamp.exists() and stamp.read_text() == code_version()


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
    with _lock:
        if is_current():
            return None
        if usable() and time.monotonic() - _failed["at"] < RETRY_SECONDS:
            return _failed["warning"]
        try:
            build(progress)
        except Exception as e:
            if not usable():
                raise
            _failed.update(at=time.monotonic(), warning=f"Refresh failed, showing data that is {age_days()} "
                                                        f"days old. ({type(e).__name__}: {e})")
            return _failed["warning"]
        return None
