"""Training-table assembly (datasets A-D), column roles, missingness indicators, quality reports and split
manifests. No model is trained and no score is computed here.

Column roles (stored in each Parquet file's metadata under ``aquaviz_m8.column_roles``):
- identifier: row and unit identifiers (never predictors; used for grouping);
- audit: provenance, dates, statuses, limitations (never predictors);
- target: ``target_class`` (the official category) - the only use of the official category;
- predictor: numeric environmental features;
- missing_indicator: ``<predictor>_missing`` (1 when the predictor is null; the null is kept, never filled);
- quality: coverage counts and semantics statuses (report data quality; not proposed as predictors).
"""
from __future__ import annotations

import random
import statistics
from collections import Counter, defaultdict

from .feature_fusion import is_predictor

ID_COLS = ["row_id", "label_record_id", "label_record_ids_all", "mapping_record_id", "state", "district_as_published",
           "lgd_district_code", "assessment_unit_name", "assessment_unit_id", "geographic_unit_id", "unit_type",
           "unit_series", "source_family", "assessment_year"]
AUDIT_COLS = ["feature_start_date", "feature_cutoff_date", "cutoff_status", "cutoff_approved", "history_sufficient",
              "history_days_available", "boundary_source", "boundary_version", "geography_status",
              "mapping_confidence", "spatial_precision", "label_source_reference", "merged_series_rows",
              "limitations", "gwl_stations_used", "rain_stations_used", "dataset_status"]
TARGET_COL = "target_class"


def base_record(x: dict, hist: dict, has_geom: bool, dataset_status: str) -> dict:
    status = x.get("overall_status")
    return {
        "row_id": f"{x['geographic_unit_id']}|{x['assessment_year']}|{x['label_record_id']}",
        "label_record_id": x["label_record_id"], "label_record_ids_all": x.get("label_record_ids_all", x["label_record_id"]),
        "mapping_record_id": x["mapping_record_id"], "state": x["state"],
        "district_as_published": x.get("district_as_published"), "lgd_district_code": x.get("official_district_id_lgd") or None,
        "assessment_unit_name": x["assessment_unit_name"], "assessment_unit_id": x["assessment_unit_id"],
        "geographic_unit_id": x["geographic_unit_id"], "unit_type": x.get("official_unit_id_type") or x.get("unit_type_published"),
        "unit_series": x.get("unit_series_all") or x.get("unit_series"), "source_family": x.get("source_family"),
        "assessment_year": int(x["assessment_year"]),
        **{k: hist[k] for k in ("feature_start_date", "feature_cutoff_date", "cutoff_status", "cutoff_approved",
                                "history_sufficient", "history_days_available")},
        "boundary_source": x.get("geometry_source") or None,
        "boundary_version": (x.get("geometry_source") + " " + x.get("geometry_source_year", "")).strip() if has_geom else None,
        "geography_status": status,
        "mapping_confidence": ("CERTIFIED" if status == "CERTIFIED_IDENTITY_AND_GEOMETRY" else
                               "PROVISIONAL" if status == "HISTORICAL_GEOMETRY_REVIEW" else "DISTRICT_CONTEXT_ONLY"),
        "spatial_precision": "UNIT_POLYGON" if has_geom else "DISTRICT_CONTEXT_ONLY",
        "label_source_reference": x.get("label_source_reference"), "merged_series_rows": x.get("merged_series_rows", 1),
        "dataset_status": dataset_status,
        TARGET_COL: x["official_category"],
    }


def assemble(records: list[dict], never_predictors: list[str]) -> tuple[list[dict], list[str], dict]:
    """Add missing indicators; return rows, ordered columns and column roles."""
    feat_cols = sorted({k for r in records for k in r if k.startswith(("gwl_", "rain_", "ctx_district_"))})
    predictors = [c for c in feat_cols if is_predictor(c)]
    bad = [c for c in predictors if c in never_predictors or "category" in c or "soe" in c.split("_")
           or "extraction" in c or "resource" in c]
    if bad:
        raise AssertionError(f"never-predictor columns in predictors: {bad}")
    quality = [c for c in feat_cols if c not in predictors and c not in ("gwl_stations_used", "rain_stations_used")]
    miss = [f"{c}_missing" for c in predictors]
    for r in records:
        for c in predictors:
            r[f"{c}_missing"] = 1 if r.get(c) is None else 0
    cols = ID_COLS + AUDIT_COLS + [TARGET_COL] + predictors + miss + quality
    roles = {**{c: "identifier" for c in ID_COLS}, **{c: "audit" for c in AUDIT_COLS}, TARGET_COL: "target",
             **{c: "predictor" for c in predictors}, **{c: "missing_indicator" for c in miss},
             **{c: "quality" for c in quality}}
    return records, cols, roles


def feature_quality(dataset: str, rows: list[dict], roles: dict) -> list[dict]:
    out = []
    for c, role in roles.items():
        if role != "predictor":
            continue
        vals = [r.get(c) for r in rows]
        nums = [v for v in vals if isinstance(v, (int, float)) and v is not None]
        out.append({"dataset": dataset, "column": c, "rows": len(vals), "non_null": len(nums),
                    "null_fraction": round(1 - len(nums) / len(vals), 6) if vals else None,
                    "min": min(nums) if nums else None, "max": max(nums) if nums else None,
                    "mean": statistics.fmean(nums) if nums else None,
                    "std": statistics.stdev(nums) if len(nums) > 1 else None})
    return out


