"""Task 2: assessment-unit type and identity, recovered only from official evidence already held by the project.

Evidence grades for a record's unit type (highest available wins; nothing is inferred from a name alone):
  A  PRINTED_IN_RECORD           the record's own table row prints the type (M6 field, or M7 PRINTED_IN_RECORD_SOURCE)
  B  SOURCE_DOCUMENT_STATEMENT   the same document states the type of its assessment units (page cited)
  C  NATIONAL_COMPILATION_STATEMENT  the National Compilation's per-state/year unit-type note (page cited)
  -  NOT_RECOVERED

Urban assessment units: the MP reports state "313 administrative blocks and 4 urban areas" and RJ-2025 states "295 blocks
+ 07 Urban units". A unit whose published name carries 'URBAN' is therefore NOT typed BLOCK by a statement; it is kept as
its own type (URBAN_AREA when its document states urban units, otherwise URBAN_AREA_REVIEW). Taluks, firkas and blocks are
never converted into each other.

Identity: no source publishes an official GEC assessment-unit identifier, so `official_gec_unit_id` is always blank and
reported as NOT_PUBLISHED_IN_SOURCE. LGD codes certified by M7 are administrative links (LGD block / sub-district), valid as
identity only when the LGD entity type matches the unit type.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

from .common import FOUR_STATES, INPUTS, ROOT, read_csv

URBAN = re.compile(r"urban", re.I)
TYPE_WORDS = (("firka", "FIRKA"), ("taluk", "TALUK"), ("mandal", "MANDAL"), ("block", "BLOCK"), ("urban", "URBAN_AREA"))
LGD_FOR_TYPE = {"BLOCK": "LGD_BLOCK", "TALUK": "LGD_SUBDISTRICT"}

XW_KEEP = ("record_id", "official_unit_type", "unit_type_basis", "unit_type_published", "official_unit_id",
           "official_unit_id_type", "identity_status", "district_lgd_code", "assessment_series")
RAW_KEEP = ("record_id", "assessment_unit_type", "official_assessment_unit_id", "official_assessment_unit_id_type",
            "unit_identity_status", "district_lgd_code", "assessment_series")


def document_statements(root: Path = ROOT) -> dict[str, dict]:
    """doc_id -> {'types': set, 'refs': 'doc p.N: text'} from the M7 unit-type evidence lines (document text)."""
    out: dict[str, dict] = defaultdict(lambda: {"types": set(), "refs": []})
    for r in read_csv(root / INPUTS["unit_type_document_evidence"]):
        low = r["text"].casefold()
        if "assessment unit" not in low and "assessment units" not in low:
            continue
        for w, t in TYPE_WORDS:
            if w in low:
                out[r["doc_id"]]["types"].add(t)
        out[r["doc_id"]]["refs"].append(f"{r['doc_id']} p.{r['page']}: {r['text'].strip()[:110]}")
    return dict(out)


def compilation_statements(root: Path = ROOT) -> dict[tuple[str, str], dict]:
    return {(r["assessment_year"], r["state"]): r for r in read_csv(root / INPUTS["official_unit_types"])}


def _norm_status(s: str) -> str:
    """'IDENTITY_CANDIDATE (M7 CANDIDATE)' -> 'CANDIDATE'; crosswalk and nationwide spellings share one vocabulary."""
    t = (s or "").split(" ")[0] or "NONE"
    return {"IDENTITY_CANDIDATE": "CANDIDATE"}.get(t, t)


def resolve(record: dict, xw: dict | None, raw: dict | None, docs: dict, comp: dict) -> dict:
    printed = (record.get("assessment_unit_type") or "").strip().upper()
    name = record.get("assessment_unit_name", "")
    doc = record.get("source_doc_id", "")
    year, state = record.get("assessment_year", ""), record.get("state", "")
    flags: list[str] = []
    utype, grade, basis, ref = "", "-", "NOT_RECOVERED", ""
    if printed:
        utype, grade, basis, ref = printed, "A", "PRINTED_IN_RECORD", record.get("source_page_or_table", "")
    elif xw and xw.get("unit_type_basis") == "PRINTED_IN_RECORD_SOURCE":
        utype, grade, basis, ref = xw["official_unit_type"], "A", "PRINTED_IN_RECORD", "M7 crosswalk PRINTED_IN_RECORD_SOURCE"
    elif doc in docs and docs[doc]["types"] - {"URBAN_AREA"}:
        t = docs[doc]["types"] - {"URBAN_AREA"}
        if len(t) == 1:
            utype, grade, basis, ref = next(iter(t)), "B", "SOURCE_DOCUMENT_STATEMENT", docs[doc]["refs"][0]
        else:
            flags.append(f"DOCUMENT_STATES_SEVERAL_TYPES({'/'.join(sorted(t))})")
    if not utype and (year, state) in comp:
        c = comp[(year, state)]
        utype, grade, basis = c["official_unit_type"], "C", "NATIONAL_COMPILATION_STATEMENT"
        ref = f"{c['source_document']} p.{c['source_page']}"
    if URBAN.search(name):
        doc_urban = "URBAN_AREA" in docs.get(doc, {}).get("types", set())
        if utype and utype != "URBAN_AREA":
            flags.append(f"URBAN_NAMED_UNIT_NOT_TYPED_{utype}" + ("_PRINTED" if grade == "A" else "_BY_STATEMENT"))
        utype = "URBAN_AREA" if doc_urban else "URBAN_AREA_REVIEW"
        basis += "+URBAN_UNIT_NAME" + ("+DOCUMENT_STATES_URBAN_UNITS" if doc_urban else "")
    m7_type = (xw or {}).get("official_unit_type", "")
    if m7_type and utype and m7_type != utype:
        flags.append(f"M7_TYPE_DIFFERS({m7_type})")
    src = xw or raw or {}
    link_id = src.get("official_unit_id") or src.get("official_assessment_unit_id") or ""
    link_type = src.get("official_unit_id_type") or src.get("official_assessment_unit_id_type") or ""
    status = _norm_status(src.get("identity_status") or src.get("unit_identity_status") or "")
    link_ok = bool(link_id) and LGD_FOR_TYPE.get(utype) == link_type
    if link_id and not link_ok:
        flags.append(f"ADMIN_LINK_TYPE_MISMATCH({link_type} for {utype or 'UNTYPED'})")
    return {
        "record_id": record["record_id"], "state": state, "assessment_year": year,
        "district_as_published": record.get("district", ""), "unit_name_as_published": name,
        "source_doc_id": doc, "unit_type_printed": printed, "resolved_unit_type": utype or "NOT_RECOVERED",
        "evidence_grade": grade, "evidence_basis": basis, "evidence_reference": ref, "m7_unit_type": m7_type,
        "official_gec_unit_id": "", "gec_unit_id_status": "NOT_PUBLISHED_IN_SOURCE",
        "admin_link_id": link_id, "admin_link_type": link_type, "admin_link_valid_for_type": "YES" if link_ok else "NO",
        "identity_status": status if src else "NOT_IN_M7_OR_NATIONWIDE",
        "identity_source": "M7_CROSSWALK" if xw else ("NATIONWIDE_CORRECTED_LABELS" if raw else "NONE"),
        "district_lgd_code": src.get("district_lgd_code", ""), "flags": ";".join(flags),
    }


def build(root: Path = ROOT, records: list[dict] | None = None) -> tuple[list[dict], list[dict], dict]:
    from .common import load_four_state_labels
    records = records if records is not None else load_four_state_labels(root)
    ids = {r["record_id"] for r in records}
    xw = {r["record_id"]: r for r in read_csv(root / INPUTS["label_geography_crosswalk"], XW_KEEP,
                                               lambda r: r["record_id"] in ids)}
    raw = {r["record_id"]: r for r in read_csv(root / INPUTS["nationwide_corrected_labels"], RAW_KEEP,
                                                lambda r: r["record_id"] in ids and r["record_id"] not in xw)}
    docs, comp = document_statements(root), compilation_statements(root)
    rows = [resolve(r, xw.get(r["record_id"]), raw.get(r["record_id"]), docs, comp) for r in records]
    return rows, coverage(rows), summary(rows)


def coverage(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["state"], r["assessment_year"], r["resolved_unit_type"])].append(r)
    out = []
    for (st, yr, ut), rs in sorted(groups.items()):
        g = Counter(r["evidence_grade"] for r in rs)
        s = Counter(r["identity_status"] for r in rs)
        out.append({
            "state": st, "assessment_year": yr, "resolved_unit_type": ut, "records": len(rs),
            "type_printed_in_record_A": g["A"], "type_source_document_statement_B": g["B"],
            "type_national_compilation_statement_C": g["C"], "type_not_recovered": g["-"],
            "type_printed_originally_in_m6": sum(1 for r in rs if r["unit_type_printed"]),
            "official_gec_unit_id": 0,
            "admin_link_valid_for_type": sum(1 for r in rs if r["admin_link_valid_for_type"] == "YES"),
            "identity_verified": s["IDENTITY_VERIFIED"], "identity_candidate": s["CANDIDATE"],
            "identity_unresolved": s["UNRESOLVED"], "unit_as_published_parent_verified": s["UNIT_AS_PUBLISHED_PARENT_VERIFIED"],
            "identity_other": sum(v for k, v in s.items() if k not in ("IDENTITY_VERIFIED", "CANDIDATE", "UNRESOLVED",
                                                                      "UNIT_AS_PUBLISHED_PARENT_VERIFIED")),
            "flagged_records": sum(1 for r in rs if r["flags"]),
        })
    return out


def summary(rows: list[dict]) -> dict:
    n = len(rows)
    by_state = {}
    for st in FOUR_STATES:
        rs = [r for r in rows if r["state"] == st]
        g = Counter(r["evidence_grade"] for r in rs)
        by_state[st] = {"records": len(rs), "type_printed_in_m6": sum(1 for r in rs if r["unit_type_printed"]),
                        "type_recovered_A_B_C": {"A": g["A"], "B": g["B"], "C": g["C"]}, "not_recovered": g["-"],
                        "types": dict(Counter(r["resolved_unit_type"] for r in rs)),
                        "identity_verified": sum(1 for r in rs if r["identity_status"] == "IDENTITY_VERIFIED"),
                        "admin_link_valid_for_type": sum(1 for r in rs if r["admin_link_valid_for_type"] == "YES")}
    flags = Counter(f.split("(")[0] for r in rows for f in r["flags"].split(";") if f)
    return {"records": n, "type_missing_in_m6": sum(1 for r in rows if not r["unit_type_printed"]),
            "type_recovered_with_evidence": sum(1 for r in rows if r["evidence_grade"] in ("A", "B", "C")),
            "type_recovered_by_grade": dict(Counter(r["evidence_grade"] for r in rows)),
            "type_not_recovered": sum(1 for r in rows if r["evidence_grade"] == "-"),
            "official_gec_unit_ids_published": 0,
            "identity_status": dict(Counter(r["identity_status"] for r in rows)),
            "admin_link_valid_for_type": sum(1 for r in rows if r["admin_link_valid_for_type"] == "YES"),
            "flags": dict(flags), "by_state": by_state}


FIELDS = ["record_id", "state", "assessment_year", "district_as_published", "unit_name_as_published", "source_doc_id",
          "unit_type_printed", "resolved_unit_type", "evidence_grade", "evidence_basis", "evidence_reference",
          "m7_unit_type", "official_gec_unit_id", "gec_unit_id_status", "admin_link_id", "admin_link_type",
          "admin_link_valid_for_type", "identity_status", "identity_source", "district_lgd_code", "flags"]
COVERAGE_FIELDS = ["state", "assessment_year", "resolved_unit_type", "records", "type_printed_in_record_A",
                   "type_source_document_statement_B", "type_national_compilation_statement_C", "type_not_recovered",
                   "type_printed_originally_in_m6", "official_gec_unit_id", "admin_link_valid_for_type",
                   "identity_verified", "identity_candidate", "identity_unresolved",
                   "unit_as_published_parent_verified", "identity_other", "flagged_records"]
