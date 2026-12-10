"""Normalization helpers. Originals are always kept next to the normalized value; nothing is recomputed.

* ``normalize_category``: maps the published category text to the project's names (Safe, Semi-Critical, Critical,
  Over-Exploited, Saline). Text it does not recognise is returned as None and the record is flagged; it is never
  guessed.
* ``parse_number``: decimal text exactly as printed is kept as a string; only the numeric check is done here.
* ``project_band``: the project's extraction-stage band, used only to FLAG disagreements with the published
  category for review. It never replaces the published category.
"""
from __future__ import annotations

import re
import unicodedata

CATEGORY_PATTERNS = [
    ("Over-Exploited", re.compile(r"^\s*over[\s\-_]*exploit(ed)?\s*$|^\s*o\.?\s*e\.?\s*$", re.I)),
    ("Semi-Critical", re.compile(r"^\s*semi[\s\-_]*critical\s*$|^\s*s\.?\s*c\.?\s*$", re.I)),
    ("Critical", re.compile(r"^\s*critical\s*$", re.I)),
    ("Safe", re.compile(r"^\s*safe\s*$", re.I)),
    ("Saline", re.compile(r"^\s*saline\s*$", re.I)),
]
CATEGORY_WORDS = re.compile(r"over[\s\-]*exploited|semi[\s\-]*critical|critical|safe|saline", re.I)
NUM = re.compile(r"^-?\d+(\.\d+)?$")


def normalize_category(text: str | None) -> str | None:
    if text is None:
        return None
    t = " ".join(str(text).split())
    for name, rx in CATEGORY_PATTERNS:
        if rx.match(t):
            return name
    return None


def parse_number(text) -> str | None:
    """The printed decimal text if it is a plain number, else None (commas inside numbers are removed)."""
    if text is None:
        return None
    t = str(text).strip().replace(",", "")
    return t if NUM.match(t) else None


def project_band(soe_pct: str | None) -> str | None:
    if soe_pct is None:
        return None
    v = float(soe_pct)
    return "Safe" if v <= 70 else "Semi-Critical" if v <= 90 else "Critical" if v <= 100 else "Over-Exploited"


def normalize_name(name: str | None) -> str | None:
    """Matching key only (upper case, ASCII, single spaces, no punctuation). The original stays in its own field."""
    if not name:
        return None
    t = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", " ", t).strip().upper()
    return re.sub(r"\s+", " ", t) or None


def normalize_state(name: str | None) -> str | None:
    n = normalize_name(name)
    if not n:
        return None
    aliases = {"ORISSA": "ODISHA", "MADHYA PRADESH": "MADHYA PRADESH", "MP": "MADHYA PRADESH",
               "TAMILNADU": "TAMIL NADU"}
    n = aliases.get(n.replace(" ", ""), aliases.get(n, n))
    return {"MADHYA PRADESH": "Madhya Pradesh", "ODISHA": "Odisha", "RAJASTHAN": "Rajasthan",
            "TAMIL NADU": "Tamil Nadu"}.get(n, name.strip())
