"""Assessment-unit identity and label-to-unit join audit.

Hierarchy: State -> District -> Assessment unit (typed) -> Observation location. A unit's type is part of its identity:
a taluk and a firka with the same name are different units and are never interchangeable. A district-level feature is
never silently attached to a smaller unit: the join reports the level it actually used.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

UNIT_TYPES = ("BLOCK", "MANDAL", "TALUK", "FIRKA", "WATERSHED", "TEHSIL", "UNKNOWN")
MATCH_LEVELS = ("OFFICIAL_ID", "EXACT_NAME_IN_DISTRICT", "FUZZY_NAME", "DISTRICT_ONLY", "NONE")
VERIFIED_LEVELS = ("OFFICIAL_ID", "EXACT_NAME_IN_DISTRICT")       # fuzzy and district-only are never verified joins


def name_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").casefold())


@dataclass(frozen=True)
class UnitKey:
    state: str
    district: str
    unit_name: str
    unit_type: str

    def __post_init__(self):
        if self.unit_type not in UNIT_TYPES:
            raise ValueError(f"unit_type {self.unit_type!r} not in {UNIT_TYPES}")


def assert_same_unit_type(types) -> None:
    """Guard for experiments: one training set uses one unit type (e.g. Tamil Nadu taluk OR firka, never pooled)."""
    t = {x for x in types}
    if len(t) > 1:
        raise ValueError(f"mixed assessment-unit types in one experiment: {sorted(t)}")


def _types_by_state(units: list[dict]) -> dict:
    out = defaultdict(set)
    for u in units:
        out[u["state"]].add(u.get("unit_type") or "UNKNOWN")
    return out


def audit_units(units: list[dict]) -> list[dict]:
    """Findings on a unit reference (rows: state, district, unit_name, unit_type, optional unit_id, lat/lon)."""
    out = []
    by_key = defaultdict(list)
    by_name_state = defaultdict(set)
    by_id = defaultdict(list)
    for u in units:
        k = (u["state"], name_key(u["district"]), name_key(u["unit_name"]), u.get("unit_type") or "UNKNOWN")
        by_key[k].append(u)
        by_name_state[(u["state"], name_key(u["unit_name"]), u.get("unit_type") or "UNKNOWN")].add(u["district"])
        if u.get("unit_id"):
            by_id[u["unit_id"]].append(u)
        if (u.get("unit_type") or "UNKNOWN") == "UNKNOWN":
            out.append({"code": "UNIT_TYPE_UNKNOWN", "unit": u["unit_name"], "state": u["state"]})
        if u.get("lat") in (None, "") or u.get("lon") in (None, ""):
            out.append({"code": "MISSING_COORDINATES", "unit": u["unit_name"], "state": u["state"]})
    out += [{"code": "DUPLICATE_UNIT_IDENTITY", "key": k, "count": len(v)} for k, v in by_key.items() if len(v) > 1]
    out += [{"code": "UNIT_ID_SHARED", "unit_id": i, "count": len(v)} for i, v in by_id.items() if len(v) > 1]
    out += [{"code": "UNIT_NAME_IN_MULTIPLE_DISTRICTS", "key": k, "districts": sorted(v)}
            for k, v in by_name_state.items() if len(v) > 1]
    return out


def join_labels_to_units(labels: list[dict], units: list[dict]) -> list[dict]:
    """One result per label: matched unit (or None), match level, verified flag, candidates. Fuzzy never verifies."""
    by_id = defaultdict(list)
    exact = defaultdict(list)
    by_district = defaultdict(list)
    for u in units:
        if u.get("unit_id"):
            by_id[(u["state"], u["unit_id"])].append(u)
        exact[(u["state"], name_key(u["district"]), name_key(u["unit_name"]), u.get("unit_type") or "UNKNOWN")].append(u)
        by_district[(u["state"], name_key(u["district"]))].append(u)
    res = []
    for lb in labels:
        st, dk, nk = lb["state"], name_key(lb["district"]), name_key(lb["assessment_unit_name"])
        lt = lb.get("assessment_unit_type") or "UNKNOWN"
        cands, level = [], "NONE"
        if lb.get("assessment_unit_id") and by_id.get((st, lb["assessment_unit_id"])):
            cands, level = by_id[(st, lb["assessment_unit_id"])], "OFFICIAL_ID"
        elif lt == "UNKNOWN":                      # without a type, a name cannot establish identity
            cands = [u for t in UNIT_TYPES for u in exact.get((st, dk, nk, t), [])]
            level = "FUZZY_NAME" if cands else "NONE"
        else:
            cands = exact.get((st, dk, nk, lt), [])
            level = "EXACT_NAME_IN_DISTRICT" if cands else "NONE"
        if not cands and by_district.get((st, dk)):
            level = "DISTRICT_ONLY"
        ok = level in VERIFIED_LEVELS and len(cands) == 1
        res.append({"record_id": lb.get("record_id"), "match_level": level, "n_candidates": len(cands),
                    "verified_join": ok, "ambiguous": len(cands) > 1,
                    "unit": cands[0] if ok else None,
                    "reason": "" if ok else ("ambiguous: several candidate units" if len(cands) > 1
                                              else f"not verified at level {level}")})
    return res
