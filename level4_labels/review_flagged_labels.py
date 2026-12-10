"""Review of the M6 records flagged for review (RECORD_FLAGGED_FOR_REVIEW in data/audit/m6/unresolved_and_missing_labels.csv).

  .venv\\Scripts\\python.exe -B level4_labels\\review_flagged_labels.py

For every flagged record: is the row on the cited page and line, is the year and unit type that of its document, is
the printed stage of extraction the last numeric cell before the category (column check), does it agree with
extraction / extractable resource x 100 from the same row (identity check, to catch column shifts), which GEC-2015
band the printed and the computed value fall in, and what the CGWB national list of the same year prints for the
same unit. The official category is NEVER changed or recomputed; the computed value is used only to test the parse.
Output: data/audit/m6/label_review_results.csv.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from level4_labels.src.label_normalizer import normalize_name  # noqa: E402

COLS = ["review_id", "record_id", "source_doc_id", "page", "line_no", "state", "assessment_year", "district",
        "assessment_unit_name", "assessment_unit_type", "official_category", "category_original",
        "stage_of_extraction_pct", "flags_reviewed", "row_found_at_cited_line", "year_check", "unit_type_check",
        "soe_column_check", "soe_computed_from_row_pct", "soe_identity_check", "gec_band_of_printed_soe",
        "gec_band_of_computed_soe", "national_list_category_same_year", "name_corrected_in_this_task",
        "review_result", "category_kept", "reason", "training_use_note"]


def band(v):
    """GEC-2015 SOE bands (used only to describe, never to assign a category)."""
    if v is None:
        return ""
    return "Safe" if v <= 70 else "Semi-Critical" if v <= 90 else "Critical" if v <= 100 else "Over-Exploited"


def num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def main() -> int:
    cfg = json.loads((ROOT / "config/label_four_state_config.json").read_text(encoding="utf-8"))
    text_root = ROOT / cfg["storage"]["text_dir"]
    audit = ROOT / cfg["storage"]["audit_dir"]
    proc = ROOT / cfg["storage"]["processed_dir"]
    with (audit / "unresolved_and_missing_labels.csv").open(encoding="utf-8", newline="") as fh:
        ids = [r["original_text_or_record"] for r in csv.DictReader(fh) if r["kind"] == "RECORD_FLAGGED_FOR_REVIEW"]
    with (proc / "official_labels_corrected.csv").open(encoding="utf-8", newline="") as fh:
        labels = list(csv.DictReader(fh))
    by_id = {r["record_id"]: r for r in labels}
    national = {}
    for r in labels:
        if r["source_doc_id"].startswith("CGWB-BLOCK") and r["duplicate_status"] == "PRIMARY":
            national.setdefault((r["state"], r["assessment_year"], normalize_name(r["assessment_unit_name"])),
                                []).append(r["official_category"])
    doc_year = {d["doc_id"]: str(d.get("year") or d.get("assessment_year") or "") for d in cfg["documents"]}
    out = []
    for n, rid in enumerate(ids, 1):
        r = by_id[rid]
        doc, page, line = r["source_doc_id"], int(rid.split(":p")[1].split(":")[0]), int(rid.split(":l")[1])
        lines = (text_root / doc / f"page_{page:04d}.txt").read_text(encoding="utf-8").split("\n")
        main_line = lines[line - 1] if line <= len(lines) else ""
        found = "YES" if main_line.strip() and main_line.strip() in r["original_record"] else "NO"
        flags = [f for f in r["flags"].split(";") if any(k in f for k in (
            "NUMERIC_CELLS_IRREGULAR", "CATEGORY_DIFFERS", "DUPLICATE_WITH_CONFLICTING", "CATEGORY_NOT_RECOGNISED"))]
        y = doc_year.get(doc, "")
        year_check = "MATCHES_DOCUMENT" if not y or y == r["assessment_year"] else f"DIFFERS_FROM_DOCUMENT({y})"
        utype = r["assessment_unit_type"]
        expected_type = {"RJ-2025": "BLOCK", "TN-2024": "FIRKA", "TN-2025": "FIRKA"}.get(doc, "")
        type_check = "MATCHES_DOCUMENT_TYPING" if utype == expected_type else f"UNEXPECTED({utype})"
        soe, res, ext = num(r["stage_of_extraction_pct"]), num(r["annual_extractable_resource"]), num(
            r["annual_groundwater_extraction"])
        toks = re.findall(r"-?\d+(?:\.\d+)?", main_line)
        col = ""
        if soe is not None:
            col = "SOE_IS_LAST_NUMERIC_CELL_BEFORE_CATEGORY" if toks and num(toks[-1]) == soe else "SOE_NOT_LAST_NUMERIC_CELL"
        comp = round(ext / res * 100, 2) if (ext is not None and res) else None
        if soe is None or comp is None:
            ident = "NOT_COMPUTABLE"
        else:
            tol = 0.6 if "VALUES_PRINTED_AS_INTEGERS" in r["flags"] else 0.06
            # integer printing: resource and extraction are rounded too, so allow 1 % relative plus half a unit
            tol = max(tol, abs(comp) * 0.01) if "VALUES_PRINTED_AS_INTEGERS" in r["flags"] else tol
            ident = "CONSISTENT" if abs(comp - soe) <= tol else f"INCONSISTENT(diff {comp - soe:+.2f})"
        nat = national.get((r["state"], r["assessment_year"], normalize_name(r["assessment_unit_name"])), [])
        nat_s = " | ".join(nat) if nat else "NOT_IN_NATIONAL_LIST_OR_NAME_DIFFERS"
        cat = r["official_category"]
        nums_nonarea = [num(t) for t in toks[3:]] if toks else []
        if any("CATEGORY_DIFFERS" in f for f in flags):
            if comp is not None and band(comp) == cat and ident == "CONSISTENT":
                res_, why = ("CONFIRMED_PRINTED_SOE_ROUNDED", f"printed SOE {r['stage_of_extraction_pct']} is rounded "
                             f"(integers); extraction/resource from the same row = {comp} % which is in the "
                             f"{band(comp)} band, the printed category. Parse correct; category kept.")
            elif nat and all(c == cat for c in nat):
                res_, why = ("CONFIRMED_OFFICIAL_CATEGORY_DIFFERS_FROM_SOE_BAND", "the row is parsed correctly (SOE in "
                             "its column and consistent with the row's own values) and the national list prints the "
                             "same category; the official category is kept as published")
            elif nat and any(c != cat for c in nat):
                res_, why = ("OFFICIAL_SOURCES_DISAGREE", f"row parsed correctly (SOE column and identity checks "
                             f"{ident}); the state report prints {r['category_original']!r} ({cat}) while the CGWB "
                             f"national list of {r['assessment_year']} prints {nat_s} for this unit and the SOE is in "
                             f"the {band(soe)} band. Both are official; neither is changed or preferred here")
            else:
                res_, why = ("CATEGORY_AS_PRINTED_REVIEW_REQUIRED", "category differs from the SOE band and there is "
                             "no national-list value to compare; kept as printed")
        elif any("NUMERIC_CELLS_IRREGULAR" in f for f in flags):
            if cat == "Saline" and nums_nonarea and all(v == 0 for v in nums_nonarea[-12:] if v is not None):
                res_, why = ("CONFIRMED_SALINE_UNIT_RESOURCE_NOT_ASSESSED", "a saline unit: resource and extraction "
                             "cells are printed as 0 (fresh groundwater resource not assessed), so no numeric value "
                             "is assigned; category Saline kept as printed")
            else:
                res_, why = ("IRREGULAR_ROW_VALUES_LEFT_EMPTY_REVIEW_REQUIRED", "numeric cells irregular; category "
                             "kept, numeric fields left empty")
        elif any("DUPLICATE_WITH_CONFLICTING" in f for f in flags):
            res_, why = "DUPLICATE_CATEGORY_CONFLICT_REVIEW_REQUIRED", r["duplicate_status"]
        else:
            res_, why = "REVIEW_REQUIRED", "flag not covered by the review rules"
        if "DUPLICATE_WITH_CONFLICTING" in r["flags"]:
            why += f"; also a duplicate row in the same document with a different category ({r['duplicate_status']})"
        note = {"CONFIRMED_PRINTED_SOE_ROUNDED": "usable label",
                "CONFIRMED_OFFICIAL_CATEGORY_DIFFERS_FROM_SOE_BAND": "usable label (official category)",
                "CONFIRMED_SALINE_UNIT_RESOURCE_NOT_ASSESSED": "usable as Saline; no SOE value",
                "OFFICIAL_SOURCES_DISAGREE": "hold out of training until the user sets a source-precedence rule",
                }.get(res_, "hold out until reviewed")
        out.append(dict(zip(COLS, [f"R{n:03d}", rid, doc, page, line, r["state"], r["assessment_year"], r["district"],
                                   r["assessment_unit_name"], utype, cat, r["category_original"],
                                   r["stage_of_extraction_pct"], ";".join(flags), found, year_check, type_check, col,
                                   "" if comp is None else comp, ident, band(soe), band(comp), nat_s,
                                   "",  # filled below from the corrections log
                                   res_, "YES", why, note])))
    # 'name_corrected_in_this_task': recompute plainly from the corrections log
    with (audit / "label_corrections.csv").open(encoding="utf-8", newline="") as fh:
        named = {x["record_id"] for x in csv.DictReader(fh) if x["correction_type"] != "NORMALIZED_NAME_FILLED"
                 and x["applied"] == "YES"}
    for o in out:
        o["name_corrected_in_this_task"] = "YES" if o["record_id"] in named else "NO"
    with (audit / "label_review_results.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(out)
    from collections import Counter
    print(json.dumps({"reviewed": len(out), "results": Counter(o["review_result"] for o in out),
                      "row_found": Counter(o["row_found_at_cited_line"] for o in out),
                      "year_check": Counter(o["year_check"] for o in out),
                      "type_check": Counter(o["unit_type_check"] for o in out),
                      "soe_identity": Counter(o["soe_identity_check"].split("(")[0] for o in out)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
