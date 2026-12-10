"""Eligibility of each label row for each dataset, with explicit, auditable reasons.

Datasets:
- A strict_unit_level: certified unit geometry, sufficient history, unit-level groundwater features from verified
  semantics, rainfall (unit or district context), verified numeric ET at district level.
- D gwl_rainfall_variant: the rules of A without ET (built because ET semantics are unverified).
- C exploratory_partial: 4-class rows with certified or historical (2017-vintage) geometry, or with no unit
  geometry but a verified parent district (district context only); provisional semantics and partial coverage
  are allowed; each row carries its limitations. Never presented as a final training set.
- B district_level_if_supported: only if an independent official district-level target exists (none in M6).
Thresholds come from config ``eligibility`` (justification stored there).
"""
from __future__ import annotations

PRIMARY_GW_NUMERIC = ("gwl_mean", "gwl_median", "gwl_recent_3m_mean")


def _gw_ok(f: dict, e: dict, prefix: str = "gwl") -> list[str]:
    miss = []
    if (f.get(f"{prefix}_station_count") or 0) < e["gwl_min_stations"]:
        miss.append("GWL_NO_STATION_IN_UNIT")
    elif (f.get(f"{prefix}_months_observed") or 0) < e["gwl_min_observation_months_365d"]:
        miss.append("GWL_TOO_FEW_OBSERVED_MONTHS_365D")
    if e.get("gwl_require_pre_and_post_monsoon") and (f.get(f"{prefix}_premonsoon_depth") is None
                                                      or f.get(f"{prefix}_postmonsoon_depth") is None):
        miss.append("GWL_PRE_OR_POST_MONSOON_MISSING")
    return miss


def _rain_ok(f: dict, e: dict) -> list[str]:
    unit = f.get("rain_365d_mm") is not None and (f.get("rain_365d_stations") or 0) >= e["rainfall_min_stations"]
    ctx = (e.get("rainfall_allow_district_context", True) and f.get("ctx_district_rain_365d_mm") is not None
           and (f.get("ctx_district_rain_365d_stations") or 0) >= e["rainfall_min_stations"])
    return [] if (unit or ctx) else ["RAINFALL_365D_TOTAL_UNAVAILABLE"]


def _et_ok(f: dict, e: dict, et_numeric_allowed: bool) -> list[str]:
    if not et_numeric_allowed:
        return ["ET_UNIT_OR_QUANTITY_UNVERIFIED"]
    if (f.get("ctx_district_et_coverage_ratio") or 0) < e["et_min_day_fraction"]:
        return ["ET_DISTRICT_COVERAGE_BELOW_THRESHOLD"]
    return []


def evaluate(x: dict, hist: dict, f_strict: dict, f_expl: dict, cfg: dict, et_numeric_allowed: bool,
             has_unit_geometry: bool) -> dict:
    e = cfg["eligibility"]
    status = x.get("overall_status")
    res = {"A": [], "D": [], "C": [], "limitations": []}
    # label decision first
    if x["decision"] != "CANDIDATE":
        for k in ("A", "D", "C"):
            res[k] = list(x["decision_reasons"])
        return res
    # geography
    geo_strict = status in e["strict_geography_statuses"] and has_unit_geometry
    if not geo_strict:
        g = f"GEOGRAPHY_NOT_STRICT:{status}" + ("" if has_unit_geometry else ":NO_UNIT_GEOMETRY")
        res["A"].append(g)
        res["D"].append(g)
    # history
    if not hist["history_sufficient"]:
        res["A"].append("INSUFFICIENT_HISTORY_BEFORE_CUTOFF")
        res["D"].append("INSUFFICIENT_HISTORY_BEFORE_CUTOFF")
        res["limitations"].append("INSUFFICIENT_HISTORY")
    # groundwater (strict features use verified semantics only)
    gw = _gw_ok(f_strict, e)
    if gw and f_strict.get("gwl_semantics_status") == "NONE_USABLE" and (f_expl.get("gwl_station_count") or 0) > 0:
        gw = ["GWL_SEMANTICS_NOT_VERIFIED_FOR_PRIMARY_MODE"] + gw
    if (f_strict.get("gwl_station_count") or 0) == 0 and (f_strict.get("gwl_telemetric_station_count") or 0) > 0:
        gw.append("ONLY_SECONDARY_MODE_STATIONS_IN_UNIT")
    res["A"] += gw
    res["D"] += gw
    rn = _rain_ok(f_strict, e)
    res["A"] += rn
    res["D"] += rn
    res["A"] += _et_ok(f_strict, e, et_numeric_allowed)
    # exploratory
    expl_geo = status in e["exploratory_geography_statuses"] and has_unit_geometry
    ctx_only = (not has_unit_geometry and status in e.get("district_context_unit_statuses", [])
                and x.get("verified_parent_status") in e["district_context_parent_statuses"]
                and bool(x.get("official_district_id_lgd")))
    if not (expl_geo or ctx_only):
        res["C"].append(f"GEOGRAPHY_NOT_USABLE:{status}")
    if ctx_only:
        res["limitations"].append("NO_UNIT_GEOMETRY_DISTRICT_CONTEXT_ONLY")
    if status == "HISTORICAL_GEOMETRY_REVIEW":
        res["limitations"].append("HISTORICAL_GEOMETRY_PROVISIONAL_2017_VINTAGE")
    usable = [k for k, v in f_expl.items() if isinstance(v, float) and v is not None
              and (not ctx_only or k.startswith("ctx_district_"))
              and not k.endswith(("_coverage_ratio", "_refused_after_cutoff"))]
    if not usable:
        res["C"].append("NO_ENVIRONMENTAL_FEATURE_AVAILABLE")
    if f_expl.get("gwl_semantics_status") == "PROVISIONAL" or f_expl.get("gwl_telemetric_semantics_status") == "PROVISIONAL" \
            or f_expl.get("rain_semantics_status") == "PROVISIONAL":
        res["limitations"].append("PROVISIONAL_MEASUREMENT_SEMANTICS")
    if gw or rn:
        res["limitations"].append("PARTIAL_COVERAGE")
    return res