PREPROCESSING_SPEC = [
    "fit every imputer, scaler, encoder and feature selector on the training fold only, then apply to the "
    "validation/test fold",
    "never impute with statistics that include validation/test rows; keep the *_missing indicators",
    "do not use target_class or any never-predictor column (official category, SOE, extraction, resource) as input",
    "class weights / resampling computed from the training fold only",
    "group rows by geographic_unit_id so one unit's rows (all years, all merged series) never span train and test",
    "report Macro-F1, balanced accuracy, per-class precision/recall, Critical and Over-Exploited recall and the "
    "confusion matrix per fold; never regression R2",
]


def split_manifest(dataset: str, rows: list[dict], cfg: dict) -> dict:
    sc = cfg["splits"]
    gk, uk = sc["group_key"], sc["unit_key"]
    test_years = set(sc["chronological_test_years"])
    ids = [r["row_id"] for r in rows]
    if len(set(ids)) != len(ids):
        raise AssertionError(f"{dataset}: duplicate row_id")
    # chronological hold-out (train strictly earlier than the first test year)
    first_test = min(test_years) if test_years else None
    chrono = {"test_years": sorted(test_years),
              "train": sorted(r["row_id"] for r in rows if first_test and r["assessment_year"] < first_test),
              "test": sorted(r["row_id"] for r in rows if r["assessment_year"] in test_years)}
    chrono["excluded_between"] = sorted(set(ids) - set(chrono["train"]) - set(chrono["test"]))
    # spatial group k-fold by district; every row of a geographic unit takes the group of the unit's first row,
    # so a unit can never span folds even if its district code differed between records
    unit_group = {}
    for r in sorted(rows, key=lambda r: (r[uk], r["assessment_year"], r["row_id"])):
        unit_group.setdefault(r[uk], str(r.get(gk) or f"UNIT::{r[uk]}"))

    def g_of(r):
        return unit_group[r[uk]]

    groups = sorted(set(unit_group.values()))
    rng = random.Random(sc["seed"])
    order = groups[:]
    rng.shuffle(order)
    k = max(1, min(int(sc["spatial_folds"]), len(groups)))
    fold_of = {g: i % k for i, g in enumerate(order)}
    folds = defaultdict(list)
    for r in rows:
        folds[fold_of[g_of(r)]].append(r)
    spatial = []
    for i in range(k):
        test = folds.get(i, [])
        test_ids = {r["row_id"] for r in test}
        spatial.append({"fold": i, "test_groups": sorted({g_of(r) for r in test}),
                        "test": sorted(test_ids), "train": sorted(set(ids) - test_ids),
                        "test_class_counts": dict(Counter(r[TARGET_COL] for r in test)),
                        "test_series_counts": dict(Counter(r.get("unit_series") for r in test))})
    # spatio-temporal: test = test years in the fold's groups; train = earlier years outside those groups
    st = []
    for f in spatial:
        tg = set(f["test_groups"])
        st.append({"fold": f["fold"],
                   "test": sorted(r["row_id"] for r in rows if g_of(r) in tg and r["assessment_year"] in test_years),
                   "train": sorted(r["row_id"] for r in rows if g_of(r) not in tg
                                   and first_test and r["assessment_year"] < first_test)})
    checks = leakage_checks(rows, chrono, spatial, st, uk)
    return {"dataset": dataset, "rows": len(rows), "group_key": gk, "unit_key": uk, "seed": sc["seed"],
            "chronological": chrono, "spatial_group_kfold": spatial, "spatio_temporal": st,
            "series_counts": dict(Counter(r.get("unit_series") for r in rows)),
            "repeated_units": sum(1 for _, n in Counter(r[uk] for r in rows).items() if n > 1),
            "leakage_checks": checks, "preprocessing_rules": PREPROCESSING_SPEC,
            "scores": "none computed in M8 (no model trained)"}


def leakage_checks(rows, chrono, spatial, st, uk) -> dict:
    by_id = {r["row_id"]: r for r in rows}
    out = {}
    tr, te = set(chrono["train"]), set(chrono["test"])
    out["chronological_disjoint_rows"] = not (tr & te)
    out["chronological_train_before_test"] = (max((by_id[i]["assessment_year"] for i in tr), default=0)
                                              < min((by_id[i]["assessment_year"] for i in te), default=9999))
    ok_units, ok_disjoint = True, True
    for f in spatial + st:
        a, b = set(f["train"]), set(f["test"])
        ok_disjoint &= not (a & b)
        ok_units &= not ({by_id[i][uk] for i in a} & {by_id[i][uk] for i in b})
    out["spatial_folds_disjoint_rows"] = ok_disjoint
    out["no_geographic_unit_in_train_and_test"] = ok_units
    all_test = [i for f in spatial for i in f["test"]]
    out["every_row_tested_exactly_once"] = sorted(all_test) == sorted(by_id)
    if not all(out.values()):
        raise AssertionError(f"split leakage: {out}")
    return out
