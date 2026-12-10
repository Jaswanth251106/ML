"""Run the offline follow-up (read-only inputs; outputs only in data/audit/offline_followup/).

    .venv\\Scripts\\python.exe -B -m offline_followup.run_followup [--steps ocr identity review forecast]

Refuses to start below MIN_FREE_RAM_MIB free RAM so that it can never push the live collectors toward their RAM guards.
"""
from __future__ import annotations

import argparse
import ctypes
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import feature_eligibility, forecasting, label_review, ocr_plan, ocr_workflow, unit_identity, urban_units
from .common import INPUTS, OUT_REL, ROOT, load_four_state_labels, parse_publication_date, read_csv, write_csv, \
    write_json

STEPS = ["ocr", "identity", "review", "forecast", "urban", "ocrmanifest"]

MIN_FREE_RAM_MIB = 2048          # operator rule: below 2 GiB only fixtures, inspection and documentation

OCR_SEARCH = {
    "method": "targeted name/content search, no whole-drive scan",
    "locations": [
        "E:/classification (code, config, docs, data/interim text caches): no OCR output, no OCR tool; label "
        "extraction is pdftotext text-layer only (level4_labels/src/pdf_text.py, nationwide/extract.py)",
        "config/m1_legacy_sources.json legacy roots: E:/Aqua, E:/MODEL, D:/ML_data (depth 5, names *ocr*, *.hocr, "
        "*tesseract*): none found",
        "D:/ML_data/AquaViz_ML GEC work (*.py, data/analysis/*.csv, data/processed/*.csv content grep 'ocr|tesseract'): "
        "none; its Tamil Nadu tables are manual transcriptions, not OCR",
        "handoffs M6, NATIONWIDE_LABEL_COLLECTION, NATIONWIDE_LABEL_INDEPENDENT_VERIFICATION, OFFLINE_PREPARATION: all "
        "state no OCR was performed",
        "tools on this machine: tesseract, ocrmypdf, pdftoppm, ImageMagick, Ghostscript absent; only xpdf pdftotext "
        "4.00 (Git mingw64)",
    ],
    "result": "NO EXISTING OCR OUTPUTS LOCATED",
}


