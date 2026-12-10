"""Task C: assessment timeline, horizon alternatives, feature eligibility, leakage checks and evaluation readiness.

Nothing here joins full datasets or trains a model. Functions take small in-memory inputs and are unit-tested.
"""
from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from datetime import date

from offline_preparation.integration.schema import GWL_REFERENCES, et_gate, rain_window_total
from offline_preparation.modeling import gates
from offline_preparation.modeling.preprocess import MedianStandardizer

from .forecasting import ENV_DATA_START, cutoff, feature_window, reference_date

FOUR = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
PRE_MONSOON = (3, 4, 5)                  # Mar-May
POST_MONSOON = (10, 11, 12)              # Oct-Dec (Nov is the CGWB post-monsoon round)
MONSOON = (6, 9)                         # Jun-Sep inclusive


# ---------------------------------------------------------------- assessment timeline
def assessment_timeline(label_rows: list[dict], posted: dict[str, date | None]) -> dict:
    """Per state: assessment years that exist (not assumed annual), their documents and earliest posting dates."""
    out: dict = defaultdict(dict)
    for r in label_rows:
        y = int(r["assessment_year"])
        d = posted.get(r["source_doc_id"])
        e = out[r["state"]].setdefault(y, {"documents": set(), "earliest_posting": None})
        e["documents"].add(r["source_doc_id"])
        if d and (e["earliest_posting"] is None or d < e["earliest_posting"]):
            e["earliest_posting"] = d
    res = {}
    for st, years in out.items():
        ys = sorted(years)
        res[st] = {"years": ys, "missing_years_between": [y for y in range(ys[0], ys[-1] + 1) if y not in years],
                   "by_year": {y: {"documents": sorted(v["documents"]),
                                   "earliest_posting": v["earliest_posting"].isoformat() if v["earliest_posting"] else None,
                                   "reference_date": reference_date(y).isoformat(),
                                   "posting_lag_days": (v["earliest_posting"] - reference_date(y)).days
                                   if v["earliest_posting"] else None} for y, v in sorted(years.items())}}
    return res


def next_assessment(years: list[int], prediction_date: date) -> int | None:
    """The next assessment whose reference date lies after the prediction date (assessments are not annual)."""
    after = [y for y in sorted(years) if reference_date(y) > prediction_date]
    return after[0] if after else None


def horizon_alternatives(years: list[int]) -> list[dict]:
    """Alternatives for the operator; counts of usable target years given data from ENV_DATA_START."""
    alts = [("H0_SAME_YEAR_SCREENING", 0, "cutoff = reference date; NOT forecasting (uses the assessed water year)"),
            ("H12_RECOMMENDED", 12, "cutoff one year before the reference date"),
            ("H24_STRICT", 24, "cutoff two years before; safest if GWRA-T draws on the preceding water year")]
    out = []
    for name, h, note in alts:
        usable = [y for y in years if feature_window(y, h)[0] >= ENV_DATA_START]
        out.append({"alternative": name, "horizon_months": h, "note": note,
                    "cutoffs": {y: cutoff(y, h).isoformat() for y in years},
                    "target_years_with_full_12m_window_after_2020_01_01": usable})
    return out


# ---------------------------------------------------------------- groundwater
def gwl_eligibility(obs: list[dict], cut: date, window_start: date, min_readings: int = 4) -> dict:
    """obs: {date, value, reference, unit, sign_convention}. Depth below ground in metres is the canonical quantity.
    Elevation readings need a validated ground level and are NOT eligible; unknown sign conventions are refused."""
    probs = []
    future = [o for o in obs if o["date"] > cut]
    if future:
        raise ValueError(f"leakage: {len(future)} groundwater observations after cutoff {cut}")
    win = [o for o in obs if window_start <= o["date"] <= cut]
    refs = {o.get("reference") for o in win}
    if refs - set(GWL_REFERENCES) or not refs:
        probs.append(f"unknown reference {sorted(map(str, refs - set(GWL_REFERENCES)))}")
    if "WATER_LEVEL_ELEVATION_M_AMSL" in refs:
        probs.append("elevation readings need validated ground level; not eligible")
    if {o.get("unit") for o in win} != {"m"}:
        probs.append("unit must be metres")
    signs = {o.get("sign_convention") for o in win}
    if signs - {"POSITIVE_DOWN", "NEGATIVE_DOWN"} or not signs:
        probs.append("sign convention not declared (NWDP telemetry depths are negative, manual depths positive)")
    depths = [(o["date"], -o["value"] if o.get("sign_convention") == "NEGATIVE_DOWN" else o["value"]) for o in win]
    years = {d.year for d, _ in depths}
    have_pre = any(d.month in PRE_MONSOON for d, _ in depths)
    have_post = any(d.month in POST_MONSOON for d, _ in depths)
    feats = {
        "level_statistics": len(depths) >= min_readings and not probs,
        "seasonal_change": have_pre and have_post and not probs,
        "trend": len(years) >= 2 and len(depths) >= min_readings and not probs,
        "coverage": {"readings": len(depths), "years": len(years), "pre_monsoon": have_pre, "post_monsoon": have_post},
    }
    return {"eligible": not probs and feats["level_statistics"], "problems": probs, "features": feats,
            "depths_m_positive_down": [v for _, v in depths] if not probs else []}


