"""Task A: urban assessment units typed BLOCK by M7 - evidence audit, correction overlay and impact audit.

The original M7 crosswalk and every M6/M8 artifact are read only. The correction is a separate overlay (one row per
affected label record) that keeps every original value and adds a proposed type, the evidence and a status. It is
PROPOSED_NOT_APPLIED until a separate verification session and the operator accept it.

A name ending in 'URBAN' only selects candidates; it never decides the type. The type is decided by the evidence
registry below, whose quotes are re-checked against the cached page text of each official document at run time:

  CONFIRMED_UNIT_LEVEL_SAME_DOCUMENT   the record's own document names this unit as an urban assessment unit
  SUPPORTED_UNIT_LEVEL_SAME_YEAR       a same-year official state report names this unit as urban (record from a list
                                       that prints no type)
  REVIEW_REQUIRED                      only statements about other years or generic counts -> type left unresolved
  QUARANTINED_CONFLICTING_EVIDENCE     official evidence for this unit-year disagrees (e.g. an urban table and a
                                       BLOCK type column in the same report) -> excluded until the operator decides
Precedence of the generic National Compilation note ("Blocks" for MP and RJ) is lowest: it lists one type per state and
does not address the urban units these state reports describe separately.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from pathlib import Path

from offline_preparation.geography.hierarchy import assert_same_unit_type

from .common import INPUTS, ROOT, letters, read_csv

RULE_VERSION = "urban-overlay-1"
URBAN_NAME = re.compile(r"urban", re.I)
UNUSABLE_TYPES = ("UNRESOLVED_REVIEW", "QUARANTINED", "UNRESOLVED", "NOT_RECOVERED", "NOT_STATED", "")

# Official evidence (document, page, exact quote, what it establishes). Quotes are checked against the text cache.
EVIDENCE = [
    {"id": "MP-2023-p76", "doc": "MP-2023", "page": 76, "year": "2023", "state": "Madhya Pradesh",
     "kind": "UNIT_NAMED_URBAN", "quote": "313 administrative blocks and 4 urban areas i.e Bhopal, Indore, Gwalior and",
     "continuation": "Jabalpur.", "units": ["Bhopal", "Indore", "Gwalior", "Jabalpur"]},
    {"id": "MP-2024-p83", "doc": "MP-2024", "page": 83, "year": "2024", "state": "Madhya Pradesh",
     "kind": "UNIT_NAMED_URBAN", "quote": "313 administrative blocks and 4 urban areas i.e Bhopal, Indore, Gwalior and",
     "continuation": "Jabalpur.", "units": ["Bhopal", "Indore", "Gwalior", "Jabalpur"]},
    {"id": "MP-2025-p79", "doc": "MP-2025", "page": 79, "year": "2025", "state": "Madhya Pradesh",
     "kind": "UNIT_NAMED_URBAN", "quote": "313 administrative blocks and 4 urban areas i.e Bhopal, Indore, Gwalior and",
     "continuation": "Jabalpur.", "units": ["Bhopal", "Indore", "Gwalior", "Jabalpur"]},
    {"id": "RJ-2023-p11", "doc": "RJ-2023", "page": 11, "year": "2023", "state": "Rajasthan",
     "kind": "COUNT_STATEMENT", "quote": "In the year 2022, 07 (seven) new urban assessment units have been added apart from 295",
     "units": []},
    {"id": "RJ-2023-p44", "doc": "RJ-2023", "page": 44, "year": "2023", "state": "Rajasthan",
     "kind": "URBAN_TABLE", "quote": "Annexure-II Ground Water Resources of Urban Cities, Rajasthan-2023", "units": "TABLE"},
    {"id": "RJ-2025-p79", "doc": "RJ-2025", "page": 79, "year": "2025", "state": "Rajasthan",
     "kind": "COUNT_STATEMENT", "quote": "302 (295 blocks + 07 Urban units)", "units": []},
    {"id": "RJ-2025-p89", "doc": "RJ-2025", "page": 89, "year": "2025", "state": "Rajasthan",
     "kind": "URBAN_TABLE", "quote": "Table: 6.3 Urban assessment units and SoE", "units": "TABLE"},
]
# Same-document evidence that contradicts an urban type (row-level type column printing BLOCK).
CONTRADICTING_ROW_TYPE = {"RJ-2025": "annexure rows (PDF pp.126-136) print BLOCK in the unit-type column"}


def _page_text(root: Path, doc: str, page: int) -> str:
    for d in INPUTS["text_dirs"]:
        p = root / d / doc / f"page_{page:04d}.txt"
        if p.is_file():
            return p.read_text(encoding="utf-8", errors="replace")
    return ""


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def verify_evidence(root: Path = ROOT, registry=EVIDENCE) -> list[dict]:
    """Re-check every quote in the cached page text; table entries also list the unit names found on the page."""
    out = []
    for e in registry:
        text = _page_text(root, e["doc"], e["page"])
        found = _norm_ws(e["quote"]) in _norm_ws(text)
        if found and e.get("continuation"):
            found = _norm_ws(e["continuation"]) in _norm_ws(text)
        units = e["units"]
        if units == "TABLE":
            units = sorted({m.group(0) for m in re.finditer(r"[A-Z][A-Z]+_URBAN", text)})
        out.append(dict(e, units=units, quote_found_in_text=found, units_letters=[letters(u) for u in units]))
    return out


def unit_base(name: str) -> str:
    """'BHOPAL_URBAN' / 'Bhopal Urban' -> 'bhopal' (only to look the unit up in an evidence list)."""
    return letters(URBAN_NAME.sub("", name))


def classify(rec: dict, verified: list[dict]) -> dict:
    """Evidence status and proposed type for one urban-named label record."""
    st, yr, doc, base = rec["state"], rec["assessment_year"], rec["source_doc_id"], unit_base(rec["unit_name_as_published"])
    own, same_year, other = [], [], []
    for e in verified:
        if e["state"] != st or not e["quote_found_in_text"]:
            continue
        unit_level = e["kind"] in ("UNIT_NAMED_URBAN", "URBAN_TABLE") and \
            any(unit_base(u) == base or letters(u) == base for u in e["units"])
        if e["doc"] == doc and unit_level:
            own.append(e["id"])
        elif e["year"] == yr and unit_level:
            same_year.append(e["id"])
        else:
            other.append(e["id"])
    conflicts = []
    if doc in CONTRADICTING_ROW_TYPE:
        conflicts.append(f"{doc}: {CONTRADICTING_ROW_TYPE[doc]}")
    year_docs = {e["doc"] for e in verified if e["state"] == st and e["year"] == yr}
    for d in year_docs:
        if d != doc and d in CONTRADICTING_ROW_TYPE and same_year:
            conflicts.append(f"{d} (same-year report): {CONTRADICTING_ROW_TYPE[d]}")
    if conflicts and (own or same_year):
        status, proposed = "QUARANTINED_CONFLICTING_EVIDENCE", "QUARANTINED"
    elif own:
        status, proposed = "CONFIRMED_UNIT_LEVEL_SAME_DOCUMENT", "URBAN_AREA"
    elif same_year:
        status, proposed = "SUPPORTED_UNIT_LEVEL_SAME_YEAR", "URBAN_AREA"
    else:
        status, proposed = "REVIEW_REQUIRED", "UNRESOLVED_REVIEW"
    return {"evidence_status": status, "proposed_unit_type": proposed,
            "evidence_own_document": ";".join(own), "evidence_same_year": ";".join(same_year),
            "evidence_other_years_or_counts": ";".join(sorted(set(other))), "conflicting_evidence": " | ".join(conflicts)}


def typed_identity_key(unit_type: str, rec: dict) -> str:
    """Typed key for an assessment unit: never an official ID; the unit type is part of identity."""
    return "|".join([unit_type, letters(rec["state"]), rec.get("district_lgd_code") or letters(rec["district_as_published"]),
                     letters(rec["unit_name_as_published"])])


def overlay_row(rec: dict, verified: list[dict]) -> dict:
    c = classify(rec, verified)
    oid = hashlib.sha256(f"{RULE_VERSION}|{rec['record_id']}".encode()).hexdigest()[:16]
    return {
        "overlay_id": f"OV-{oid}", "rule_version": RULE_VERSION, "record_id": rec["record_id"],
        "state": rec["state"], "assessment_year": rec["assessment_year"], "source_doc_id": rec["source_doc_id"],
        "source_page_or_table": rec.get("source_page_or_table", ""), "district_as_published": rec["district_as_published"],
        "district_lgd_code": rec.get("district_lgd_code", ""), "unit_name_as_published": rec["unit_name_as_published"],
        "in_m7_crosswalk": "YES" if rec.get("m7_unit_type") else "NO",
        "original_m7_unit_type": rec.get("m7_unit_type", ""), "original_unit_type_printed": rec.get("unit_type_printed", ""),
        "original_official_unit_id": rec.get("admin_link_id", ""), "original_official_unit_id_type": rec.get("admin_link_type", ""),
        "original_identity_status": rec.get("identity_status", ""),
        **c,
        "proposed_identity_key": typed_identity_key(c["proposed_unit_type"], rec)
        if c["proposed_unit_type"] == "URBAN_AREA" else "",
        "official_unit_id_assigned": "", "independently_confirmed": "NO (separate verification session required)",
        "application_status": "PROPOSED_NOT_APPLIED",
    }


def build_overlay(identity_rows: list[dict], verified: list[dict]) -> list[dict]:
    return [overlay_row(r, verified) for r in identity_rows if URBAN_NAME.search(r["unit_name_as_published"])]


def apply_overlay(rows: list[dict], overlay: list[dict], type_field: str = "official_unit_type") -> list[dict]:
    """Return copies with effective_unit_type; originals untouched. Idempotent: the effective type is always computed
    from the original field and the overlay, never from a previous effective value."""
    by_id = {o["record_id"]: o for o in overlay}
    out = []
    for r in rows:
        x = dict(r)
        o = by_id.get(r["record_id"])
        x["effective_unit_type"] = o["proposed_unit_type"] if o else (r.get(type_field) or "UNRESOLVED")
        x["overlay_id"] = o["overlay_id"] if o else ""
        out.append(x)
    return out


def collisions(rows: list[dict]) -> list[tuple]:
    """Typed identity keys claimed by more than one PRIMARY record of the same document and year."""
    seen: dict[tuple, list[str]] = defaultdict(list)
    for r in rows:
        if r.get("effective_unit_type") in UNUSABLE_TYPES or not str(r.get("duplicate_status", "PRIMARY")).startswith("PRIMARY"):
            continue
        seen[(typed_identity_key(r["effective_unit_type"], r), r["assessment_year"], r["source_doc_id"])].append(r["record_id"])
    return [(k, v) for k, v in seen.items() if len(v) > 1]


def training_unit_type_problems(rows: list[dict]) -> list[str]:
    """A training set must use one usable unit type; quarantined/unresolved rows and mixtures are refused."""
    p = [f"{r['record_id']}: unit type {r.get('effective_unit_type')!r} not usable for training"
         for r in rows if r.get("effective_unit_type") in UNUSABLE_TYPES]
    try:
        assert_same_unit_type([r.get("effective_unit_type") for r in rows])
    except ValueError as e:
        p.append(str(e))
    return p


M8_FILES = {"unit_level_features": "data/processed/ml_features/real/unit_level_features.csv",
            "district_approximate_features": "data/processed/ml_features/real/district_approximate_features.csv",
            "training_examples": "data/processed/ml_features/real/training_examples.csv",
            "training_eligibility": "data/processed/ml_features/real/training_eligibility.csv",
            "label_environment_linkage": "data/processed/ml_features/real/label_environment_linkage.csv"}
M7_FILES = {"label_geography_crosswalk": "data/processed/geography/nationwide/label_geography_crosswalk.csv",
            "assessment_unit_mapping_readiness": "data/processed/geography/mapping_readiness/assessment_unit_mapping_readiness.csv"}


def impact(root: Path, identity_rows: list[dict], overlay: list[dict]) -> dict:
    """Counts only; every file is read in a streaming, column-filtered way and never modified."""
    ids = {o["record_id"] for o in overlay}
    status = {o["record_id"]: o["evidence_status"] for o in overlay}
    units = {(o["state"], unit_base(o["unit_name_as_published"])) for o in overlay}
    out: dict = {"m6_label_records": len(ids),
                 "m6_label_records_primary": sum(1 for r in identity_rows if r["record_id"] in ids),
                 "distinct_units": len(units),
                 "evidence_status_records": dict(Counter(o["evidence_status"] for o in overlay)),
                 "m7_crosswalk_rows_typed_block": sum(1 for o in overlay if o["original_m7_unit_type"] == "BLOCK"),
                 "m7_crosswalk_rows_by_status": dict(Counter(o["evidence_status"] for o in overlay
                                                             if o["in_m7_crosswalk"] == "YES"))}
    out["m7_mapping_readiness_rows"] = len(read_csv(root / M7_FILES["assessment_unit_mapping_readiness"], ("label_record_id",),
                                                    lambda r: r["label_record_id"] in ids))
    out["m7_identity_registry_units_named_urban_four_states"] = len(read_csv(
        root / "data/processed/geography/nationwide/assessment_unit_identity_registry.csv", ("unit_ref_id",),
        lambda r: r["state"] in ("Madhya Pradesh", "Rajasthan", "Odisha", "Tamil Nadu")
        and URBAN_NAME.search(r["names_as_published"])))
    out["m7_crosswalk_urban_named_rows_all_states"] = len(read_csv(
        root / M7_FILES["label_geography_crosswalk"], ("record_id",), lambda r: URBAN_NAME.search(r["unit_name_as_published"])))
    m8 = {}
    for name, rel in M8_FILES.items():
        p = root / rel
        if not p.is_file():
            m8[name] = "FILE_ABSENT"
            continue
        keep = ("record_id", "official_category") + (("tier",) if name in ("training_examples",) else ())
        if name == "training_eligibility":
            keep = ("record_id", "official_category", "tier", "exclusion_reason")
        rows = read_csv(p, keep)
        hit = [r for r in rows if r["record_id"] in ids]
        entry = {"rows_total": len(rows), "rows_affected": len(hit),
                 "affected_by_status": dict(Counter(status[r["record_id"]] for r in hit))}
        if name == "training_examples":
            for tier in sorted({r.get("tier", "") for r in rows}):
                allr = [r["official_category"] for r in rows if r.get("tier", "") == tier]
                rest = [r["official_category"] for r in rows if r.get("tier", "") == tier and r["record_id"] not in ids]
                entry[f"class_distribution_tier_{tier}"] = {"with_urban": dict(Counter(allr)),
                                                            "urban_separated": dict(Counter(rest))}
        if name == "training_eligibility":
            entry["affected_by_tier_or_exclusion"] = dict(Counter(f"{r['tier']}|{r['exclusion_reason'][:40]}" for r in hit))
        m8[name] = entry
    out["m8"] = m8
    # ambiguity and possible identity confusion
    out["affected_identity_status"] = dict(Counter(o["original_identity_status"] for o in overlay))
    out["affected_with_lgd_link"] = sum(1 for o in overlay if o["original_official_unit_id"])
    names = defaultdict(set)
    for r in identity_rows:
        if not URBAN_NAME.search(r["unit_name_as_published"]):
            names[(r["state"], r["assessment_year"], letters(r["district_as_published"]))].add(letters(r["unit_name_as_published"]))
    sib = [o for o in overlay if unit_base(o["unit_name_as_published"]) in
           names.get((o["state"], o["assessment_year"], letters(o["district_as_published"])), set())]
    out["same_name_non_urban_unit_in_same_district_year"] = len(sib)
    out["same_name_examples"] = sorted({f"{o['state']} {o['assessment_year']} {o['district_as_published']}: "
                                        f"{o['unit_name_as_published']} vs block named {unit_base(o['unit_name_as_published'])}"
                                        for o in sib})[:20]
    return out


OVERLAY_FIELDS = ["overlay_id", "rule_version", "record_id", "state", "assessment_year", "source_doc_id",
                  "source_page_or_table", "district_as_published", "district_lgd_code", "unit_name_as_published",
                  "in_m7_crosswalk", "original_m7_unit_type", "original_unit_type_printed", "original_official_unit_id",
                  "original_official_unit_id_type", "original_identity_status", "evidence_status", "proposed_unit_type",
                  "proposed_identity_key", "evidence_own_document", "evidence_same_year",
                  "evidence_other_years_or_counts", "conflicting_evidence", "official_unit_id_assigned",
                  "independently_confirmed", "application_status"]
EVIDENCE_FIELDS = ["id", "doc", "page", "year", "state", "kind", "quote", "quote_found_in_text", "units"]
