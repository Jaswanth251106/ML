"""Task 4: genuine future-forecasting row and evaluation specification (planning and validation only; no training).

Target: the published official GEC category of an assessment unit for assessment year T ("as on 31 March T").
Prediction is made at a cutoff C(T) = 31 March T minus a horizon (default 12 months: 31 March T-1), i.e. one full water
year before the assessment's reference date. Every input must be dated on or before C(T):
  * environmental observations: obs_date <= C(T), inside a look-back window ending at C(T);
  * earlier official labels: only if the document carrying them was publicly posted on or before C(T), and only for the
    separate persistence baseline, never as features of the environmental-input model;
  * official extraction stages / resources / categories are never predictors (offline_preparation leakage guard).
Unit types are never mixed: one experiment per resolved unit type (BLOCK, TALUK, FIRKA, URBAN_AREA, ...).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

from offline_preparation.features.leakage import forbidden_predictors
from offline_preparation.geography.hierarchy import assert_same_unit_type
from offline_preparation.modeling.splits import grouped_folds

from .common import letters

ENV_DATA_START = date(2020, 1, 1)          # NWDP target start (bulk acquisition, ADR-0016)
DEFAULT_HORIZON_MONTHS = 12
DEFAULT_LOOKBACK_MONTHS = 12
TRAINABLE_TYPES = ("BLOCK", "TALUK", "FIRKA", "MANDAL", "URBAN_AREA")
FOUR = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")

SPEC = {
    "schema": "aquaviz.m9.forecast_rows.v0 (proposal, not approved)",
    "target": "official GEC category (four classes) of one assessment unit for assessment year T, as printed",
    "target_reference_date": "31 March T (the 'as on 31st March T' basis of GWRA-T)",
    "prediction_cutoff": "C(T) = 31 March T minus horizon; default horizon 12 months -> C(T) = 31 March T-1",
    "horizons_months_supported": [12, 24],
    "feature_window": "look-back window ending at C(T); default 12 months; every observation obs_date <= C(T)",
    "environmental_data_start": ENV_DATA_START.isoformat(),
    "first_target_year_with_full_window": "T = 2022 at the default horizon and look-back (window Apr 2020 - Mar 2021)",
    "label_availability": "a label is known at date D only if its document's repository posting date <= D "
                          "(posting date is the earliest documented availability; unknown date = not known)",
    "prior_labels": "allowed only in a separate persistence baseline (latest label known at C(T)); never a feature of "
                    "the environmental-input model",
    "forbidden_predictors": "offline_preparation.features.leakage.FORBIDDEN_PREDICTOR_PREFIXES (official_*, stage/"
                            "extraction/resource/recharge, category, label, future_*)",
    "unit_types": "one experiment per resolved unit type; URBAN_AREA_REVIEW and NOT_RECOVERED excluded; TN firka "
                  "(state reports, CGWB 2020/2022) and TN taluk (CGWB 2023-2025) are separate experiments",
    "label_eligibility": "PRIMARY record, four-class category, unit type resolved with evidence grade A/B/C, no open "
                         "label-review item (EVIDENCE_FAVOURS items stay excluded until the operator decides)",
    "join_tiers": "UNIT (unit identity IDENTITY_VERIFIED) and DISTRICT_ONLY (parent district verified) are separate",
    "temporal_holdout": "test = target year T*; train = earlier target years whose labels were posted <= C(T*)",
    "geographic_holdout": "grouped folds by LGD district; no district in both train and test",
    "spatio_temporal_holdout": "test = held-out districts in year T*; train = other districts, earlier years, posted <= C(T*)",
    "metrics": "macro-F1, balanced accuracy, per-class precision/recall with support, Critical and Over-Exploited "
               "recall, confusion matrix, persistence and majority baselines alongside; no R^2",
}


def reference_date(year: int) -> date:
    return date(year, 3, 31)


def shift_months(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    m += 1
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(d.day, last))


def cutoff(year: int, horizon_months: int = DEFAULT_HORIZON_MONTHS) -> date:
    return shift_months(reference_date(year), horizon_months)


def feature_window(year: int, horizon_months: int = DEFAULT_HORIZON_MONTHS,
                   lookback_months: int = DEFAULT_LOOKBACK_MONTHS) -> tuple[date, date]:
    c = cutoff(year, horizon_months)
    return shift_months(c, lookback_months) + timedelta(days=1), c


def unit_series_key(r: dict) -> tuple:
    """Identity used to follow one unit across years: certified admin link when valid, else typed name in district."""
    if r.get("admin_link_valid_for_type") == "YES":
        return (r["resolved_unit_type"], r["admin_link_type"], r["admin_link_id"])
    return (r["resolved_unit_type"], letters(r["state"]), letters(r["district_as_published"]),
            letters(r["unit_name_as_published"]))


def build_rows(identity_rows: list[dict], labels: dict[str, dict], published: dict[str, date | None],
               open_review_ids: set[str], horizon_months: int = DEFAULT_HORIZON_MONTHS,
               lookback_months: int = DEFAULT_LOOKBACK_MONTHS) -> list[dict]:
    """One planned row per label record with its eligibility; no features are joined here."""
    history: dict[tuple, list[tuple[int, date | None, str, str]]] = defaultdict(list)
    for r in identity_rows:
        lab = labels[r["record_id"]]
        history[unit_series_key(r)].append((int(r["assessment_year"]), published.get(lab["source_doc_id"]),
                                            lab["official_category"], r["record_id"]))
    rows = []
    for r in identity_rows:
        lab = labels[r["record_id"]]
        t = int(r["assessment_year"])
        c = cutoff(t, horizon_months)
        w0, w1 = feature_window(t, horizon_months, lookback_months)
        reasons = []
        if not lab.get("duplicate_status", "").startswith("PRIMARY"):
            reasons.append("NOT_PRIMARY_RECORD")
        if lab["official_category"] not in FOUR:
            reasons.append("NOT_FOUR_CLASS")
        if r["resolved_unit_type"] not in TRAINABLE_TYPES:
            reasons.append(f"UNIT_TYPE_{r['resolved_unit_type']}")
        if r["record_id"] in open_review_ids:
            reasons.append("OPEN_LABEL_REVIEW_ITEM")
        if w0 < ENV_DATA_START:
            reasons.append("ENV_WINDOW_BEFORE_DATA_START")
        if r["identity_status"] == "IDENTITY_VERIFIED":
            tier = "UNIT"
        elif r["district_lgd_code"]:
            tier = "DISTRICT_ONLY"
        else:
            tier = "NONE"
            reasons.append("NO_VERIFIED_GEOGRAPHY")
        prior = [h for h in history[unit_series_key(r)] if h[0] < t and h[1] is not None and h[1] <= c]
        prior.sort()
        rows.append({
            "record_id": r["record_id"], "state": r["state"], "unit_type": r["resolved_unit_type"],
            "target_year": t, "target_reference_date": reference_date(t).isoformat(), "cutoff": c.isoformat(),
            "feature_window_start": w0.isoformat(), "feature_window_end": w1.isoformat(),
            "label": lab["official_category"], "label_posted": (published.get(lab["source_doc_id"]) or "").__str__(),
            "district_group": r["district_lgd_code"] or f"{letters(r['state'])}|{letters(r['district_as_published'])}",
            "join_tier": tier, "series_key": "|".join(map(str, unit_series_key(r))),
            "persistence_prior_label": prior[-1][2] if prior else "",
            "persistence_prior_year": prior[-1][0] if prior else "",
            "eligible": "YES" if not reasons else "NO", "exclusion_reasons": ";".join(reasons)})
    return dedupe_targets(rows)


def dedupe_targets(rows: list[dict]) -> list[dict]:
    """One target per (unit series, target year). The same unit-year is often printed by both the national list and
    the state report. Equal categories: keep the earliest-posted record (the label was public from then) and mark the
    others DUPLICATE_TARGET. Different categories: exclude all of them (CONFLICTING_DUPLICATE_TARGET); never choose."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        if r["eligible"] == "YES":
            groups[(r["series_key"], r["target_year"])].append(r)
    for g in groups.values():
        if len(g) < 2:
            continue
        if len({r["label"] for r in g}) > 1:
            for r in g:
                r["eligible"], r["exclusion_reasons"] = "NO", "CONFLICTING_DUPLICATE_TARGET"
            continue
        keep = min(g, key=lambda r: (r["label_posted"] or "9999", r["record_id"]))
        for r in g:
            if r is not keep:
                r["eligible"], r["exclusion_reasons"] = "NO", f"DUPLICATE_TARGET(kept {keep['record_id']})"
    return rows


