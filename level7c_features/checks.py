"""Level 7C: contract checks for the v2 H12 feature dictionary (ADR-0017 forbidden patterns + ADR-0019).

Pure functions (no I/O), shared by the builder and the tests.

Rules
  * A predictor (allowed_as_predictor = True) must have role FEATURE and an availability_status in OK_STATUSES.
  * Its name must not match an ADR-0017 / Step 4 forbidden pattern, except the single ADR-0019 D1 allowlisted name
    ``prior_published_category``.
  * ADR-0019 D1 also forbids every other label-derived input: the prior's age, a second prior, neighbour or aggregate
    categories, transitions, target encodings (DENY_PATTERNS).
  * Static covariates use the latest vintage whose publication date is <= C(T) = 31 March T-1 (ADR-0019 D3);
    otherwise the value is missing.
"""
from __future__ import annotations

from datetime import date

STEP4_FORBIDDEN = ("official_", "stage", "extraction", "resource", "recharge", "category", "label", "future_",
                   "publication", "posted", "witness", "baseline_", "source_", "scenario_", "sensitivity_",
                   "fit_eligible", "abstention")
ADR0019_ALLOWLIST = frozenset({"prior_published_category"})
DENY_PATTERNS = ("years_since", "prior_age", "category_age", "prev_category", "category_prev", "second_prior",
                 "prior2", "neighbour", "neighbor", "transition", "target_enc", "unit_enc", "district_category",
                 "state_category")
OK_STATUSES = frozenset({"OK_OBSERVATION_DATE_LE_CUTOFF", "OK_APPROVED_LABEL_DATE_LE_CUTOFF",
                         "OK_VINTAGE_PUBLISHED_LE_CUTOFF", "OK_STATIC_ADMINISTRATIVE"})
PREDICTOR_ROLES = frozenset({"FEATURE"})


def cutoff(t: int) -> date:
    """ADR-0017: C(T) = 31 March T-1."""
    return date(t - 1, 3, 31)


def name_problems(col: str) -> list[str]:
    lc = col.lower()
    out = []
    if col not in ADR0019_ALLOWLIST and any(lc.startswith(p) or p in lc for p in STEP4_FORBIDDEN):
        out.append("forbidden name pattern (ADR-0017 / Step 4)")
    if any(p in lc for p in DENY_PATTERNS):
        out.append("label-derived input other than prior_published_category (ADR-0019 D1)")
    if "ms4" in lc or "msl" in lc:
        out.append("restricted GWL datatype (MS4/MSL)")
    return out


def dictionary_problems(rows: list[dict]) -> list[str]:
    """Problems in a v2 dictionary; an empty list means it passes."""
    bad = []
    seen = set()
    for r in rows:
        c = r["column"]
        if c in seen:
            bad.append(f"{c}: duplicate column")
        seen.add(c)
        pred = str(r["allowed_as_predictor"]) == "True"
        if pred:
            if r["role"] not in PREDICTOR_ROLES:
                bad.append(f"{c}: predictor with role {r['role']}")
            if r["availability_status"] not in OK_STATUSES:
                bad.append(f"{c}: predictor with availability {r['availability_status']}")
            bad += [f"{c}: {p}" for p in name_problems(c)]
        elif r["role"] == "FEATURE":
            bad.append(f"{c}: role FEATURE but not allowed as predictor")
    return bad


def latest_vintage(vintages: list[tuple[str, str]], t: int) -> str | None:
    """vintages: [(vintage_id, publication_date ISO)]. The latest vintage published on or before C(T), else None."""
    ok = [(pub, v) for v, pub in vintages if date.fromisoformat(pub) <= cutoff(t)]
    return max(ok)[1] if ok else None


def sen_slope(points: list[tuple[float, float]]) -> float | None:
    """Theil-Sen slope: median of pairwise slopes over distinct x. None with fewer than two distinct x."""
    s = []
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            (x1, y1), (x2, y2) = points[i], points[j]
            if x2 != x1:
                s.append((y2 - y1) / (x2 - x1))
    if not s:
        return None
    s.sort()
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def zscores(values: list[float | None], min_n: int = 5) -> list[float | None]:
    """Z-scores within one group (sample sd); all None if fewer than min_n values or zero spread."""
    xs = [v for v in values if v is not None]
    if len(xs) < min_n:
        return [None] * len(values)
    m = sum(xs) / len(xs)
    sd = (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5
    if sd == 0:
        return [None] * len(values)
    return [None if v is None else (v - m) / sd for v in values]
