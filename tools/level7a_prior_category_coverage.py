"""Level 7A decision 3: 2017 and 2020 official block labels as PRIOR-ONLY rows, and prior coverage.

Brings the official 2017 and 2020 block labels for Madhya Pradesh, Odisha and Rajasthan from the nationwide
label collection into the pipeline as PRIOR-ONLY rows (never targets), mapped to the certified 2017 block
polygons with the existing exact rules, and reports how many 2022-2025 target rows get an ADR-0019
prior_published_category under the operator-approved availability dates (config/label_availability_approved.json).

Matching (existing rules only; anything not exact fails closed and gives no prior row):
  2020  the crosswalk row must pass Step 2's own eligibility test unchanged (offline_followup.step2_build):
        BLOCK, VERIFIED_FOUR_CLASS, not conflict / blocked / urban-overlay, boundary VINTAGE_VERIFIED
        (GEOMETRY_CERTIFIED with temporal risk LOW), IDENTITY_VERIFIED LGD_BLOCK id.
  2017  the 2017 table states no unit type and M7 never mapped it, so no 2017 row has its own LGD id.
        A 2017 row takes an LGD block id only when its verified LGD district and its normalized published
        name (level4_labels normalize_name) equal those of exactly one certified 2020-2025 unit of the same
        state (the crosswalk's "same district and unit name" rule). It must also be VERIFIED_PRIMARY_HISTORICAL,
        four-class, and not in the conflict / blocked lists. Two rows on one id in one year: both dropped.

Scenarios:
  S0_AS_BUILT                   Step 2 v2 dates, no prior-only rows. Must reproduce the existing
                                baseline_persistence_prior_category of every H12 dataset row (asserted).
  S1_APPROVED                   2022 -> 2022-11-09, 2020 prior-only rows at 2022-01-31, 2017 UNKNOWN.
  S2_APPROVED_PLUS_2017_CAND    S1 plus 2017 at its candidate date (2021-03-18, NOT confirmed).

Read-only on every input; no network. Outputs:
  data/processed/groundwater_labels/level7a_prior_only_20261211/prior_only_labels.csv
  data/audit/level7/prior_only_matching.csv, prior_category_coverage.csv, prior_category_coverage.json
Run: .venv\\Scripts\\python.exe tools\\level7a_prior_category_coverage.py
"""
from __future__ import annotations

import csv
import datetime as dt
import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from level4_labels.src.label_normalizer import normalize_name  # noqa: E402
from offline_followup.step2_build import boundary_status_for_row  # noqa: E402

STATES = ("Madhya Pradesh", "Odisha", "Rajasthan")
FOUR = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
TARGET_YEARS = (2022, 2023, 2024, 2025)
STEP2 = ROOT / "data/processed/groundwater_labels/step2_v2_20261210/step2_v2_label_candidates.csv"
CROSSWALK = ROOT / "data/processed/geography/nationwide/label_geography_crosswalk.csv"
HISTORICAL = ROOT / "data/processed/groundwater_labels/nationwide/historical_labels.csv"
CONFLICTS = ROOT / "data/audit/offline_followup/label_conflict_review.csv"
BLOCKED = ROOT / "data/audit/final_review_20261204/blocked_label_records.csv"
URBAN = ROOT / "data/audit/offline_followup/urban_unit_correction_overlay.csv"
APPROVED = ROOT / "config/label_availability_approved.json"
H12 = ROOT / "data/processed/h12/step4_h12_20261210"
DATASETS = {"GWL_ONLY": "GWL_ONLY/h12_feature_table_gwl_only_sensitivity.csv.gz",
            "PRIMARY": "PRIMARY/h12_feature_table_gwl_rf_primary.csv.gz",
            "MANUAL_GE2": "MANUAL_GE2/h12_feature_table_manual_ge2_variant.csv.gz"}
OUT_PRIOR = ROOT / "data/processed/groundwater_labels/level7a_prior_only_20261211/prior_only_labels.csv"
AUDIT = ROOT / "data/audit/level7"


