"""State/UT identity for nationwide label records.

Canonical names and codes come from the archived LGD state list (data/raw/geography/administrative_references/lgd/
states.json, 36 entries). Printed state names in CGWB documents vary in spelling and in time (Orissa, Chhatisgarh,
'Andaman & Nicobar', the two UTs merged on 26 Jan 2020). Every alias below is a spelling of exactly one LGD state;
nothing is matched by similarity. A printed name that matches no alias is reported, never guessed.

Historical UTs: 'Dadra and Nagar Haveli' and 'Daman and Diu' were merged into LGD state 38 ('The Dadra And Nagar
Haveli And Daman And Diu'). Records printed under the old names keep the printed name and get state code 38 with
the flag HISTORICAL_UT_MERGED_2020; they are never re-labelled as the merged UT's units.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LGD_STATES = ROOT / "data/raw/geography/administrative_references/lgd/states.json"

# alias key (letters only, upper case) -> LGD stateNameEnglish
ALIASES = {
    "ORISSA": "Odisha",
    "CHHATISGARH": "Chhattisgarh", "CHATTISGARH": "Chhattisgarh", "CHHATTISHGARH": "Chhattisgarh",
    "ANDAMANNICOBAR": "Andaman And Nicobar Islands", "ANDAMANANDNICOBAR": "Andaman And Nicobar Islands",
    "ANDAMANNICOBARISLANDS": "Andaman And Nicobar Islands", "ANISLANDS": "Andaman And Nicobar Islands", "ANDAMANANDNICOBARISL": "Andaman And Nicobar Islands",
    "UTOFANDAMANANDNICOBARISLANDS": "Andaman And Nicobar Islands",
    "JAMMUKASHMIR": "Jammu And Kashmir",
    "NCTOFDELHI": "Delhi", "NCTDELHI": "Delhi",
    "PONDICHERRY": "Puducherry",
    "UTTARANCHAL": "Uttarakhand",
    "TAMILNADU": "Tamil Nadu",
    "DADRAANDNAGARHAVELI": "The Dadra And Nagar Haveli And Daman And Diu",
    "DADRANAGARHAVELI": "The Dadra And Nagar Haveli And Daman And Diu",
    "DAMANANDDIU": "The Dadra And Nagar Haveli And Daman And Diu",
    "DAMANDIU": "The Dadra And Nagar Haveli And Daman And Diu",
    "DADRAANDNAGARHAVELIANDDAMANANDDIU": "The Dadra And Nagar Haveli And Daman And Diu",
    "DADRANAGARHAVELIANDDAMANDIU": "The Dadra And Nagar Haveli And Daman And Diu",
    "DADRAANDNAGARHAVELIDAMANANDDIU": "The Dadra And Nagar Haveli And Daman And Diu",
    "DAMANDIUANDDADRANAGARHAVELI": "The Dadra And Nagar Haveli And Daman And Diu",
    "DAMANDIUDADRANAGARHAVELI": "The Dadra And Nagar Haveli And Daman And Diu",
    "MAHARASTRA": "Maharashtra", "JHARKHUND": "Jharkhand",
    "LAKSHDWEEP": "Lakshadweep", "LAKSAHDWEEP": "Lakshadweep",
}
HISTORICAL_UT = {"DADRAANDNAGARHAVELI", "DADRANAGARHAVELI", "DAMANANDDIU", "DAMANDIU"}

def key(text: str | None) -> str:
    return re.sub(r"[^A-Z]", "", (text or "").upper().replace("&", "AND"))


@lru_cache(maxsize=1)
def lgd_states() -> dict:
    """{stateNameEnglish: stateCode}."""
    data = json.loads(LGD_STATES.read_text(encoding="utf-8"))
    return {s["stateNameEnglish"].strip(): int(s["stateCode"]) for s in data}


@lru_cache(maxsize=1)
def _table() -> dict:
    t = {key(n): n for n in lgd_states()}
    for a, n in ALIASES.items():
        t[a] = n
    # 'The Dadra...' is also printed without 'The'
    t[key("Dadra And Nagar Haveli And Daman And Diu")] = "The Dadra And Nagar Haveli And Daman And Diu"
    return t


def match_state(text: str | None) -> dict | None:
    """Printed state text -> {name, lgd_code, flags} or None. Exact alias match only."""
    k = key(text)
    if not k:
        return None
    name = _table().get(k)
    if not name:
        return None
    flags = ["HISTORICAL_UT_MERGED_2020"] if k in HISTORICAL_UT else []
    return {"name": name, "lgd_code": lgd_states()[name], "flags": flags}


def is_state_prefix(text: str | None) -> bool:
    """True if the text is the start of a known state name (a name wrapped onto the next line)."""
    k = key(text)
    return bool(k) and len(k) >= 3 and any(a.startswith(k) and a != k for a in _table())
