"""Shared paths and normalisation for court and judge names."""
import hashlib
import re
from difflib import SequenceMatcher
from functools import lru_cache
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


def code_version():
    """Changes whenever the pipeline code does, so data built by older code is rebuilt."""
    code = b"".join(p.read_bytes() for p in sorted((ROOT / "tracker").glob("*.py")))
    return hashlib.sha256(code).hexdigest()[:16]


def court(name):
    """Canonical court name, or None for a blank / non-High-Court value (e.g. Bar)."""
    low = str(name).lower()
    # The pre-2019 common High Court at Hyadarabad mentions both states.
    if "andhra" in low and "telangana" in low:
        return "Andhra Pradesh"
    return next((c for c, pats in _COURTS.items() if any(p in low for p in pats)), None)


_TITLES = r"\b(mr|mrs|ms|miss|dr|prof|smt|shrimati|shri|sri|kumari|kum|justice|thiru|chief|acting|addl|j|cji|acj|hon'?ble|the|former|llb|llm|bsc|msc|b\\.sc|bar-at-law)\b\.?"


@lru_cache(maxsize=None)
def name_tokens(name):
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", str(name).lower())
    s = re.sub(_TITLES, " ", s)
    return tuple(t for t in re.split(r"[^a-z]+", s) if t)


def _above(x, y, threshold):
    """ratio(x, y) > threshold. The quick checks are cheap upper bounds, so most pairs stop early."""
    m = SequenceMatcher(None, x, y)
    return m.real_quick_ratio() > threshold and m.quick_ratio() > threshold and m.ratio() > threshold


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
    return _above("".join(name_tokens(a)), "".join(name_tokens(b)), 0.93)


def surname_and_initials(a, b):
    """The surname agrees and every initial of the shorter name appears in the longer one."""
    x, y = name_tokens(a), name_tokens(b)
    x, y = [t for t in x if t not in ("ba", "bl", "ma")], [t for t in y if t not in ("ba", "bl", "ma")]
    # Ratios of short words are fractions such as 6/7, so "> 0.8499" means "at least 0.85".
    if not x or not y or not _above(x[-1], y[-1], 0.8499):
        return False
    short, long_ = sorted((x, y), key=len)
    have = [t[0] for t in long_]
    for t in short[:-1]:
        for letter in (t if len(t) <= 2 else t[0]):
            if letter not in have:
                return False
            have.remove(letter)
    return True