def free_ram_mib() -> int:
    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS()
    m.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return int(m.ullAvailPhys // 2 ** 20)


def run(steps: list[str], root: Path = ROOT, out: Path | None = None) -> dict:
    out = out or root / OUT_REL
    result: dict = {"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "inputs": INPUTS, "steps": steps}
    labels_list = load_four_state_labels(root)
    labels = {r["record_id"]: r for r in labels_list}
    result["four_state_records"] = len(labels_list)

    if "ocr" in steps:
        rows, summ = ocr_plan.build(root)
        write_csv(out / "ocr_execution_plan.csv", rows, ocr_plan.FIELDS)
        result["ocr"] = summ | {"search": OCR_SEARCH}

    if "ocrmanifest" in steps:
        plan_rows, _ = ocr_plan.build(root)
        docs = {r["doc_id"] for r in plan_rows}
        pages, extracted = {}, Counter()
        for r in read_csv(root / INPUTS["raw_extracted_labels"], ("source_document_id", "source_page"),
                          lambda r: r["source_document_id"] in docs):
            extracted[r["source_document_id"]] += 1
            if r["source_page"].isdigit():
                pages.setdefault(r["source_document_id"], set()).add(int(r["source_page"]))
        sy = {(r["state"], r["assessment_year"]): r for r in
              read_csv(root / "data/processed/groundwater_labels/nationwide/state_year_coverage.csv")}
        man = ocr_workflow.enrich_manifest(plan_rows, {k: sorted(v) for k, v in pages.items()}, sy, extracted)
        for r in man:
            gap = r["potentially_missing_records"] not in ("", 0) or r["scanned_pages_adjacent_to_table_pages"] > 0
            r["plan_priority"] = r.pop("priority")
            r["ocr_priority_class"] = ("P4" if r["kind"] == "methodology" else "P1" if gap else
                                       "P2" if r["extraction_status"] in ocr_plan.LABEL_GAP else "P3")
        man.sort(key=lambda r: (r["ocr_priority_class"],) + ocr_workflow.ocr_priority(r))
        for i, r in enumerate(man, 1):
            r["rank"] = i
        fields = ["rank", "ocr_priority_class", "plan_priority"] + [k for k in man[0] if k not in
                                                                   ("rank", "ocr_priority_class", "plan_priority")]
        write_csv(out / "ocr_priority_manifest.csv", man, fields)
        cls = Counter(r["ocr_priority_class"] for r in man)
        result["ocr_manifest"] = {
            "documents": len(man), "by_class": dict(cls),
            "pages_by_class": {c: sum(int(r["pages_needing_ocr"]) for r in man if r["ocr_priority_class"] == c) for c in cls},
            "scanned_pages_adjacent_to_table_pages": sum(r["scanned_pages_adjacent_to_table_pages"] for r in man),
            "potentially_missing_records_total": sum(int(r["potentially_missing_records"] or 0) for r in man),
            "tools_assessment": ocr_workflow.TOOLS_ASSESSMENT}

    ident = None
    overlay: list[dict] = []
    if "identity" in steps or "forecast" in steps or "urban" in steps:
        ident, cov, summ = unit_identity.build(root, labels_list)
        for r in ident:                                   # context needed by the overlay (read from M6, unchanged)
            r["source_page_or_table"] = labels[r["record_id"]]["source_page_or_table"]
            r["duplicate_status"] = labels[r["record_id"]]["duplicate_status"]
        verified = urban_units.verify_evidence(root)
        overlay = urban_units.build_overlay(ident, verified)
        if "identity" in steps:
            write_csv(out / "unit_identity_resolution.csv", ident, unit_identity.FIELDS)
            write_csv(out / "unit_type_identity_coverage.csv", cov, unit_identity.COVERAGE_FIELDS)
            result["identity"] = summ
        if "urban" in steps:
            write_csv(out / "urban_unit_evidence.csv", verified, urban_units.EVIDENCE_FIELDS)
            write_csv(out / "urban_unit_correction_overlay.csv", overlay, urban_units.OVERLAY_FIELDS)
            eff = urban_units.apply_overlay([dict(r, official_unit_type=r["resolved_unit_type"]) for r in ident], overlay)
            ov_cov = unit_identity.coverage([dict(r, resolved_unit_type=r["effective_unit_type"]) for r in eff])
            write_csv(out / "unit_type_identity_coverage_with_urban_overlay.csv", ov_cov, unit_identity.COVERAGE_FIELDS)
            result["urban"] = {"evidence_quotes_verified": sum(1 for v in verified if v["quote_found_in_text"]),
                               "evidence_items": len(verified),
                               "collisions_before_overlay": [list(map(str, c)) for c in urban_units.collisions(
                                   [dict(r, effective_unit_type=r["resolved_unit_type"]) for r in ident])],
                               "collisions_after_overlay": [list(map(str, c)) for c in urban_units.collisions(eff)],
                               "impact": urban_units.impact(root, ident, overlay)}

    review_rows: list[dict] = []
    if "review" in steps or "forecast" in steps:
        sc = label_review.stage_category_items(labels_list)
        ar = label_review.arithmetic_items(labels_list)
        cg = label_review.conflict_groups(labels_list)
        th = label_review.threshold_items(labels_list)
        review_rows = sc + ar + cg
        if "review" in steps:
            lgd = {r["record_id"]: r["district_lgd_code"] for r in (ident or unit_identity.build(root, labels_list)[0])}
            dv = label_review.district_variants(labels_list, lgd)
            types = {r["record_id"]: r["resolved_unit_type"] for r in (ident or unit_identity.build(root, labels_list)[0])}
            in_cg = {x["record_id"] for x in cg}
            wide_all = label_review.conflict_groups(labels_list, key=label_review.typed_letters_key(types))
            wide_groups = {r["group_id"] for r in wide_all if r["record_id"] not in in_cg}
            wide = [dict(r, item="CONFLICTING_CATEGORIES_WIDER_KEY") for r in wide_all if r["group_id"] in wide_groups]
            cross = [label_review.cross_source_comparison(labels_list, "Rajasthan", "2023", "RJ-2023", "CGWB-BLOCK-2023")]
            for st, yr, a, b in (("Rajasthan", "2025", "RJ-2025", "CGWB-BLOCK-2025"),
                                 ("Madhya Pradesh", "2023", "MP-2023", "CGWB-BLOCK-2023"),
                                 ("Madhya Pradesh", "2024", "MP-2024", "CGWB-BLOCK-2024"),
                                 ("Madhya Pradesh", "2025", "MP-2025", "CGWB-BLOCK-2025"),
                                 ("Odisha", "2023", "OD-2023", "CGWB-BLOCK-2023"),
                                 ("Odisha", "2024", "OD-2024", "CGWB-BLOCK-2024"),
                                 ("Tamil Nadu", "2024", "TN-2024", "CGWB-BLOCK-2024"),
                                 ("Tamil Nadu", "2025", "TN-2025", "CGWB-BLOCK-2025")):
                cross.append(label_review.cross_source_comparison(labels_list, st, yr, a, b))
            write_csv(out / "label_conflict_review.csv", review_rows + wide, label_review.REVIEW_FIELDS)
            write_csv(out / "threshold_proximity_review.csv", th, label_review.REVIEW_FIELDS)
            write_csv(out / "district_spelling_variant_review.csv", dv, label_review.VARIANT_FIELDS)
            write_csv(out / "cross_source_category_agreement.csv", cross, list(cross[0].keys()))
            result["review"] = {
                "stage_category_mismatch": dict(Counter(r["verdict"] for r in sc)), "stage_category_records": len(sc),
                "arithmetic_mismatch": dict(Counter(r["verdict"] for r in ar)), "arithmetic_records": len(ar),
                "conflict_groups_identity_key": len({r["group_id"] for r in cg}), "conflict_records_identity_key": len(cg),
                "conflict_verdicts": dict(Counter(r["verdict"] for r in cg)),
                "additional_conflict_groups_letters_key": len({r["group_id"] for r in wide}),
                "additional_conflict_records_letters_key": len(wide),
                "additional_conflict_verdicts": dict(Counter(r["verdict"] for r in wide)),
                "near_threshold_records": len(th), "near_threshold_verdicts": dict(Counter(r["verdict"] for r in th)),
                "district_variant_groups": len(dv), "district_variant_verdicts": dict(Counter(r["verdict"] for r in dv)),
                "cross_source_agreement": cross,
            }

    if "forecast" in steps:
        published = {}
        for r in labels_list:
            published.setdefault(r["source_doc_id"], parse_publication_date(r.get("source_publication_date")))
        open_ids = {r["record_id"] for r in review_rows if not r["verdict"].startswith(("CONSISTENT", "CATEGORY_UNAFFECTED"))}
        by_ov = {o["record_id"]: o["proposed_unit_type"] for o in overlay}       # urban overlay (proposed) applied
        ident_eff = [dict(r, resolved_unit_type=by_ov.get(r["record_id"], r["resolved_unit_type"])) for r in ident]
        rows = forecasting.build_rows(ident_eff, labels, published, open_ids)
        write_csv(out / "forecasting_row_plan.csv", rows, forecasting.ROW_FIELDS)
        checks = {}
        elig = [r for r in rows if r["eligible"] == "YES"]
        for ut in sorted({r["unit_type"] for r in elig}):
            for tier in ("UNIT", "DISTRICT_ONLY"):
                sub = [r for r in elig if r["unit_type"] == ut and r["join_tier"] == tier]
                if sub:
                    checks[f"{ut}|{tier}"] = {
                        "rows": len(sub), "leakage_and_mixing": forecasting.check_rows(sub)[:10],
                        "duplicate_targets": len(feature_eligibility.duplicate_targets(sub)),
                        "geographic_identity": feature_eligibility.geographic_identity_problems(sub)[:5]}
        summ = forecasting.plan_summary(rows)
        support = {k: feature_eligibility.class_support_assessment(v["test_classes"])
                   for k, v in summ["temporal_holdouts"].items()}
        years = sorted({int(r["assessment_year"]) for r in labels_list})
        result["forecast"] = summ | {
            "document_posting_dates": {k: (v.isoformat() if v else None) for k, v in sorted(published.items())},
            "checks_by_experiment": checks,
            "assessment_timeline": feature_eligibility.assessment_timeline(labels_list, published),
            "horizon_alternatives": feature_eligibility.horizon_alternatives(years),
            "holdout_class_support": support}
        write_json(out / "forecasting_specification.json", forecasting.SPEC)

    write_json(out / "followup_summary.json", result)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--steps", nargs="+", default=STEPS, choices=STEPS)
    a = ap.parse_args(argv)
    free = free_ram_mib()
    if free < MIN_FREE_RAM_MIB:
        print(f"refusing to start: free RAM {free} MiB < {MIN_FREE_RAM_MIB} MiB (protects live collectors)")
        return 2
    res = run(a.steps)
    print(f"done; outputs in {OUT_REL}; four-state records {res['four_state_records']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