def read(path: Path) -> list[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write(path: Path, rows: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cutoff(t: int) -> str:
    return f"{t - 1}-03-31"


def excluded_ids() -> dict[str, str]:
    out = {}
    for r in read(CONFLICTS):
        if r.get("verdict", "").startswith(("EVIDENCE_FAVOURS", "PRINTED_STAGE_CONTRADICTS")):
            out[r["record_id"]] = f"CONFLICT({r['verdict']})"
    for r in read(BLOCKED):
        out.setdefault(r["record_id"], f"BLOCKED({r.get('verdict', '')})")
    for r in read(URBAN):
        out.setdefault(r["record_id"], "URBAN_OVERLAY")
    return out


def step2_certified(r: dict, excl: dict[str, str]) -> list[str]:
    """Step 2's exclusion reasons for a crosswalk row (empty list = certified)."""
    reasons = []
    if r["official_unit_type"] != "BLOCK":
        reasons.append(f"NON_BLOCK_UNIT_TYPE({r['official_unit_type']})")
    if r["verified_eligibility"] != "VERIFIED_FOUR_CLASS":
        reasons.append(f"LABEL_NOT_VERIFIED_FOUR_CLASS({r['verified_eligibility']})")
    if r["record_id"] in excl:
        reasons.append(excl[r["record_id"]])
    bstatus, _ = boundary_status_for_row(r)
    if bstatus != "VINTAGE_VERIFIED":
        reasons.append(f"BOUNDARY_NOT_VINTAGE_VERIFIED({bstatus})")
    if not (r["identity_status"] == "IDENTITY_VERIFIED" and r["official_unit_id_type"] == "LGD_BLOCK"
            and r["official_unit_id"]):
        reasons.append("NO_CERTIFIED_LGD_BLOCK_ID")
    return reasons


def build_prior_only(cw: list[dict], excl: dict[str, str]) -> tuple[list[dict], list[dict]]:
    hist = {r["record_id"]: r for r in read(HISTORICAL)}
    # reference: certified 2020-2025 units, keyed by (state, LGD district, normalized published name)
    ref = defaultdict(set)
    for r in cw:
        if r["assessment_year"] in ("2020", "2022", "2023", "2024", "2025") and not step2_certified(r, excl):
            ref[(r["state"], r["district_lgd_code"], normalize_name(r["unit_name_as_published"]))].add(
                r["official_unit_id"])
    audit, rows = [], []
    for r in cw:
        if r["assessment_year"] not in ("2017", "2020"):
            continue
        yr = r["assessment_year"]
        base = {"source_record_id": r["record_id"], "assessment_year": yr, "state": r["state"],
                "district": r["district_as_published"], "district_lgd_code": r["district_lgd_code"],
                "unit_name": r["unit_name_as_published"], "official_category": r["category"],
                "official_report": r["record_id"].split(":")[0], "source_reference": r["source_reference"]}
        reasons, uid, method = [], "", ""
        if r["category"] not in FOUR:
            reasons.append(f"NOT_FOUR_CLASS({r['category']})")
        if yr == "2020":
            reasons += step2_certified(r, excl)
            uid, method = r["official_unit_id"], "STEP2_RULE_ON_OWN_CERTIFIED_ID"
        else:
            level = hist.get(r["record_id"], {}).get("training_level", "")
            if level != "VERIFIED_PRIMARY_HISTORICAL":
                reasons.append(f"HISTORICAL_LEVEL({level or 'MISSING'})")
            if r["record_id"] in excl:
                reasons.append(excl[r["record_id"]])
            if r["district_identity_status"] != "IDENTITY_VERIFIED":
                reasons.append(f"DISTRICT_NOT_VERIFIED({r['district_identity_status']})")
            else:
                ids = ref.get((r["state"], r["district_lgd_code"], normalize_name(r["unit_name_as_published"])), set())
                if len(ids) == 1:
                    uid, method = next(iter(ids)), "SAME_VERIFIED_DISTRICT_AND_EXACT_NORMALIZED_NAME"
                else:
                    reasons.append("NO_CERTIFIED_UNIT_OF_SAME_DISTRICT_AND_NAME" if not ids
                                   else f"AMBIGUOUS({len(ids)} certified ids)")
        audit.append({**base, "unit_identity": uid, "match_method": method,
                      "status": "PRIOR_ONLY_ELIGIBLE" if not reasons else "EXCLUDED",
                      "exclusion_reason": ";".join(reasons)})
    # one official id per state-year: collisions drop every row involved
    seen = Counter((a["state"], a["assessment_year"], a["unit_identity"]) for a in audit
                   if a["status"] == "PRIOR_ONLY_ELIGIBLE")
    for a in audit:
        if a["status"] == "PRIOR_ONLY_ELIGIBLE" and seen[(a["state"], a["assessment_year"], a["unit_identity"])] > 1:
            a["status"], a["exclusion_reason"] = "EXCLUDED", "COLLISION(two published units on one LGD block id)"
    for a in audit:
        if a["status"] == "PRIOR_ONLY_ELIGIBLE":
            rows.append({k: a[k] for k in ("source_record_id", "assessment_year", "state", "district",
                                           "district_lgd_code", "unit_name", "unit_identity", "official_category",
                                           "official_report", "source_reference", "match_method")}
                        | {"unit_identity_system": "LGD_BLOCK", "polygon_vintage": "2017", "role": "PRIOR_ONLY",
                           "target_eligible": "NO"})
    return rows, audit


def pool_for(scenario: str, step2_elig: list[dict], prior_only: list[dict], cfg: dict) -> list[tuple]:
    """(unit, assessment_year, category, availability) of every label a prior may come from."""
    y = cfg["assessment_years"]
    pool = []
    for r in step2_elig:
        avail = r["earliest_verified_availability"]
        if scenario != "S0_AS_BUILT" and r["assessment_year"] == "2022":
            avail = y["2022"]["availability_date"]
        pool.append((r["unit_identity"], int(r["assessment_year"]), r["official_category"], avail))
    if scenario != "S0_AS_BUILT":
        for r in prior_only:
            if r["assessment_year"] == "2020":
                avail = y["2020"]["availability_date"]
            elif scenario == "S2_APPROVED_PLUS_2017_CAND":
                avail = y["2017"]["candidate"]["date"]
            else:
                avail = y["2017"]["availability_date"]          # None: UNKNOWN never counts as available
            pool.append((r["unit_identity"], int(r["assessment_year"]), r["official_category"], avail))
    return pool


def prior(index: dict, unit: str, t: int) -> tuple[str, str, str]:
    """ADR-0019 D1: latest earlier label of the same unit with availability <= C(T); else MISSING."""
    best_year, cats = None, set()
    for year, cat, avail in index.get(unit, ()):
        if year >= t or not avail or avail > cutoff(t):
            continue
        if best_year is None or year > best_year:
            best_year, cats = year, {cat}
        elif year == best_year:
            cats.add(cat)
    if best_year is None:
        return "MISSING", "", ""
    if len(cats) > 1:
        return "MISSING", str(best_year), "CONFLICTING_SAME_YEAR_LABELS"
    return next(iter(cats)), str(best_year), ""


def main() -> int:
    cfg = json.loads(APPROVED.read_text(encoding="utf-8"))
    excl = excluded_ids()
    cw = [r for r in read(CROSSWALK) if r["state"] in STATES]
    prior_only, audit = build_prior_only(cw, excl)
    step2 = [r for r in read(STEP2) if r["state"] in STATES]
    step2_elig = [r for r in step2 if r["training_eligibility"] == "YES"]
    universes = {"STEP2_V2_ELIGIBLE": [(r["state"], int(r["assessment_year"]), r["unit_identity"], None)
                                       for r in step2_elig]}
    for name, rel in DATASETS.items():
        universes[name] = [(r["state"], int(r["target_year"]), r["block_lgd"], r["baseline_persistence_prior_category"])
                           for r in read(H12 / rel)]

    coverage, summary = [], {}
    for scenario in ("S0_AS_BUILT", "S1_APPROVED", "S2_APPROVED_PLUS_2017_CAND"):
        index = defaultdict(list)
        for unit, year, cat, avail in pool_for(scenario, step2_elig, prior_only, cfg):
            index[unit].append((year, cat, avail))
        summary[scenario] = {}
        for uname, rows in universes.items():
            cells = defaultdict(Counter)
            mismatches = 0
            for state, t, unit, built in rows:
                cat, year, note = prior(index, unit, t)
                c = cells[(state, t)]
                c["rows"] += 1
                if cat != "MISSING":
                    c["with_prior"] += 1
                    c[f"from_{year}"] += 1
                if note:
                    c["conflicting_same_year"] += 1
                if scenario == "S0_AS_BUILT" and built is not None and (built or "MISSING") != cat:
                    mismatches += 1
            if scenario == "S0_AS_BUILT" and uname != "STEP2_V2_ELIGIBLE" and mismatches:
                sys.exit(f"S0 does not reproduce baseline_persistence_prior_category in {uname}: {mismatches} rows")
            tot = Counter()
            for (state, t), c in sorted(cells.items()):
                tot.update(c)
                coverage.append({"scenario": scenario, "universe": uname, "state": state, "target_year": t,
                                 "rows": c["rows"], "with_prior": c["with_prior"],
                                 "pct_with_prior": round(100 * c["with_prior"] / c["rows"], 1),
                                 "prior_from_2017": c["from_2017"], "prior_from_2020": c["from_2020"],
                                 "prior_from_2022": c["from_2022"], "prior_from_2023": c["from_2023"],
                                 "prior_from_2024": c["from_2024"],
                                 "conflicting_same_year_missing": c["conflicting_same_year"]})
            summary[scenario][uname] = {"rows": tot["rows"], "with_prior": tot["with_prior"]}

    AUDIT.mkdir(parents=True, exist_ok=True)
    out = {"generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "prior_only_rows": dict(Counter(f"{r['state']} {r['assessment_year']}" for r in prior_only)),
           "matching_status": dict(Counter(f"{a['assessment_year']} {a['status']}" for a in audit)),
           "s0_reproduces_built_persistence_prior": True,
           "coverage_totals": summary,
           "sha256": {"prior_only_labels.csv": write(OUT_PRIOR, prior_only),
                      "prior_only_matching.csv": write(AUDIT / "prior_only_matching.csv", audit),
                      "prior_category_coverage.csv": write(AUDIT / "prior_category_coverage.csv", coverage)},
           "inputs_sha256": {str(p.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
                             for p in (STEP2, CROSSWALK, HISTORICAL, CONFLICTS, BLOCKED, URBAN, APPROVED)}}
    (AUDIT / "prior_category_coverage.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("prior_only_rows", "matching_status", "coverage_totals")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
