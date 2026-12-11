"""Level 8A: Kerala label review (Step 2 v2 rules + urban-unit rules + 1-to-1 2017 polygon verification).

Strictly offline and read-only on all M6/M7/Step 2/Level 7B inputs. Writes Kerala review addenda under:
  data/audit/level8a_kerala/
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from offline_followup.label_review import recompute
from offline_preparation.labels.evidence import FOUR_CLASSES, gec_class

ROOT = Path(__file__).resolve().parents[1]
AUDIT_DIR = "data/audit/level8a_kerala"
CORRECTED_LABELS = "data/processed/groundwater_labels/nationwide/corrected_labels.csv"
KL_CANDIDATES = "data/processed/groundwater_labels/level7b_kerala_scope_v1/step2_v2_plus_kerala_label_candidates.csv"
KL_CROSSWALK = "data/processed/geography/nationwide/label_geography_crosswalk.csv"
KL_GEOJSON = "data/processed/geography/nationwide/boundaries/BM_BLOCK_2017/Kerala.geojson"
TEXT_DIR = "data/interim/official_groundwater_assessments/nationwide_text"

TARGET_YEARS = ("2022", "2023", "2024", "2025")
STATE_REPORTS = {"2023": "PNM1288", "2024": "PNM1622", "2025": "PNM2110"}


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = fieldnames or (list(rows[0].keys()) if rows else [])
    tmp = path.with_name(path.name + ".part")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def _norm_unit(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _extract_pnm1288_table6(root: Path) -> list[dict[str, str]]:
    """Parse Table 6 (pp. 31-32) of PNM1288 listing all 94 Kerala urban habitations combined into blocks."""
    rows: list[dict[str, str]] = []
    cur_dist = ""
    pending_hab = ""
    pat = re.compile(
        r"^\s*(\d+)\s+(?:([A-Za-z]+)\s+)?(.+?)\s+(Municipal Corporation|Municipality|Township)\s+([A-Za-z]+)\s*$"
    )
    for pno in (31, 32):
        txt = (root / TEXT_DIR / "PNM1288" / f"page_{pno:04d}.txt").read_text(encoding="utf-8")
        for lno, raw_line in enumerate(txt.splitlines(), 1):
            ln = raw_line.strip()
            if not ln or ln in ("26", "27") or ln.startswith(("Dynamic Ground", "Table 6", "Blocks for", "Sl.No", "5.3")):
                continue
            if ln == "Chittur-":
                pending_hab = "Chittur-"
                continue
            m = pat.match(raw_line)
            if not m:
                continue
            slno, dist, hab, htype, blk = m.groups()
            if dist:
                cur_dist = dist
            if pending_hab:
                hab = pending_hab + hab.strip()
                pending_hab = ""
            rows.append({
                "sl_no": slno,
                "state": "Kerala",
                "district": cur_dist,
                "urban_habitation": re.sub(r"\s+", " ", hab).strip(),
                "habitation_type": htype,
                "combined_into_block": blk.strip(),
                "source_doc_id": "PNM1288",
                "source_page": f"p{pno}",
                "source_line": f"l{lno}",
                "evidence_quote": "not been assessed separately due to constraints of data availability; combined with adjoining blocks (p30 Table 6)",
                "urban_overlay_status": "NOT_SEPARATE_URBAN_UNIT_OFFICIALLY_COMBINED_INTO_BLOCK",
                "training_unit_type_ruling": "BLOCK",
            })
    return rows


def _pnm1622_has_semi_above(root: Path, record_id: str) -> bool:
    """Check whether PNM1622 cached text has a wrapped 'semi_' line immediately above the numbered row."""
    m = re.match(r"^PNM1622:p(\d+):l(\d+)$", record_id)
    if not m:
        return False
    pno, lno = int(m.group(1)), int(m.group(2))
    p = root / TEXT_DIR / "PNM1622" / f"page_{pno:04d}.txt"
    if not p.is_file():
        return False
    lines = p.read_text(encoding="utf-8").splitlines()
    window = "\n".join(lines[max(0, lno - 4): lno - 1]).lower()
    return "semi_" in window or "semi-" in window


def run_kerala_review(root: Path = ROOT) -> dict:
    out_dir = root / AUDIT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Inspect all Kerala rows (2022-2025) in nationwide/corrected_labels.csv
    all_kl = [
        r for r in _read_csv(root / CORRECTED_LABELS)
        if r["state_name"] == "Kerala" and r["assessment_year"] in TARGET_YEARS
    ]
    nat_by_yr_key: dict[tuple[str, str], dict] = {}
    for r in all_kl:
        if r["source_document_id"].startswith("CGWB-BLOCK-"):
            nat_by_yr_key[(r["assessment_year"], _norm_unit(r["assessment_unit_name_original"]))] = r

    conflict_rows = []
    for r in all_kl:
        yr = r["assessment_year"]
        doc = r["source_document_id"]
        cat = r["category_normalized"]
        stg = r["extraction_stage_percent"]
        non_four = cat not in FOUR_CLASSES
        nat_match = nat_by_yr_key.get((yr, _norm_unit(r["assessment_unit_name_original"].split()[-1]))) or \
                    nat_by_yr_key.get((yr, _norm_unit(r["assessment_unit_name_original"])))
        nat_cat = nat_match["category_normalized"] if nat_match else ""

        if doc.startswith("CGWB-BLOCK-"):
            verdict = "NON_FOUR_CLASS" if non_four else "VERIFIED_NATIONAL_BLOCK_LABEL"
            note = "Clean four-class national list row"
        else:
            # State report row (PNM1288, PNM1622, PNM2110)
            implied = gec_class(float(stg)) if stg else ""
            if stg and implied != cat:
                if doc == "PNM1622" and _pnm1622_has_semi_above(root, r["record_id"]):
                    verdict = "PARSER_WRAP_CONFIRMED_AGREEMENT"
                    note = (
                        f"Raw parser took 'critical' on numbered line; PDF p{r['source_page']} has 'semi_' "
                        f"above -> printed 'semi_critical' agrees with stage {stg}% and {nat_cat}"
                    )
                else:
                    verdict = "STAGE_CATEGORY_MISMATCH"
                    note = f"Stage {stg}% implies {implied}, extracted category={cat}, national={nat_cat}"
            elif nat_cat and nat_cat != cat:
                verdict = "CROSS_SOURCE_CATEGORY_CONFLICT"
                note = f"State report={cat} vs national={nat_cat}"
            else:
                verdict = "AGREES_WITH_NATIONAL_LIST"
                note = f"Agrees with CGWB-BLOCK-{yr} ({cat})"
        conflict_rows.append({
            "record_id": r["record_id"],
            "state": "Kerala",
            "assessment_year": yr,
            "source_doc_id": doc,
            "district_as_published": r["district_name"],
            "unit_name_as_published": r["assessment_unit_name_original"],
            "category_normalized": cat,
            "stage_of_extraction_pct": stg,
            "national_list_category": nat_cat,
            "duplicate_group_size": r.get("duplicate_group_size", ""),
            "review_verdict": verdict,
            "evidence_note": note,
        })

    _write_csv(out_dir / "kerala_label_conflict_review.csv", conflict_rows)

    # 2. Duplicate & rename audit across 2022-2025 CGWB-BLOCK lists
    rename_rows = []
    units_by_yr = defaultdict(dict)
    dup_within_doc = Counter()
    for r in all_kl:
        if r["source_document_id"].startswith("CGWB-BLOCK-"):
            k = (r["district_name"].upper(), _norm_unit(r["assessment_unit_name_original"]))
            dup_within_doc[(r["assessment_year"], k)] += 1
            units_by_yr[r["assessment_year"]][k] = r

    all_keys = sorted({k for d in units_by_yr.values() for k in d})
    for dist_u, uk in all_keys:
        yrs_present = [yr for yr in TARGET_YEARS if (dist_u, uk) in units_by_yr[yr]]
        cats_by_yr = {yr: units_by_yr[yr].get((dist_u, uk), {}).get("category_normalized", "") for yr in TARGET_YEARS}
        rename_rows.append({
            "district_upper": dist_u,
            "unit_key": uk,
            "unit_name_2022": units_by_yr["2022"].get((dist_u, uk), {}).get("assessment_unit_name_original", ""),
            "years_present": ",".join(yrs_present),
            "present_all_4_years": "YES" if len(yrs_present) == 4 else "NO",
            "max_per_year_count": max(dup_within_doc[(yr, (dist_u, uk))] for yr in yrs_present),
            "cat_2022": cats_by_yr["2022"],
            "cat_2023": cats_by_yr["2023"],
            "cat_2024": cats_by_yr["2024"],
            "cat_2025": cats_by_yr["2025"],
        })
    _write_csv(out_dir / "kerala_unit_rename_and_duplicate_audit.csv", rename_rows)

    # 3. Urban-unit review (PNM1288 Table 6 + rule check)
    urban_rows = _extract_pnm1288_table6(root)
    _write_csv(out_dir / "kerala_urban_unit_review.csv", urban_rows)

    # 4. Exclusions & 1-to-1 2017 polygon verification
    kl_cands = [r for r in _read_csv(root / KL_CANDIDATES) if r["state"] == "Kerala"]
    cw_by_rid = {
        r["record_id"]: r
        for r in _read_csv(root / KL_CROSSWALK)
        if r["state"] == "Kerala" and r["assessment_year"] in TARGET_YEARS
    }
    gj = json.loads((root / KL_GEOJSON).read_text(encoding="utf-8"))
    poly_counts = Counter(str(ft["properties"]["block_lgd"]) for ft in gj["features"])

    excl_rows = []
    poly_rows = []
    seen_poly_units = set()
    for r in kl_cands:
        rid = r["source_record_id"]
        cw = cw_by_rid.get(rid, {})
        if r["training_eligibility"] != "YES":
            excl_rows.append({
                "source_record_id": rid,
                "assessment_year": r["assessment_year"],
                "district": r["district"],
                "unit_name": r["unit_name"],
                "official_category": r["official_category"],
                "identity_status": cw.get("identity_status", ""),
                "geometry_status": cw.get("geometry_status", ""),
                "exclusion_reason": r["exclusion_reason"],
                "detail_reason": cw.get("review_reason", ""),
            })
        uid = r["unit_identity"]
        pkey = uid if uid else ("UNIDENTIFIED", r["district"].upper(), _norm_unit(r["unit_name"]))
        if pkey not in seen_poly_units:
            seen_poly_units.add(pkey)
            pcount = poly_counts[uid] if uid else 0
            poly_rows.append({
                "unit_name": r["unit_name"],
                "district": r["district"],
                "unit_identity_system": r["unit_identity_system"],
                "block_lgd": uid,
                "training_eligibility": r["training_eligibility"],
                "bm_block_2017_polygon_matches": pcount,
                "exact_1to1_match": "YES" if (r["training_eligibility"] == "YES" and pcount == 1) else "NO",
                "detail_reason": cw.get("review_reason", ""),
            })

    _write_csv(out_dir / "kerala_exclusion_manifest.csv", excl_rows)
    _write_csv(out_dir / "kerala_polygon_1to1_verification.csv", poly_rows)

    verdict_counts = Counter(r["review_verdict"] for r in conflict_rows)
    cert_units = [r for r in poly_rows if r["training_eligibility"] == "YES"]
    summary = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_rows_2022_2025": len(all_kl),
        "national_list_rows": sum(1 for r in all_kl if r["source_document_id"].startswith("CGWB-BLOCK-")),
        "state_report_rows": sum(1 for r in all_kl if not r["source_document_id"].startswith("CGWB-BLOCK-")),
        "conflict_review_verdicts": dict(sorted(verdict_counts.items())),
        "true_label_conflicts": verdict_counts.get("STAGE_CATEGORY_MISMATCH", 0) + verdict_counts.get("CROSS_SOURCE_CATEGORY_CONFLICT", 0),
        "non_four_class_labels": verdict_counts.get("NON_FOUR_CLASS", 0),
        "duplicate_units_within_year": sum(1 for r in rename_rows if int(r["max_per_year_count"]) > 1),
        "cross_year_renames_or_missing": sum(1 for r in rename_rows if r["present_all_4_years"] != "YES"),
        "urban_habitations_combined_in_pnm1288_table6": len(urban_rows),
        "separate_urban_assessment_units_in_kerala": 0,
        "candidate_rows_total": len(kl_cands),
        "candidate_rows_certified_eligible": sum(1 for r in kl_cands if r["training_eligibility"] == "YES"),
        "candidate_rows_excluded": len(excl_rows),
        "exclusion_reasons": dict(sorted(Counter(r["exclusion_reason"] for r in excl_rows).items())),
        "kerala_geojson_total_polygons": len(gj["features"]),
        "certified_blocks_count": len(cert_units),
        "certified_blocks_exact_1to1_polygon": sum(1 for r in cert_units if r["exact_1to1_match"] == "YES"),
    }
    (out_dir / "level8a_review_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(run_kerala_review(), indent=2))
