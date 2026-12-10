"""Step 2 offline builder for versioned M6/M7 label and geography candidate datasets.

Reads existing M6/M7 processed/audit files and cached CGWB-BLOCK-2023 page texts read-only,
applies the deterministic wrapped-name parser fix on CGWB-BLOCK-2023, enforces ADR-0017
pilot and temporal-eligibility rules, and writes versioned Step 2 outputs under:
  - data/processed/groundwater_labels/step2_v1_20261210/
  - data/audit/step2_m6_m7_20261210/

Does NOT modify any original M6/M7 files, raw PDFs, SQLite checkpoints, or MILESTONES.md.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from level4_labels.nationwide.list_parser import parse_list_page

PILOT_STATES = {"Madhya Pradesh", "Odisha", "Rajasthan"}
PILOT_YEARS = {"2022", "2023", "2024", "2025"}
LABEL_POSTED_BY_DOC = {
    "CGWB-BLOCK-2020": "2023-06-07",
    "CGWB-BLOCK-2022": "2023-06-07",
    "CGWB-BLOCK-2023": "2024-02-20",
    "CGWB-BLOCK-2024": "2025-01-10",
    "CGWB-BLOCK-2025": "2026-01-02",
    "MP-2023": "2024-02-20",
    "OD-2023": "2024-02-20",
    "RJ-2023": "2024-02-20",
    "MP-2024": "2025-01-10",
    "OD-2024": "2025-01-10",
    "TN-2024": "2025-01-10",
    "MP-2025": "2026-01-02",
    "RJ-2025": "2026-01-02",
    "TN-2025": "2026-01-02",
}


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def build_wrapped_name_before_after(root: Path) -> list[dict[str, str]]:
    """Re-parse CGWB-BLOCK-2023 cached pages and compare against wrapped_name_defects_2023.csv."""
    defects = _read_csv(root / "data/audit/final_review_20261204/wrapped_name_defects_2023.csv")
    raw_rows = {
        r["record_id"]: r
        for r in _read_csv(root / "data/processed/groundwater_labels/nationwide/raw_extracted_labels.csv")
        if r["record_id"].startswith("CGWB-BLOCK-2023:")
    }
    pdir = root / "data/interim/official_groundwater_assessments/text/CGWB-BLOCK-2023"
    parsed_by_rid: dict[str, dict] = {}
    for pno in sorted({int(r["record_id"].split(":p")[1].split(":")[0]) for r in defects} | {1, 8, 29, 38}):
        txt = (pdir / f"page_{pno:04d}.txt").read_text(encoding="utf-8")
        recs, _ = parse_list_page(txt, pno, {"doc_id": "CGWB-BLOCK-2023"})
        for rec in recs:
            rid = f"CGWB-BLOCK-2023:p{pno}:l{rec['line_no']}"
            parsed_by_rid[rid] = rec

    target_rids = sorted({r["record_id"] for r in defects} | {
        "CGWB-BLOCK-2023:p1:l81", "CGWB-BLOCK-2023:p1:l119", "CGWB-BLOCK-2023:p1:l123"
    })
    out = []
    for rid in target_rids:
        raw = raw_rows.get(rid, {})
        new = parsed_by_rid.get(rid, {})
        orig_unit = raw.get("assessment_unit_name_original", "")
        corr_unit = new.get("assessment_unit_name", orig_unit)
        out.append({
            "record_id": rid,
            "source_document": "CGWB-BLOCK-2023",
            "source_page": rid.split(":")[1],
            "state": new.get("state") or raw.get("state_name_original", ""),
            "district": new.get("district") or raw.get("district_name", ""),
            "original_source_text": new.get("original_record") or raw.get("original_record", ""),
            "original_extracted_value": orig_unit,
            "corrected_value": corr_unit,
            "correction_reason": "CGWB-BLOCK-2023 wraps multi-line cells ABOVE the numbered row; header lines guarded",
            "changed": "YES" if orig_unit != corr_unit else "NO",
        })
    return out


def boundary_status_for_row(row: dict[str, str]) -> tuple[str, str]:
    """Map M7 geometry_status and temporal risk to Step 2 boundary-validity status."""
    gst = row.get("geometry_status", "")
    idst = row.get("identity_status", "")
    if gst == "GEOMETRY_CERTIFIED" and row.get("geometry_temporal_risk") == "LOW":
        return "VINTAGE_VERIFIED", "YES"
    if gst == "GEOMETRY_REVIEW":
        return "IDENTITY_VERIFIED_BOUNDARY_UNCERTAIN", "NO"
    if idst in ("UNRESOLVED", "CONFLICT") or "CONFLICT" in row.get("review_reason", ""):
        return "UNIT_IDENTITY_CONFLICT", "NO"
    return "HISTORICAL_GEOMETRY_UNRESOLVED", "NO"


def build_step2(root: Path = Path(".")) -> dict:
    proc_dir = root / "data/processed/groundwater_labels/step2_v1_20261210"
    audit_dir = root / "data/audit/step2_m6_m7_20261210"

    wrapped_ba = build_wrapped_name_before_after(root)
    _write_csv(
        audit_dir / "wrapped_name_before_after_2023.csv",
        wrapped_ba,
        list(wrapped_ba[0].keys()),
    )

    conflicts = _read_csv(root / "data/audit/offline_followup/label_conflict_review.csv")
    conflict_rids = {
        r["record_id"]: r["verdict"]
        for r in conflicts
        if r.get("verdict", "").startswith(("EVIDENCE_FAVOURS", "PRINTED_STAGE_CONTRADICTS"))
    }
    blocked = {
        r["record_id"]: r["verdict"]
        for r in _read_csv(root / "data/audit/final_review_20261204/blocked_label_records.csv")
    }
    urban_rids = {
        r["record_id"]: r
        for r in _read_csv(root / "data/audit/offline_followup/urban_unit_correction_overlay.csv")
    }
    plan_rows = _read_csv(root / "data/audit/offline_followup/forecasting_row_plan.csv")
    plan_counts_by_st_yr = Counter(
        (r["state"], r["target_year"])
        for r in plan_rows
        if r.get("eligible") == "YES"
        and r.get("join_tier") == "UNIT"
        and r.get("unit_type") == "BLOCK"
        and r.get("state") in PILOT_STATES
    )
    crosswalk = _read_csv(root / "data/processed/geography/nationwide/label_geography_crosswalk.csv")

    label_rows, geo_rows, excl_rows = [], [], []
    pilot_reassess: dict[tuple[str, str], Counter] = {}

    for row in crosswalk:
        st = row["state"]
        yr = row["assessment_year"]
        if st not in (PILOT_STATES | {"Tamil Nadu", "Kerala"}) or yr not in PILOT_YEARS:
            continue
        rid = row["record_id"]
        doc_id = rid.split(":")[0]
        ut = row.get("official_unit_type", "")
        verif = row.get("verified_eligibility", "")
        bstatus, join_elig = boundary_status_for_row(row)

        conflict_st = conflict_rids.get(rid) or blocked.get(rid) or ""
        if rid in urban_rids:
            u_info = urban_rids[rid]
            conflict_st = f"URBAN_OVERLAY:{u_info['evidence_status']}"

        excl_reasons = []
        if st not in PILOT_STATES:
            excl_reasons.append(f"OUTSIDE_PILOT_SCOPE({st})")
        if ut != "BLOCK":
            excl_reasons.append(f"NON_BLOCK_UNIT_TYPE({ut})")
        if rid in urban_rids:
            excl_reasons.append("URBAN_UNIT_EXCLUDED_FROM_BLOCK_PILOT")
        if verif != "VERIFIED_FOUR_CLASS":
            excl_reasons.append(f"LABEL_NOT_VERIFIED_FOUR_CLASS({verif})")
        if conflict_st:
            excl_reasons.append(f"CONFLICT_OR_BLOCKED({conflict_st})")
        if bstatus != "VINTAGE_VERIFIED":
            excl_reasons.append(f"BOUNDARY_NOT_VINTAGE_VERIFIED({bstatus})")

        eligible = "YES" if not excl_reasons else "NO"
        label_rows.append({
            "source_record_id": rid,
            "official_report": doc_id,
            "assessment_year": yr,
            "state": st,
            "district": row.get("district_as_published", ""),
            "unit_name": row.get("unit_name_as_published", ""),
            "unit_type": ut,
            "official_category": row.get("category", ""),
            "label_publication_date": LABEL_POSTED_BY_DOC.get(doc_id, ""),
            "source_page": rid.split(":")[1] if ":" in rid else "",
            "correction_status": "UNCHANGED",
            "conflict_status": conflict_st or "NONE",
            "training_eligibility": eligible,
            "exclusion_reason": ";".join(excl_reasons),
        })
        geo_rows.append({
            "source_record_id": rid,
            "state": st,
            "district": row.get("district_as_published", ""),
            "assessment_unit": row.get("unit_name_as_published", ""),
            "unit_type": ut,
            "source_identifier_system": row.get("official_unit_id_type", ""),
            "unit_year_identity": row.get("official_unit_id", ""),
            "geographic_evidence": row.get("unit_match_evidence", ""),
            "polygon_source": row.get("geometry_source", ""),
            "polygon_vintage": row.get("geometry_source_vintage", ""),
            "boundary_validity_status": bstatus,
            "join_eligibility": "YES" if (eligible == "YES" and join_elig == "YES") else "NO",
            "unresolved_evidence": row.get("review_reason", ""),
        })
        if eligible == "NO":
            excl_rows.append({
                "source_record_id": rid,
                "state": st,
                "assessment_year": yr,
                "unit_name": row.get("unit_name_as_published", ""),
                "unit_type": ut,
                "boundary_validity_status": bstatus,
                "exclusion_reason": ";".join(excl_reasons),
            })

        if st in PILOT_STATES and ut == "BLOCK":
            c = pilot_reassess.setdefault((st, yr), Counter())
            if verif == "VERIFIED_FOUR_CLASS":
                c["verified_label_count"] += 1
            if row.get("identity_status") == "IDENTITY_VERIFIED":
                c["verified_unit_identity_count"] += 1
            if bstatus == "VINTAGE_VERIFIED":
                c["historically_valid_polygon_count"] += 1
            if conflict_st:
                c["conflicting_or_blocked_count"] += 1
            if eligible == "YES":
                c["eligible_final_candidate_count"] += 1

    _write_csv(proc_dir / "step2_label_candidates.csv", label_rows, list(label_rows[0].keys()))
    _write_csv(proc_dir / "step2_crosswalk_candidates.csv", geo_rows, list(geo_rows[0].keys()))
    _write_csv(audit_dir / "step2_exclusion_manifest.csv", excl_rows, list(excl_rows[0].keys()))

    reassess_rows = []
    for (st, yr), c in sorted(pilot_reassess.items()):
        s1 = plan_counts_by_st_yr[(st, yr)]
        s2 = c["eligible_final_candidate_count"]
        reassess_rows.append({
            "state": st,
            "target_year": yr,
            "initial_step1_candidate_count": s1,
            "verified_label_count": c["verified_label_count"],
            "verified_unit_identity_count": c["verified_unit_identity_count"],
            "historically_valid_polygon_count": c["historically_valid_polygon_count"],
            "conflicting_or_blocked_count": c["conflicting_or_blocked_count"],
            "excluded_from_step1_candidates": s1 - s2,
            "eligible_final_candidate_count": s2,
        })
    _write_csv(audit_dir / "step2_block_pilot_reassessment.csv", reassess_rows, list(reassess_rows[0].keys()))

    decisions = [
        {"decision_id": "D-RJ-2023", "scope": "Rajasthan 2023 (5 units, 11 EVIDENCE_FAVOURS rows)", "status": "QUARANTINED_AWAITING_OPERATOR", "impact": "Excluded from BLOCK pilot"},
        {"decision_id": "D-MP-2025", "scope": "MP 2025 Shahgarh (Sagar) & Chachoda/Chachaura (Guna)", "status": "EXCLUDED_UNRESOLVED", "impact": "Excluded from BLOCK pilot"},
        {"decision_id": "D-URBAN-80", "scope": "Urban overlay (80 rows: 45 supported URBAN_AREA, 21 review, 14 quarantined)", "status": "EXCLUDED_FROM_BLOCK_PILOT", "impact": "Zero urban rows in BLOCK Tier A"},
        {"decision_id": "D-POLY-REV", "scope": "414 BLOCK candidates in GEOMETRY_REVIEW (24 MP, 390 RJ)", "status": "DEFERRED_BOUNDARY_UNCERTAIN", "impact": "Reduces 2,614 Step 1 candidates to 2,183 VINTAGE_VERIFIED"},
        {"decision_id": "D-TN-DEFER", "scope": "Tamil Nadu FIRKA (2020/22) & TALUK (2023-25), 0 certified polygons", "status": "DEFERRED_OUTSIDE_PILOT", "impact": "Requires certified polygons & series rule"},
        {"decision_id": "D-KL-DEFER", "scope": "Kerala BLOCK (104/yr certified_four_class_with_geometry = 416 across 2022-25)", "status": "DEFERRED_OUTSIDE_PILOT", "impact": "Ready for candidate crosswalk; requires scope approval"},
    ]
    _write_csv(audit_dir / "step2_decision_register.csv", decisions, list(decisions[0].keys()))

    summary = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "wrapped_name_rows_checked": len(wrapped_ba),
        "wrapped_name_rows_changed": sum(1 for r in wrapped_ba if r["changed"] == "YES"),
        "five_state_2022_2025_rows": len(label_rows),
        "step1_block_candidates": sum(r["initial_step1_candidate_count"] for r in reassess_rows),
        "step2_strict_certified_block_candidates": sum(r["eligible_final_candidate_count"] for r in reassess_rows),
        "step2_pilot_by_state": {
            st: sum(r["eligible_final_candidate_count"] for r in reassess_rows if r["state"] == st)
            for st in sorted(PILOT_STATES)
        },
        "excluded_or_deferred_rows": len(excl_rows),
        "decision_register_items": len(decisions),
    }
    (audit_dir / "step2_before_after_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(build_step2(), indent=2))
