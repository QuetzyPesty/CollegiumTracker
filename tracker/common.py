"""Shared paths and normalisation for court and judge names."""
import re
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"

# Canonical parent High Court -> patterns found across the four sources.
_COURTS = {
    "Allahabad": ["allahabad", "oudh"],
    "Andhra Pradesh": ["andhra"],
    "Bombay": ["bombay", "nagpur"],
    "Calcutta": ["calcutta"],
    "Chhattisgarh": ["chhattisgarh"],
    "Delhi": ["delhi"],
    "Gauhati": ["gauhati", "assam"],
    "Gujarat": ["gujarat"],
    "Himachal Pradesh": ["himachal"],
    "Jammu & Kashmir": ["jammu", "j & k", "j&k"],
    "Jharkhand": ["jharkhand"],
    "Karnataka": ["karnataka", "mysore"],
    "Kerala": ["kerala"],
    "Madhya Pradesh": ["madhya pradesh"],
    "Madras": ["madras"],
    "Manipur": ["manipur"],
    "Meghalaya": ["meghalaya"],
    "Orissa": ["orissa", "odisha"],
    "Patna": ["patna"],
    "Punjab & Haryana": ["punjab"],
    "Rajasthan": ["rajasthan"],
    "Sikkim": ["sikkim"],
    "Telangana": ["telangana", "hyderabad"],
    "Tripura": ["tripura"],
    "Uttarakhand": ["uttarakhand", "uttaranchal"],
}


def court(name):
    """Canonical court name, or None for a blank / non-High-Court value (e.g. Bar)."""
    low = str(name).lower()
    # The pre-2019 common High Court at Hyadarabad mentions both states.
    if "andhra" in low and "telangana" in low:
        return "Andhra Pradesh"
    return next((c for c, pats in _COURTS.items() if any(p in low for p in pats)), None)


_TITLES = r"\b(mr|mrs|ms|miss|dr|prof|smt|shrimati|shri|sri|kumari|kum|justice|thiru|chief|acting|addl|j|cji|hon'?ble|the)\b\.?"


def name_tokens(name):
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", str(name).lower())
    s = re.sub(_TITLES, " ", s)
    return [t for t in re.split(r"[^a-z]+", s) if t]


def name_similarity(a, b):
    """0..1. Compares full words so initials vs expanded names still score."""
    x, y = name_tokens(a), name_tokens(b)
    if not x or not y:
        return 0.0
    full = SequenceMatcher(None, "".join(x), "".join(y)).ratio()
    longx, longy = {t for t in x if len(t) > 2}, {t for t in y if len(t) > 2}
    overlap = len(longx & longy) / max(1, min(len(longx), len(longy)))
    return max(full, 0.9 * overlap)


def same_full_name(a, b):
    """Strict test: the whole names must agree, not just one shared word."""
    return SequenceMatcher(None, "".join(name_tokens(a)), "".join(name_tokens(b))).ratio() > 0.93