def check_rows(rows: list[dict], feature_columns: list[str] = (), obs_dates_by_row: dict | None = None) -> list[str]:
    """Leakage and mixing checks for one experiment's rows. Returns problems (empty list = pass)."""
    problems = []
    bad = forbidden_predictors(feature_columns)
    if bad:
        problems.append(f"forbidden predictors: {bad}")
    try:
        assert_same_unit_type([r["unit_type"] for r in rows])
    except ValueError as e:
        problems.append(str(e))
    for r in rows:
        if r["feature_window_end"] > r["cutoff"]:
            problems.append(f"{r['record_id']}: window ends after cutoff")
        if r["persistence_prior_year"] != "" and int(r["persistence_prior_year"]) >= r["target_year"]:
            problems.append(f"{r['record_id']}: prior label not earlier than target")
        for d in (obs_dates_by_row or {}).get(r["record_id"], []):
            if d.isoformat() > r["cutoff"]:
                problems.append(f"{r['record_id']}: observation {d} after cutoff {r['cutoff']}")
                break
    return problems


def temporal_split(rows: list[dict], test_year: int, horizon_months: int = DEFAULT_HORIZON_MONTHS):
    """Train only on earlier targets whose labels were posted by the test cutoff (known at forecast time)."""
    c = cutoff(test_year, horizon_months).isoformat()
    test = [i for i, r in enumerate(rows) if r["target_year"] == test_year]
    train = [i for i, r in enumerate(rows) if r["target_year"] < test_year and r["label_posted"]
             and r["label_posted"] <= c]
    late = [i for i, r in enumerate(rows) if r["target_year"] < test_year and i not in set(train)]
    return train, test, late


