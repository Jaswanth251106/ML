"""Versioned model-ready feature table schema and the adapters' semantic guards (ET gate, GWL reference, rainfall gaps).

One row = one assessment unit x assessment year x label source. Observations are aggregated into the row; an
observation is never a training example by itself.
"""
from __future__ import annotations

from datetime import date

SCHEMA_VERSION = "aquaviz.m8.feature_table.v1"
IDENTITY = ("state", "district", "unit_name", "unit_type", "assessment_year", "label_source")
PROVENANCE = ("gwl_source", "rainfall_source", "et_source", "geo_match_method", "geo_match_level", "date_range_start",
              "date_range_end", "feature_cutoff_date", "feature_available_utc", "validation_status")
COVERAGE = ("gwl_n_observations", "gwl_n_stations", "gwl_coverage_pct", "rain_n_days_observed", "rain_coverage_pct",
            "et_coverage_pct", "gwl_missing", "rain_missing", "et_missing")
TARGET = ("official_category",)          # target column: never a predictor
ENV_FEATURES = ("gwl_mean_depth_m", "gwl_median_depth_m", "gwl_trend_m_per_year", "gwl_premonsoon_depth_m",
                "gwl_postmonsoon_depth_m", "gwl_std_m", "gwl_recent_change_m", "rain_annual_mm", "rain_monsoon_mm",
                "rain_prev_year_mm")
ET_FEATURES = ("et_annual_mm", "et_seasonal_mm", "et_trend_mm_per_year")      # disabled until ET_GATE passes
COLUMNS = IDENTITY + PROVENANCE + COVERAGE + ENV_FEATURES + ET_FEATURES + TARGET
GWL_REFERENCES = ("DEPTH_BELOW_GROUND_M", "WATER_LEVEL_ELEVATION_M_AMSL")


def validate_row(row: dict, et_enabled: bool = False) -> list[str]:
    p = [f"missing column {c}" for c in COLUMNS if c not in row]
    if not et_enabled:
        p += [f"{c} must be empty while ET is not eligible" for c in ET_FEATURES if row.get(c) not in (None, "")]
    for c in ("gwl_coverage_pct", "rain_coverage_pct", "et_coverage_pct"):
        v = row.get(c)
        if v not in (None, "") and not 0 <= float(v) <= 100:
            p.append(f"{c} outside 0-100")
    try:
        if date.fromisoformat(str(row["date_range_end"])) > date.fromisoformat(str(row["feature_cutoff_date"])):
            p.append("date_range_end is after feature_cutoff_date (future information)")
    except (KeyError, ValueError):
        p.append("date_range_end / feature_cutoff_date missing or not ISO dates")
    return p


def et_gate(meta: dict) -> dict:
    """ET features become eligible only when quantity (actual/reference/potential), unit and source are verified."""
    need = {"quantity_type_verified": meta.get("quantity_type") in ("ACTUAL", "REFERENCE", "POTENTIAL")
            and meta.get("quantity_verified") is True,
            "unit_verified": meta.get("unit_verified") is True and bool(meta.get("unit")),
            "source_documented": bool(meta.get("source")), "coverage_documented": meta.get("coverage_pct") is not None}
    return {"eligible": all(need.values()), "checks": need,
            "blocked_by": sorted(k for k, v in need.items() if not v)}


def normalize_gwl(value: float, reference: str) -> dict:
    """Depth-below-ground (positive down) is the canonical quantity. An elevation reading cannot become a depth without
    a validated ground-level elevation, which this function does not guess."""
    if reference not in GWL_REFERENCES:
        raise ValueError(f"unknown groundwater reference {reference!r}; expected one of {GWL_REFERENCES}")
    if reference == "WATER_LEVEL_ELEVATION_M_AMSL":
        return {"depth_bgl_m": None, "status": "NEEDS_VALIDATED_CONVERSION", "raw": value}
    return {"depth_bgl_m": float(value), "status": "OK", "raw": value}


def rain_window_total(daily: dict, start: date, end: date, min_coverage: float = 0.9):
    """Sum over [start, end] of days with a value; None (not 0) when too few days are observed. A missing day is never 0."""
    n = (end - start).days + 1
    vals = [v for d, v in daily.items() if start <= d <= end and v is not None]
    cov = len(vals) / n
    return {"total_mm": sum(vals) if cov >= min_coverage else None, "coverage": cov, "days_observed": len(vals)}
