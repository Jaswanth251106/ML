"""Prediction-readiness gates. Each gate is PASS, BLOCKED or UNKNOWN with its evidence; nothing is invented.
UNKNOWN means 'no evidence was supplied', which blocks training exactly as BLOCKED does."""
from __future__ import annotations

GATES = ("labels_validated", "unit_identity_established", "target_date_and_horizon_specified", "gwl_semantics_verified",
         "rf_missing_period_handling_verified", "et_units_and_meaning_verified_or_excluded", "geo_join_quality_documented",
         "sufficient_class_representation", "sufficient_train_and_holdout_units", "no_unresolved_leakage",
         "baseline_comparison_ready", "operator_training_approval")


def evaluate(evidence: dict) -> dict:
    """evidence: gate -> {"state": "PASS"|"BLOCKED", "why": str, "source": str}. Missing gates are UNKNOWN."""
    res = {}
    for g in GATES:
        e = evidence.get(g)
        if not e or e.get("state") not in ("PASS", "BLOCKED"):
            res[g] = {"state": "UNKNOWN", "why": "no evidence supplied", "source": ""}
        else:
            res[g] = {"state": e["state"], "why": e.get("why", ""), "source": e.get("source", "")}
    return {"gates": res, "training_may_start": all(v["state"] == "PASS" for v in res.values()),
            "blocking": [g for g, v in res.items() if v["state"] != "PASS"]}


def class_representation(counts: dict, classes, min_per_class: int = 30) -> dict:
    low = {c: counts.get(c, 0) for c in classes if counts.get(c, 0) < min_per_class}
    return {"state": "PASS" if not low else "BLOCKED", "why": f"classes below {min_per_class}: {low}" if low else "ok"}
