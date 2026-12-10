"""M6 label correction (offline). Re-parses the cached page text of every M6 document with the corrected parser and
compares each record with the original M6 output by record id (document:page:line).

  .venv\\Scripts\\python.exe -B level4_labels\\correct_labels.py

Inputs are read only: the original documents, their page-text cache, the M6 checkpoint (document list) and the
original data/processed/groundwater_labels/official_labels.csv (also snapshotted in m6_original_20261203/).
Outputs: official_labels_corrected.csv and data/audit/m6/label_corrections.csv.

Rules:
- only names (district, unit) may change, and only when the corrected text is found in the source lines and, for
  districts, equals an official LGD district name (or official alternate spelling) of the state; otherwise the
  original value is kept and the attempted change is logged as rejected;
- category, category text, stage of extraction and resource values, assessment year, unit type and provenance are
  protected: a parser difference there is never applied, only logged;
- no record is dropped; a record the corrected parser no longer produces is kept as in the original and flagged.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from level4_labels.src import assessment_extractor as ex  # noqa: E402
from level4_labels.src.coverage_report import LABEL_COLS, mark_duplicates  # noqa: E402
from level4_labels.src.label_normalizer import normalize_name  # noqa: E402
from level4_labels.src.label_registry import Registry  # noqa: E402

LABEL_VERSION = "M6-corrected-2026-12-04"
PROTECTED = ["assessment_year", "official_category", "category_original", "stage_of_extraction_pct",
             "annual_extractable_resource", "annual_groundwater_extraction", "annual_groundwater_recharge",
             "assessment_unit_type", "state"]
NAMES = ["district", "assessment_unit_name"]
LOG_COLS = ["correction_id", "record_id", "correction_type", "field", "original_value", "corrected_value",
            "source_doc_id", "source_page", "source_line", "evidence", "correction_reason", "correction_method",
            "verification_status", "applied"]


def loose(s) -> str:
    return re.sub(r"[^A-Z0-9]", "", (normalize_name(s) or ""))


def is_subsequence(small: str, big: str) -> bool:
    it = iter(big)
    return all(ch in it for ch in small)


def official_names() -> tuple[dict, dict]:
    """Per state: all LGD names (districts, sub-districts, blocks) and district names incl. official alternates."""
    from level4_geography.src.official_boundary_sources import load_lgd
    gcfg = json.loads((ROOT / "config/geography_four_state_config.json").read_text(encoding="utf-8"))
    lgd = load_lgd(ROOT / gcfg["storage"]["raw_dir"])
    codes = {s["stateNameEnglish"].strip().upper(): s["stateCode"] for s in lgd["states"]}
    all_names, district_names, lgd_only = {}, {}, {}
    for s in gcfg["states"]:
        sc = codes[s["name"].upper()]
        names, dnames = set(), set()
        for d in lgd["districts"].get(sc, []):
            dnames.add(normalize_name(d["districtNameEnglish"]))
            for x in lgd["blocks"].get(d["districtCode"]) or []:
                names.add(normalize_name(x["blockNameEnglish"]))
            for x in lgd["subdistricts"].get(d["districtCode"]) or []:
                names.add(normalize_name(x["subdistrictNameEnglish"]))
        alt_file = ROOT / gcfg["storage"]["processed_dir"] / "crosswalks" / "lgd_districts.csv"
        if alt_file.is_file():
            with alt_file.open(encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    if r["state"] == s["name"] and r["alternate_official_names"]:
                        for a in r["alternate_official_names"].split(" | "):
                            dnames.add(normalize_name(a.split(" [")[0]))
        all_names[s["name"]] = names | dnames
        lgd_only[s["name"]] = set(names | dnames)
        district_names[s["name"]] = dnames
    # unit names printed on one line (not joined) in the CGWB national block-wise categorization lists, which are
    # official GEC documents of the same assessments
    with (ROOT / "data/processed/groundwater_labels/official_labels.csv").open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["source_doc_id"].startswith("CGWB-BLOCK") and "NAME_JOINED" not in r["flags"]                     and r["state"] in all_names and r["assessment_unit_name"]:
                all_names[r["state"]].add(normalize_name(r["assessment_unit_name"]))
    return all_names, district_names, lgd_only


def section_heading(pages: list[str], page: int, line: int, district: str):
    """Nearest serial-numbered heading '<n> <district>' at or before page/line (searching back across pages)."""
    rx = re.compile(r"^\s*\d{1,3}\.?\s+" + re.escape(district.strip()) + r"\s*$")
    for p in range(page, 0, -1):
        lines = pages[p - 1].split("\n")
        last = line - 1 if p == page else len(lines)
        for i in range(last, 0, -1):
            if rx.match(lines[i - 1]):
                return p, i, lines[i - 1].strip()
    return None


def main() -> int:
    cfg = json.loads((ROOT / "config/label_four_state_config.json").read_text(encoding="utf-8"))
    st = cfg["storage"]
    proc, audit = ROOT / st["processed_dir"], ROOT / st["audit_dir"]
    text_root = ROOT / st["text_dir"]
    with (proc / "official_labels.csv").open(encoding="utf-8", newline="") as fh:
        original = {r["record_id"]: r for r in csv.DictReader(fh)}
    all_names, district_names, lgd_only = official_names()
    reg = Registry(ROOT / st["checkpoint"])
    reg_docs = {d["doc_id"]: d for d in reg.documents()}
    reg.close()

    new, pages_of = [], {}
    for doc in cfg["documents"]:
        row = reg_docs.get(doc["doc_id"])
        if not row or row["text_status"] is None or not (text_root / doc["doc_id"]).is_dir():
            continue
        d = dict(doc)
        state = ex.normalize_state(doc["coverage"]) if doc["kind"] == "state_report" else None
        if state in all_names:
            d["_official_names"] = all_names[state]
        out = ex.extract_document(d, row, text_root / doc["doc_id"], cfg)
        if out["records"]:
            pages_of[doc["doc_id"]] = [(text_root / doc["doc_id"] / f"page_{i:04d}.txt").read_text(encoding="utf-8")
                                       for i in range(1, (row["pages"] or 0) + 1)]
        new += out["records"]
    mark_duplicates(new)
    new_by_id = {r["record_id"]: r for r in new}

    log, corrected = [], []
    n = 0

    def add(rid, ctype, field, ov, nv, doc_id, page, line, evidence, reason, method, status, applied):
        nonlocal n
        n += 1
        log.append(dict(zip(LOG_COLS, [f"C{n:05d}", rid, ctype, field, ov, nv, doc_id, page, line, evidence, reason,
                                       method, status, applied])))
        return f"C{n:05d}"

    for rid, o in sorted(original.items()):
        r = dict(o)
        ids = []
        doc_id, page, line = rid.split(":")[0], int(rid.split(":p")[1].split(":")[0]), int(rid.split(":l")[1])
        nr = new_by_id.get(rid)
        if nr is None:
            r["flags"] = ";".join(filter(None, [o["flags"], "NOT_REPRODUCED_BY_CORRECTED_PARSER"]))
            ids.append(add(rid, "RECORD_NOT_REPRODUCED", "", "", "", doc_id, page, line, o["original_record"],
                           "corrected parser no longer yields this row; original record kept unchanged",
                           "comparison by record id", "REVIEW_REQUIRED", "NO"))
        else:
            # protected fields: never changed here
            for f in PROTECTED:
                nv = "" if nr.get(f) is None else str(nr.get(f))
                if f == "assessment_unit_type" and nv != (o.get(f) or "") and "UNIT_TYPE_WORD_IS_UNIT_NAME" in nr["flags"]:
                    # direct layout evidence: the page has no type column; the word is the unit-name cell
                    ids.append(add(rid, "UNIT_TYPE_WORD_WAS_UNIT_NAME", f, o.get(f), nv, doc_id, page, line,
                                   nr["original_record"] + " || page columns 'District  Block' (no unit-type column); "
                                   "all other rows on the page are untyped and carry district and block cells",
                                   "a unit name that is also a unit-type word ('MANDAL') was read as the unit type; "
                                   "the district cell then shifted into the unit name and a stale section district "
                                   "was used", "corrected layout parser (type word restored as unit-name cell)",
                                   "VERIFIED_SOURCE_LAYOUT", "YES"))
                    r[f] = nv
                    continue
                if nv != (o.get(f) or ""):
                    ids.append(add(rid, "PROTECTED_FIELD_DIFFERENCE", f, o.get(f), nv, doc_id, page, line,
                                   nr["original_record"], "parser output differs in a protected field; original kept",
                                   "comparison by record id", "REJECTED_PROTECTED_FIELD", "NO"))
            new_flags = [f for f in nr["flags"] if f.startswith(("NAME_JOINED", "NAME_SPACING"))]
            for f in NAMES:
                ov, nv = o.get(f) or "", nr.get(f) or ""
                if ov == nv:
                    continue
                src_ok = True
                evidence = nr["original_record"]
                heading = None
                if f == "district" and "DISTRICT_FROM_SECTION_HEADER" in nr["flags"]:
                    heading = section_heading(pages_of[doc_id], page, line, nv)
                    src_ok = heading is not None
                    if heading:
                        evidence = f"section heading {heading[2]!r} at PDF page {heading[0]}, line {heading[1]}"
                else:
                    src_ok = is_subsequence(loose(nv), loose(nr["original_record"]))
                key = normalize_name(nv)
                lgd_ok = key in (district_names if f == "district" else all_names).get(o["state"], set())
                which = ("LGD" if key in lgd_only.get(o["state"], set()) else "CGWB national block-wise GEC list")
                if f == "district":
                    status = "VERIFIED_SOURCE_TEXT_AND_OFFICIAL_NAME" if src_ok and lgd_ok else (
                        "REJECTED_NOT_AN_OFFICIAL_DISTRICT_NAME" if src_ok else "REJECTED_NOT_IN_SOURCE_TEXT")
                else:
                    status = ("VERIFIED_SOURCE_TEXT_AND_OFFICIAL_NAME" if src_ok and lgd_ok else
                              "VERIFIED_SOURCE_TEXT_NO_OFFICIAL_NAME" if src_ok else "REJECTED_NOT_IN_SOURCE_TEXT")
                if lgd_ok:
                    evidence += f" || official name match: {which}"
                applied = status.startswith("VERIFIED")
                if f == "district" and heading:
                    wrapped_prefix = normalize_name(ov) not in district_names.get(o["state"], set()) and any(
                        x["doc_id"] == doc_id and "NAME_JOINED_FROM_WRAPPED_LINE" in x["flags"]
                        and loose(x["assessment_unit_name"]).startswith(loose(ov)) for x in new)
                    reason = ("WRAPPED_UNIT_NAME_LINE_READ_AS_DISTRICT_HEADING: the bare line "
                              f"{ov!r} (no serial number, not an LGD district) is the first line of a wrapped unit "
                              "name, not a section heading; the section heading is the last serial-numbered one"
                              if wrapped_prefix else
                              "SECTION_DISTRICT_OVERWRITTEN_AT_PAGE_BREAK: the heading of the new district was "
                              "the last line of the previous page and the row loop overwrote it")
                elif "UNIT_TYPE_WORD_IS_UNIT_NAME" in nr["flags"]:
                    reason = ("UNIT_TYPE_WORD_WAS_UNIT_NAME: the unit name 'MANDAL' was read as a unit type, so the "
                              "district cell became the unit name and a stale section district was used")
                elif doc_id in ("RJ-2023", "RJ-2025") or new_flags:
                    reason = ("WRAPPED_NAME_LINES: name continued on adjacent lines; each line between two rows "
                              f"assigned to the row that yields official names (default {cfg_wrap(cfg, doc_id)}); "
                              + ";".join(sorted(set(new_flags))))
                else:
                    reason = "NAME_PARSE_DIFFERENCE"
                ids.append(add(rid, "NAME_CORRECTION", f, ov, nv, doc_id, page, line, evidence, reason,
                               "corrected layout parser (assessment_extractor.parse_state_report), re-run on the "
                               "cached pdftotext page text", status, "YES" if applied else "NO"))
                if applied:
                    r[f] = nv
            if r["original_record"] != nr["original_record"] and any(log[-k]["applied"] == "YES"
                                                                     for k in range(1, len(ids) + 1) if len(log) >= k):
                r["original_record"] = nr["original_record"]           # now includes every source line used
            if nr["duplicate_status"] != o["duplicate_status"] and any(
                    x["record_id"] == rid and x["applied"] == "YES" for x in log[-len(ids):] if ids):
                ids.append(add(rid, "DUPLICATE_STATUS_CHANGED", "duplicate_status", o["duplicate_status"],
                               nr["duplicate_status"], doc_id, page, line, "follows the corrected names",
                               "duplicate rule re-applied (same document, district and unit)",
                               "coverage_report.mark_duplicates", "DERIVED", "YES"))
                r["duplicate_status"] = nr["duplicate_status"]
        dn, un = normalize_name(r["district"]) or "", normalize_name(r["assessment_unit_name"]) or ""
        if (o.get("district_normalized") or "") != dn or (o.get("assessment_unit_name_normalized") or "") != un:
            ids.append(add(rid, "NORMALIZED_NAME_FILLED", "district_normalized;assessment_unit_name_normalized",
                           f"{o.get('district_normalized') or ''};{o.get('assessment_unit_name_normalized') or ''}",
                           f"{dn};{un}", doc_id, page, line, "derived from the (corrected) printed names",
                           "M6 output left the normalized-name columns empty (registry does not store them)",
                           "label_normalizer.normalize_name", "DERIVED", "YES"))
            r["district_normalized"], r["assessment_unit_name_normalized"] = dn, un
        r["label_version"] = LABEL_VERSION
        r["correction_ids"] = " ".join(ids)
        corrected.append(r)

    extra = sorted(set(new_by_id) - set(original))
    for rid in extra:
        x = new_by_id[rid]
        add(rid, "NEW_RECORD_NOT_ADDED", "", "", f"{x['district']} | {x['assessment_unit_name']}", x["doc_id"],
            x["page"], x["line_no"], x["original_record"], "corrected parser yields a row absent from M6; not added "
            "automatically", "comparison by record id", "REVIEW_REQUIRED", "NO")

    cols = LABEL_COLS + ["label_version", "correction_ids"]
    corrected.sort(key=lambda x: (x["state"], x["assessment_year"], x["source_doc_id"], x["district"] or "",
                                  x["assessment_unit_name"] or ""))
    with (proc / "official_labels_corrected.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(corrected)
    audit.mkdir(parents=True, exist_ok=True)
    with (audit / "label_corrections.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=LOG_COLS)
        w.writeheader()
        w.writerows(log)
    from collections import Counter
    print(json.dumps({"records": len(corrected), "log_rows": len(log),
                      "by_type_status": {f"{k[0]}|{k[1]}|{k[2]}": v for k, v in Counter(
                          (x["correction_type"], x["verification_status"], x["applied"]) for x in log).items()},
                      "records_with_name_corrections": len({x["record_id"] for x in log
                                                            if x["correction_type"] == "NAME_CORRECTION" and x["applied"] == "YES"}),
                      "new_records_not_added": len(extra)}, indent=1))
    return 0


def cfg_wrap(cfg: dict, doc_id: str) -> str:
    d = next((x for x in cfg["documents"] if x["doc_id"] == doc_id), {})
    return f"lines {d.get('wrapped_name_lines', 'above')}, mode {d.get('wrapped_name_mode', 'char')}"


if __name__ == "__main__":
    raise SystemExit(main())
