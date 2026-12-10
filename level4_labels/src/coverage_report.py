"""M6 outputs: standardized label table, partitions, stage-of-extraction table, assessment-unit reference,
source inventory, coverage, category breakdown, cross-source reconciliation, unresolved report and a summary.

Nothing here changes a published value. Duplicate source records are flagged, not removed. Records from
different publications of the same state and year are kept side by side (different unit sets may be published,
e.g. Tamil Nadu firkas in the state report and a coarser unit list in the national block-wise list).
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from .label_normalizer import normalize_name
from .label_registry import Registry, utcnow

LABEL_COLS = [
    "record_id", "state", "district", "assessment_unit_name", "assessment_unit_type", "assessment_unit_id",
    "assessment_year", "official_category", "category_original", "stage_of_extraction_pct",
    "annual_extractable_resource", "annual_groundwater_extraction", "annual_groundwater_recharge",
    "values_unit", "record_level", "source_document", "source_doc_id", "source_url", "source_page_or_table",
    "source_publication_date", "source_sha256", "extraction_status", "extraction_method", "flags",
    "duplicate_status", "state_original", "district_normalized", "assessment_unit_name_normalized",
    "original_record"]
FOUR = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")


def mark_duplicates(recs: list[dict]) -> None:
    """Duplicate source records inside one document (same state, district and unit name, exact printed names with
    case and spacing aside: 'TRICHY-NORTH' and 'TRICHY NORTH' are distinct firkas). Flags, never removes.
    Records need doc_id, page, line_no, state, district, assessment_unit_name, official_category, record_id, flags (list)."""
    seen: dict[tuple, dict] = {}
    for r in sorted(recs, key=lambda x: (x["doc_id"], int(x["page"]), int(x["line_no"]))):
        k = (r["doc_id"], r["state"], " ".join((r["district"] or "").upper().split()),
             " ".join((r["assessment_unit_name"] or "").upper().split()))
        if k in seen:
            first = seen[k]
            same = first["official_category"] == r["official_category"]
            r["duplicate_status"] = ("DUPLICATE_OF " + first["record_id"] +
                                     ("" if same else " (CATEGORY_CONFLICT)"))
            if not same and "DUPLICATE_WITH_CONFLICTING_CATEGORY" not in r["flags"]:
                r["flags"].append("DUPLICATE_WITH_CONFLICTING_CATEGORY")
        else:
            seen[k] = r
            r["duplicate_status"] = "PRIMARY"


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def build(reg: Registry, cfg: dict, root: Path, cat_by_id: dict) -> dict:
    st = cfg["storage"]
    proc, audit = root / st["processed_dir"], root / st["audit_dir"]
    docs = {d["doc_id"]: d for d in reg.documents()}
    recs = [dict(r) for r in reg.records()]
    for r in recs:
        r["flags"] = json.loads(r["flags"] or "[]")
    mark_duplicates(recs)
    rows = []
    for r in recs:
        d = docs[r["doc_id"]]
        rows.append({
            **{k: r.get(k) for k in LABEL_COLS if k in r},
            "values_unit": "ham (hectare metre), as printed" if r["stage_of_extraction_pct"] or
            r["annual_groundwater_extraction"] else None,
            "source_document": d["title"], "source_doc_id": d["doc_id"], "source_url": d["final_url"] or d["url"],
            "source_page_or_table": f"PDF page {r['page']}, line {r['line_no']} ({r['table_ref']})",
            "source_publication_date": (f"CGWB repository posting date {d['catalogue_posted_on']}"
                                        if d["catalogue_posted_on"] else None),
            "source_sha256": d["sha256"], "flags": ";".join(r["flags"]),
            "duplicate_status": r["duplicate_status"],
            # the registry does not store the normalized keys: derive them here (empty in the 2026-12-03 output)
            "district_normalized": normalize_name(r["district"]),
            "assessment_unit_name_normalized": normalize_name(r["assessment_unit_name"])})
    rows.sort(key=lambda x: (x["state"], x["assessment_year"], x["source_doc_id"], x["district"] or "",
                             x["assessment_unit_name"] or ""))
    write_csv(proc / "official_labels.csv", LABEL_COLS, [[x.get(c) for c in LABEL_COLS] for x in rows])
    # partitions: one file per state, assessment year and source document
    part = proc / "by_state_year"
    for old in part.glob("*.csv") if part.exists() else []:
        old.unlink()
    groups = defaultdict(list)
    for x in rows:
        groups[(x["state"], x["assessment_year"], x["source_doc_id"])].append(x)
    for (s, y, did), g in groups.items():
        write_csv(part / f"{s.replace(' ', '_')}_{y}_{did}.csv", LABEL_COLS, [[x.get(c) for c in LABEL_COLS] for x in g])
    soe_cols = ["record_id", "state", "district", "assessment_unit_name", "assessment_unit_type", "assessment_year",
                "official_category", "stage_of_extraction_pct", "annual_extractable_resource",
                "annual_groundwater_extraction", "annual_groundwater_recharge", "source_doc_id",
                "source_page_or_table", "flags"]
    write_csv(proc / "stage_of_extraction.csv", soe_cols,
              [[x.get(c) for c in soe_cols] for x in rows if x["stage_of_extraction_pct"] is not None])

    # assessment-unit reference (no boundaries are claimed; none were obtained)
    ref = defaultdict(lambda: {"years": set(), "docs": set(), "types": set(), "names": set(), "districts": set()})
    for x in rows:
        if x["duplicate_status"] != "PRIMARY":
            continue
        k = (x["state"], normalize_name(x["district"]), normalize_name(x["assessment_unit_name"]))
        e = ref[k]
        e["years"].add(x["assessment_year"])
        e["docs"].add(x["source_doc_id"])
        e["types"].add(x["assessment_unit_type"] or "not stated")
        e["names"].add(x["assessment_unit_name"])
        e["districts"].add(x["district"])
    ref_rows = []
    for (s, dn, un), e in sorted(ref.items(), key=lambda kv: tuple(str(v) for v in kv[0])):
        ref_rows.append([s, dn, un, " | ".join(sorted(n for n in e["districts"] if n)),
                         " | ".join(sorted(n for n in e["names"] if n)), " | ".join(sorted(e["types"])),
                         "", "NOT AVAILABLE (no official boundary or coordinates obtained in M6)",
                         f"State > District > {('/'.join(sorted(e['types'])))}",
                         " ".join(str(y) for y in sorted(e["years"])), " ".join(sorted(e["docs"])),
                         "spelling variants across sources: " + " | ".join(sorted(e["names"]))
                         if len(e["names"]) > 1 else ""])
    write_csv(proc / "assessment_unit_reference.csv",
              ["state", "district_key", "unit_key", "district_as_published", "unit_names_as_published",
               "unit_type_as_published", "official_unit_id", "coordinates_or_polygon_reference",
               "administrative_hierarchy", "assessment_years", "source_doc_ids", "alternate_name_evidence"], ref_rows)

    # source inventory (configured documents and newer catalogue items for the four states)
    inv_cols = ["doc_id", "publisher", "title", "assessment_year", "coverage", "kind", "pnm_id",
                "catalogue_posted_on", "url", "final_url", "file_format", "bytes", "sha256", "http_status",
                "last_modified", "retrieved_utc", "download_status", "pages", "text_status", "has_unit_level",
                "has_categories", "has_soe_pct", "extraction_status", "extraction_note", "file_path"]
    inv = [[(d[c] if c != "file_path" or not d[c] else Path(d[c]).relative_to(root).as_posix()) for c in inv_cols]
           for d in docs.values()]
    configured = {d.get("pnm_id") for d in cfg["documents"]}
    extra = [e for pid, e in sorted(cat_by_id.items()) if pid not in configured and _four_state_or_national(e)]
    write_csv(audit / "source_inventory.csv", inv_cols, inv)
    write_csv(audit / "catalogue_items_not_downloaded.csv", ["pnm_id", "posted_on", "title_and_description", "reason"],
              [[e["pnm_id"], e["posted_on"], _clean_title(e["title_and_description"]), _not_downloaded_reason(e)]
               for e in extra])

    # coverage per state; categories; reconciliation between sources of the same state-year
    states = cfg["states"]
    by_sy = defaultdict(list)
    for x in rows:
        if x["duplicate_status"] == "PRIMARY":
            by_sy[(x["state"], x["assessment_year"], x["source_doc_id"])].append(x)
    cov_rows, cat_rows = [], []
    for (s, y, did), g in sorted(by_sy.items()):
        c = Counter(x["official_category"] or "UNRECOGNISED" for x in g)
        n_soe = sum(1 for x in g if x["stage_of_extraction_pct"] is not None)
        cat_rows.append([s, y, did, len(g)] + [c.get(k, 0) for k in FOUR + ("Saline", "UNRECOGNISED")] + [n_soe])
    write_csv(audit / "label_category_breakdown.csv",
              ["state", "assessment_year", "source_doc_id", "unit_records", *FOUR, "Saline", "unrecognised",
               "records_with_numeric_soe_pct"], cat_rows)
    unres = [dict(u) for u in reg.unresolved()]
    for s in states:
        years = sorted({y for (ss, y, _) in by_sy if ss == s})
        docs_s = sorted({did for (ss, _, did) in by_sy if ss == s})
        n_rec = sum(len(g) for (ss, _, _), g in by_sy.items() if ss == s)
        units = len({(normalize_name(x["district"]), normalize_name(x["assessment_unit_name"]))
                     for (ss, _, _), g in by_sy.items() if ss == s for x in g})
        n_soe = sum(1 for (ss, _, _), g in by_sy.items() if ss == s for x in g if x["stage_of_extraction_pct"])
        gaps = [f"{d['doc_id']}: {d['extraction_status']}" for d in docs.values()
                if d["coverage"] == s and d["extraction_status"] not in ("EXTRACTED",)]
        cov_rows.append([s, " ".join(map(str, years)), units, n_rec, n_soe, " ".join(docs_s), "; ".join(gaps)])
    write_csv(audit / "label_coverage_by_state.csv",
              ["state", "assessment_years_found", "distinct_units_any_year", "unit_records_extracted",
               "records_with_numeric_soe_pct", "source_doc_ids", "documents_not_yielding_unit_labels"], cov_rows)

    # cross-source reconciliation for the same state and year (national list vs state report)
    rec_rows, diff_rows = [], []
    for s in states:
        for y in sorted({y for (ss, y, _) in by_sy if ss == s}):
            srcs = [did for (ss, yy, did) in by_sy if ss == s and yy == y]
            nat = [d for d in srcs if d.startswith("CGWB-BLOCK")]
            sta = [d for d in srcs if not d.startswith("CGWB-BLOCK")]
            for a in nat:
                for b in sta:
                    ka = {(normalize_name(x["district"]), normalize_name(x["assessment_unit_name"])): x
                          for x in by_sy[(s, y, a)]}
                    kb = {(normalize_name(x["district"]), normalize_name(x["assessment_unit_name"])): x
                          for x in by_sy[(s, y, b)]}
                    ua = {k[1]: v for k, v in ka.items()}
                    ub = {k[1]: v for k, v in kb.items()}
                    both = set(ua) & set(ub)
                    agree = sum(1 for k in both if ua[k]["official_category"] == ub[k]["official_category"])
                    ca = Counter(x["official_category"] for x in ka.values())
                    cb = Counter(x["official_category"] for x in kb.values())
                    rec_rows.append([s, y, a, len(ka), b, len(kb), len(both), agree, len(both) - agree,
                                     json.dumps(dict(ca)), json.dumps(dict(cb)),
                                     "category counts identical" if ca == cb else "category counts differ"])
                    for k in sorted(both):
                        if ua[k]["official_category"] != ub[k]["official_category"]:
                            diff_rows.append([s, y, ua[k]["district"], k, a, ua[k]["category_original"],
                                              b, ub[k]["category_original"], ub[k]["stage_of_extraction_pct"]])
    write_csv(audit / "cross_source_reconciliation.csv",
              ["state", "assessment_year", "national_list_doc", "national_units", "state_report_doc",
               "state_report_units", "units_matched_by_name", "same_category", "different_category",
               "national_category_counts", "state_report_category_counts", "count_comparison"], rec_rows)
    write_csv(audit / "cross_source_category_differences.csv",
              ["state", "assessment_year", "district", "unit_key", "doc_a", "category_a", "doc_b", "category_b",
               "soe_pct_b"], diff_rows)

    # unresolved and missing
    miss = [[u["doc_id"], u["page"], u["line_no"], u["kind"], u["detail"], u["original_text"]] for u in unres]
    for d in docs.values():
        if d["download_status"] not in ("DOWNLOADED",):
            miss.append([d["doc_id"], None, None, "DOCUMENT_" + str(d["download_status"]), d["download_error"], None])
        if d["extraction_status"] in ("NO_TEXT_LAYER", "NO_UNIT_TABLE_FOUND"):
            miss.append([d["doc_id"], None, None, d["extraction_status"], d["extraction_note"], None])
    for x in rows:
        if x["flags"] and any(f in x["flags"] for f in ("NUMERIC_CELLS_IRREGULAR", "CATEGORY_DIFFERS",
                                                          "DUPLICATE_WITH_CONFLICTING", "CATEGORY_NOT_RECOGNISED")):
            miss.append([x["source_doc_id"], None, None, "RECORD_FLAGGED_FOR_REVIEW", x["flags"], x["record_id"]])
    for s in states:
        for y in (2020, 2022, 2023, 2024, 2025):
            if not any(ss == s and yy == y and not did.startswith("CGWB-BLOCK") for (ss, yy, did) in by_sy):
                miss.append([None, None, None, "NO_STATE_REPORT_UNIT_TABLE",
                             f"{s} {y}: no unit-level state-report table extracted; labels for this year come only "
                             f"from the national block-wise list (category only, no stage-of-extraction %)", None])
    miss.append(["IN-GRES", None, None, "SOURCE_UNREACHABLE",
                 "ingres.iith.ac.in did not resolve (DNS: non-existent domain) from this network on 2026-12-03; "
                 "IN-GRES unit-level data not obtained", None])
    write_csv(audit / "unresolved_and_missing_labels.csv",
              ["doc_id", "page", "line_no", "kind", "detail", "original_text_or_record"], miss)

    totals = {
        "unit_records": len(rows), "primary_records": sum(1 for x in rows if x["duplicate_status"] == "PRIMARY"),
        "duplicate_source_records": sum(1 for x in rows if x["duplicate_status"] != "PRIMARY"),
        "records_with_numeric_soe_pct": sum(1 for x in rows if x["stage_of_extraction_pct"] is not None),
        "category_counts": dict(Counter(x["official_category"] or "UNRECOGNISED" for x in rows)),
        "documents": len(docs), "documents_downloaded": sum(1 for d in docs.values() if d["download_status"] ==
                                                            "DOWNLOADED"),
        "unresolved_items": len(miss)}
    summary = {"title": "AquaViz M6 official groundwater assessment labels (four states)", "generated_utc": utcnow(),
               "states": states, "totals": totals,
               "per_state_year_source": {f"{s}|{y}|{did}": len(g) for (s, y, did), g in sorted(by_sy.items())},
               "category_definitions": cfg["category_definitions"],
               "notes": ["Published categories are kept as printed (category_original) and normalized only in "
                         "spelling; none is recomputed from the stage of extraction.",
                         "Stage-of-extraction and resource values are the printed decimal text; units ham.",
                         "No boundaries or coordinates were obtained: the unit reference has no geometry.",
                         "Leakage rule: stage of extraction and resource values define the category and must not "
                         "be used as predictors."],
               "outputs": {"labels": "data/processed/groundwater_labels/official_labels.csv",
                           "partitions": "data/processed/groundwater_labels/by_state_year/",
                           "stage_of_extraction": "data/processed/groundwater_labels/stage_of_extraction.csv",
                           "unit_reference": "data/processed/groundwater_labels/assessment_unit_reference.csv",
                           "audit_dir": st["audit_dir"]}}
    (audit / "m6_label_summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    return summary


def _four_state_or_national(e: dict) -> bool:
    import re
    return bool(re.search(r"(?i)madhya|\bMP\b|odisha|orissa|rajasthan|tamil|india|block|categori",
                          e["title_and_description"]))


def _clean_title(t: str) -> str:
    """Catalogue cell text without the leftover '/span>' fragment of the listing markup."""
    import re
    return re.sub(r"^\s*/?span>\s*", "", t).strip()


def _not_downloaded_reason(e: dict) -> str:
    import re
    t = e["title_and_description"]
    years = [int(y) for y in re.findall(r"\b(19\d\d|20\d\d)\b", t)]
    if years and max(years) < 2020:
        return "assessment before 2020 (outside the requested years)"
    if re.search(r"(?i)review of international practices", t):
        return "methodology review, no assessment results"
    if re.search(r"(?i)summary on status", t):
        return "state summary; the full state report for the same year is configured or was checked"
    if re.search(r"(?i)ground water quality of", t):
        return ("combined resources/level/quality publication; the state's dedicated resource report for the same "
                "year is configured (TN/OD/MP/RJ 2025 checked: OD 2025 item 1841 is a 3-page leaflet)")
    if re.search(r"(?i)national compilation.*2023\b", t):
        return "2023 national volume; 2023 units are taken from the block-wise list and the 2023 state reports"
    if re.search(r"(?i)semi-critical, critical and over-exploited", t):
        return ("list of Semi-Critical/Critical/Over-Exploited units only (no Safe units, no stage of extraction); "
                "the full block-wise lists are configured — review if a later assessment year is needed")
    if re.search(r"(?i)madhya|odisha|orissa|rajasthan|tamil", t):
        return "four-state item not configured — review"
    return "other state or national item not needed for the four states — review"