def exclusion_record(x: dict, reasons: list[str], dataset: str) -> dict:
    """One row for data/audit/m8/excluded_training_records.csv."""
    r = set(reasons)
    missing = sorted({("GWL" if s.startswith("GWL") or s == "ONLY_SECONDARY_MODE_STATIONS_IN_UNIT" else
                       "RAINFALL" if s.startswith("RAIN") else "ET" if s.startswith("ET_") else "") for s in r} - {""})
    geo = sorted(s for s in r if s.startswith(("GEOGRAPHY", "UNIT_IDENTITY")))
    conflict = sorted(s for s in r if s.startswith("CONFLICTING_TARGET"))
    invalid = sorted(s for s in r if s.startswith(("CATEGORY_NOT_IN", "M7_DUPLICATE", "SALINE")))
    resolvable, how = _resolvable(r)
    return {"dataset": dataset, "state": x.get("state"), "assessment_year": x.get("assessment_year"),
            "district_as_published": x.get("district_as_published"), "assessment_unit_name": x.get("assessment_unit_name"),
            "assessment_unit_id": x.get("assessment_unit_id"), "unit_series": x.get("unit_series"),
            "label_record_id": x.get("label_record_id"), "official_category": x.get("official_category"),
            "reason": ";".join(sorted(r)), "missing_dataset": ";".join(missing),
            "missing_geographic_evidence": ";".join(geo),
            "missing_temporal_history": "YES" if "INSUFFICIENT_HISTORY_BEFORE_CUTOFF" in r else "NO",
            "conflicting_target": ";".join(conflict) or "NO",
            "invalid_or_excluded_unit": ";".join(invalid) or "NO",
            "resolvable_later": resolvable, "how_resolvable": how}


def _resolvable(r: set) -> tuple[str, str]:
    if any(s.startswith("SALINE") for s in r):
        return "NO", "Saline is a separate class, not a training target"
    if "INSUFFICIENT_HISTORY_BEFORE_CUTOFF" in r:
        return "NO", "source data start 2020-01-01; earlier observations are out of collection scope (never invented)"
    if any(s.startswith("CATEGORY_NOT_IN") or s.startswith("M7_DUPLICATE") for s in r):
        return "NO", "not a separate training record"
    how = []
    if any(s.startswith("CONFLICTING_TARGET") for s in r):
        how.append("user verifies source precedence (identity, series, year, authority)")
    if any(s.startswith("UNIT_IDENTITY") for s in r):
        how.append("official evidence separating the conflated units")
    if any("NO_UNIT_GEOMETRY" in s for s in r):
        how.append("official unit boundaries (e.g. TN firka polygons) obtained")
    elif any(s.startswith("GEOGRAPHY") for s in r):
        how.append("official id / boundary certification of the unit")
    if any("SEMANTICS" in s or "UNVERIFIED" in s for s in r):
        how.append("measurement semantics verified (unit, sign, quantity)")
    if any(s.startswith(("GWL", "RAIN", "ET_DISTRICT", "ONLY_SECONDARY")) and "SEMANTICS" not in s for s in r):
        how.append("environmental collection completed for the unit and window")
    return ("YES" if how else "UNKNOWN"), "; ".join(how)