def spatio_temporal_split(rows: list[dict], test_year: int, k: int = 5, fold: int = 0,
                          horizon_months: int = DEFAULT_HORIZON_MONTHS):
    train, test, _ = temporal_split(rows, test_year, horizon_months)
    folds = grouped_folds(rows, "district_group", k=k)
    held = {rows[i]["district_group"] for i in folds[fold]}
    return ([i for i in train if rows[i]["district_group"] not in held],
            [i for i in test if rows[i]["district_group"] in held])


def plan_summary(rows: list[dict], test_years=(2024, 2025)) -> dict:
    eligible = [r for r in rows if r["eligible"] == "YES"]
    out = {"rows_planned": len(rows), "eligible": len(eligible),
           "exclusion_reasons": dict(Counter(x for r in rows for x in r["exclusion_reasons"].split(";") if x)),
           "eligible_by_type_tier_year": {}, "temporal_holdouts": {}}
    for r in eligible:
        k = f"{r['unit_type']}|{r['join_tier']}|{r['target_year']}"
        out["eligible_by_type_tier_year"].setdefault(k, Counter())[r["label"]] += 1
    out["eligible_by_type_tier_year"] = {k: dict(v) for k, v in sorted(out["eligible_by_type_tier_year"].items())}
    for ut in sorted({r["unit_type"] for r in eligible}):
        sub = [r for r in eligible if r["unit_type"] == ut]
        for ty in test_years:
            tr, te, late = temporal_split(sub, ty)
            out["temporal_holdouts"][f"{ut}|test={ty}"] = {
                "cutoff": cutoff(ty).isoformat(), "train": len(tr), "test": len(te),
                "excluded_not_yet_posted": len(late),
                "train_classes": dict(Counter(sub[i]["label"] for i in tr)),
                "test_classes": dict(Counter(sub[i]["label"] for i in te)),
                "train_years": sorted({sub[i]["target_year"] for i in tr}),
                "persistence_prior_available_in_test": sum(1 for i in te if sub[i]["persistence_prior_label"])}
    return out


ROW_FIELDS = ["record_id", "state", "unit_type", "target_year", "target_reference_date", "cutoff",
              "feature_window_start", "feature_window_end", "label", "label_posted", "district_group", "join_tier",
              "series_key", "persistence_prior_label", "persistence_prior_year", "eligible", "exclusion_reasons"]
