"""ALL-INDIA Level 2: pure rules (no I/O), shared by the builder and the tests. ADR-0020.

Tiers (ADR-0020 section 5): a unit-year starts from its state's ALLINDIA_L0 tier and is only ever moved DOWN, with
a reason: no certified polygon -> C; polygon shared or duplicated -> C; Tier A state without any usable
groundwater series under the M8 semantics rule -> B.
"""
from __future__ import annotations

from datetime import date

from level7c_features import checks

# ALLINDIA_L0_DATA.md section 5
STATE_TIER = {s: "A" for s in (
    "Andaman And Nicobar Islands", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh", "Chhattisgarh", "Haryana",
    "Himachal Pradesh", "Jammu And Kashmir", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Manipur",
    "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan",
    "The Dadra And Nagar Haveli And Daman And Diu", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal")}
STATE_TIER.update({s: "B" for s in ("Lakshadweep", "Sikkim")})
STATE_TIER.update({s: "C" for s in ("Andhra Pradesh", "Delhi", "Goa", "Gujarat", "Ladakh", "Maharashtra",
                                     "Puducherry", "Tamil Nadu", "Telangana")})
TIERS = ("A", "B", "C")
SEEN_ONCE_2025 = ("Madhya Pradesh", "Odisha", "Rajasthan")       # Level 4 scored 2025 once (ADR-0020 6.3)
ASSESSMENTS = (2017, 2020, 2022, 2023, 2024, 2025)
TARGET_YEARS = (2022, 2023, 2024, 2025)
FOUR = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
BOUNDARIES = (70.0, 90.0, 100.0)                                 # GEC 2015 stage-of-extraction class limits
NEAR_POINTS = 10.0
PRIOR_ALLOWLIST = frozenset({"prior_published_category", "prior_published_soe_pct",
                             "prior_distance_to_boundary_pct", "prior_soe_change_pct"})


def cutoff(t: int) -> date:
    return checks.cutoff(t)


def unit_tier(state: str, polygon_status: str, polygon_problem: str, state_has_gwl: bool) -> tuple[str, str]:
    """(tier, downgrade_reason). The reason is empty when the unit keeps its state's tier."""
    st = STATE_TIER[state]
    if st == "C":
        return "C", ""
    if polygon_status != "GEOMETRY_CERTIFIED":
        return "C", f"NO_CERTIFIED_POLYGON:{polygon_status}"
    if polygon_problem:
        return "C", polygon_problem
    if st == "A" and not state_has_gwl:
        return "B", "STATE_HAS_NO_USABLE_GWL_SERIES_UNDER_M8_RULE"
    return st, ""


def holdout_status(state: str, t: int) -> str:
    if t != 2025:
        return "DEVELOPMENT"
    return "SEEN_ONCE" if state in SEEN_ONCE_2025 else "SEALED"


def boundary_distance(soe: float | None) -> float | None:
    """SoE minus the nearest GEC class boundary (70/90/100 %), signed; a tie takes the lower boundary."""
    if soe is None:
        return None
    b = min(BOUNDARIES, key=lambda x: (abs(soe - x), x))
    return soe - b


def near_boundary(soe: float | None, points: float = NEAR_POINTS) -> bool:
    d = boundary_distance(soe)
    return d is not None and abs(d) <= points


def direction(prior: str, nxt: str) -> str:
    if prior not in FOUR or nxt not in FOUR:
        return "NA_SALINE"
    a, b = FOUR.index(prior), FOUR.index(nxt)
    return "same" if a == b else "better" if b < a else "worse"


def prior_features(history: list[tuple[int, str, float | None, str | None]], t: int) -> dict:
    """history: (assessment_year, category, SoE or None, availability ISO or None) of one LGD-identified unit.
    A* = latest year < T with availability <= C(T); A** = the next earlier such year (ADR-0020 section 3).
    A Saline prior is kept as the category 'Saline' (it is published), with no SoE."""
    c = cutoff(t)
    ok = sorted((h for h in history if h[0] < t and h[1] in FOUR + ("Saline",) and h[3] and date.fromisoformat(h[3]) <= c),
                key=lambda h: h[0])
    years = [h[0] for h in ok]
    if len(years) != len(set(years)):
        raise ValueError("two labels for one unit-year in the prior history")
    if not ok:
        return {"prior_published_category": "MISSING", "prior_published_soe_pct": None,
                "prior_distance_to_boundary_pct": None, "prior_soe_change_pct": None,
                "prior_assessment_year": None, "prior_availability": None}
    a = ok[-1]
    b = ok[-2] if len(ok) > 1 else None
    return {"prior_published_category": a[1], "prior_published_soe_pct": a[2],
            "prior_distance_to_boundary_pct": boundary_distance(a[2]),
            "prior_soe_change_pct": (a[2] - b[2]) if b and a[2] is not None and b[2] is not None else None,
            "prior_assessment_year": a[0], "prior_availability": a[3]}


def name_problems_v3(col: str) -> list[str]:
    """ADR-0017 / Step 4 forbidden patterns and ADR-0019 deny list, with the four ADR-0020 prior names allowed.
    Any other column carrying a stage-of-extraction ('soe') is refused."""
    lc = col.lower()
    out = []
    if col not in PRIOR_ALLOWLIST:
        if any(lc.startswith(p) or p in lc for p in checks.STEP4_FORBIDDEN):
            out.append("forbidden name pattern (ADR-0017 / Step 4)")
        if "soe" in lc:
            out.append("stage-of-extraction outside the ADR-0020 allowlist")
    if any(p in lc for p in checks.DENY_PATTERNS):
        out.append("label-derived input outside the ADR-0020 allowlist (ADR-0019 D1 deny list)")
    if "ms4" in lc or "msl" in lc:
        out.append("restricted GWL datatype (MS4/MSL)")
    return out


def dictionary_problems_v3(rows: list[dict]) -> list[str]:
    bad, seen = [], set()
    for r in rows:
        c = r["column"]
        if c in seen:
            bad.append(f"{c}: duplicate column")
        seen.add(c)
        if str(r["allowed_as_predictor"]) == "True":
            if r["role"] != "FEATURE":
                bad.append(f"{c}: predictor with role {r['role']}")
            if r["availability_status"] not in checks.OK_STATUSES:
                bad.append(f"{c}: predictor with availability {r['availability_status']}")
            bad += [f"{c}: {p}" for p in name_problems_v3(c)]
        elif r["role"] == "FEATURE":
            bad.append(f"{c}: role FEATURE but not allowed as predictor")
    return bad
