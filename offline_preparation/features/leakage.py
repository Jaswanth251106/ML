"""Leakage guards: feature cutoff rule, forbidden predictors, label-unit separation.

Prediction convention (documented, not yet operator-approved): a row for assessment year Y uses observations dated on or
before the cutoff (default 31 March of Y, the 'as on 31.3' basis). Same-water-year screening, not forecasting, unless the
cutoff is moved at least one assessment cycle earlier.
"""
from __future__ import annotations

from datetime import date

FORBIDDEN_PREDICTOR_PREFIXES = ("official_", "stage_of_extraction", "extraction_stage", "annual_extractable",
                                "annual_groundwater_extraction", "annual_groundwater_recharge", "category", "label",
                                "net_ground_water_availability", "future_")


def default_cutoff(assessment_year: int) -> date:
    return date(assessment_year, 3, 31)


def forbidden_predictors(columns) -> list[str]:
    return [c for c in columns if any(c.casefold().startswith(p) for p in FORBIDDEN_PREDICTOR_PREFIXES)]


def future_observations(obs_dates, cutoff: date) -> list[date]:
    return [d for d in obs_dates if d > cutoff]


def assert_no_leakage(feature_columns, obs_dates, cutoff: date) -> None:
    bad = forbidden_predictors(feature_columns)
    fut = future_observations(obs_dates, cutoff)
    if bad or fut:
        raise ValueError(f"leakage: forbidden predictors {bad}; {len(fut)} observations after cutoff {cutoff}")
