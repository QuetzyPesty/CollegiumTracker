"""Refresh judges and predictions: `python update_data.py` (add --offline to reuse downloads)."""
import sys

from tracker import collect, history, model

if __name__ == "__main__":
    offline = "--offline" in sys.argv
    collect.main(offline=offline)
    history.main()  # downloads only what is missing
    model.main()
