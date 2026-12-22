"""Refresh judges and predictions: `python update_data.py`
--offline reuses downloads; --judgments=2026 also recounts that year's judgments."""
import sys

from tracker import collect, history, judgments, model

if __name__ == "__main__":
    offline = "--offline" in sys.argv
    collect.main(offline=offline)
    history.main()  # downloads only what is missing
    model.main()
    for arg in sys.argv[1:]:
        if arg.startswith("--judgments="):
            year = int(arg.split("=")[1])
            judgments.main([year])
            judgments.current(year)