# ---------------------------------------------------------------- rainfall
def rainfall_features(daily: dict[date, float | None], cut: date, window_start: date, source_kind: str = "OBSERVATION",
                      min_coverage: float = 0.9) -> dict:
    """Totals only from observed days; a missing day is never 0. Normals are not observations."""
    if source_kind != "OBSERVATION":
        return {"eligible": False, "problems": [f"{source_kind} is not an observation (IMD normals are excluded)"]}
    if any(d > cut for d in daily):
        raise ValueError("leakage: rainfall days after cutoff were supplied")
    annual = rain_window_total(daily, window_start, cut, min_coverage)
    monsoon = []
    for y in range(window_start.year, cut.year + 1):
        s, e = date(y, MONSOON[0], 1), date(y, MONSOON[1], 30)
        if s >= window_start and e <= cut:
            monsoon.append({"year": y, **rain_window_total(daily, s, e, min_coverage)})
    complete = [m["total_mm"] for m in monsoon if m["total_mm"] is not None]
    return {"eligible": annual["total_mm"] is not None, "problems": [] if annual["total_mm"] is not None else
            [f"coverage {annual['coverage']:.2f} < {min_coverage}: total left missing, not zero"],
            "window_total_mm": annual["total_mm"], "window_coverage": round(annual["coverage"], 4),
            "monsoon": monsoon,
            "monsoon_variability_cv": (statistics.pstdev(complete) / statistics.mean(complete))
            if len(complete) >= 3 and statistics.mean(complete) > 0 else None,
            "variability_note": "needs >= 3 complete monsoons inside the window"}


def lagged_window_ok(lag_end: date, cut: date) -> bool:
    return lag_end <= cut


# ---------------------------------------------------------------- ET
def et_eligibility(meta: dict) -> dict:
    g = et_gate(meta)
    g["features_enabled"] = g["eligible"]
    g["note"] = "ET features stay disabled until quantity (actual/reference/potential), unit and source are verified"
    return g


# ---------------------------------------------------------------- leakage / identity / separation
def duplicate_targets(rows: list[dict]) -> list[tuple]:
    c = Counter((r["series_key"], r["target_year"]) for r in rows)
    return [k for k, n in c.items() if n > 1]


def temporal_separation_problems(rows: list[dict], train: list[int], test: list[int]) -> list[str]:
    if not test:
        return ["empty test set"]
    ty = {rows[i]["target_year"] for i in test}
    test_cut = min(rows[i]["cutoff"] for i in test)
    p = []
    if any(rows[i]["target_year"] >= min(ty) for i in train):
        p.append("a training target is not earlier than the test target year")
    if any(not rows[i].get("label_posted") or rows[i]["label_posted"] > test_cut for i in train):
        p.append("a training label was not publicly posted by the test cutoff")
    if {rows[i]["series_key"] for i in train} & {rows[i]["series_key"] for i in test} and \
            any(rows[i]["target_year"] in ty for i in train):
        p.append("same unit and target year on both sides")
    return p


def geographic_identity_problems(rows: list[dict]) -> list[str]:
    p = []
    tiers = {r["join_tier"] for r in rows}
    if len(tiers) > 1:
        p.append(f"mixed join tiers in one experiment: {sorted(tiers)}")
    p += [f"{r['record_id']}: no verified geography" for r in rows if r["join_tier"] == "NONE"]
    p += [f"{r['record_id']}: no district group" for r in rows if not r.get("district_group")]
    return p


def fit_train_only(train_rows: list[dict], other_rows: list[dict], cols: list[str]):
    """Preprocessing statistics come from training rows only; returns (model, train_X, other_X)."""
    m = MedianStandardizer().fit(train_rows, cols)
    return m, m.transform(train_rows), m.transform(other_rows)


# ---------------------------------------------------------------- evaluation readiness
def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = successes / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)


def class_support_assessment(test_counts: dict, min_support: int = 30) -> dict:
    """Per class: is the holdout large enough to report recall as reliable? Widest Wilson interval width shown."""
    out = {}
    for c in FOUR:
        n = int(test_counts.get(c, 0))
        w = wilson_interval(n // 2, n)
        out[c] = {"support": n, "reliable": n >= min_support,
                  "worst_case_95ci_width": round(w[1] - w[0], 3) if w else None,
                  "statement": "report with interval" if n >= min_support else
                  f"INSUFFICIENT_SUPPORT (<{min_support}): do not claim reliable {c} recall"}
    return out


def readiness(evidence: dict) -> dict:
    """Wraps offline_preparation gates; the operator approval gate is never passed by this code."""
    ev = dict(evidence)
    ev.pop("operator_training_approval", None)
    return gates.evaluate(ev)
