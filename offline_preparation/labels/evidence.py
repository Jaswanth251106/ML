"""Evidence ladder and record validators for official groundwater assessment (GEC) labels.

Ladder (a record sits at the highest rung whose evidence it has; no rung is implied by a lower one):
  TRANSCRIBED -> STRUCTURALLY_PARSED -> SOURCE_CHECKED -> INDEPENDENTLY_VERIFIED -> APPROVED_FOR_TRAINING
Only the last two need evidence recorded by a separate reviewer / the operator; this module never grants them.

The GEC-2015 thresholds are used ONLY to test a printed stage against a printed category (consistency of a source
record). They are never used to create a label.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

LADDER = ("TRANSCRIBED", "STRUCTURALLY_PARSED", "SOURCE_CHECKED", "INDEPENDENTLY_VERIFIED", "APPROVED_FOR_TRAINING")
FOUR_CLASSES = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
EXCEPTIONAL = ("Saline", "Unassessed", "Not Assessed", "Hilly", "No Data")      # kept apart, never forced to a class
REQUIRED = ("state", "district", "assessment_unit_name", "assessment_year", "official_category",
            "source_doc_id", "source_page_or_table", "source_sha256")
TRANSCRIPTION_METHODS = ("TEXT_LAYER", "OCR", "MANUAL", "UNKNOWN")
_SUSPECT_NUMBER = re.compile(r"[OolI|SBZ]")          # letters that OCR confuses with digits 0/1/5/8/2
STAGE_TOLERANCE_PCT = 0.75                           # printed stage vs extraction/extractable*100 (rounding slack)


def gec_class(stage_pct: float) -> str:
    if stage_pct <= 70.0:
        return "Safe"
    if stage_pct <= 90.0:
        return "Semi-Critical"
    return "Critical" if stage_pct <= 100.0 else "Over-Exploited"


def _num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class Finding:
    record_id: str
    code: str
    severity: str          # ERROR (record unusable until resolved) or REVIEW (needs a human)
    detail: str


def validate_record(r: dict) -> list[Finding]:
    rid = r.get("record_id") or "(no id)"
    out: list[Finding] = []
    add = lambda code, sev, d: out.append(Finding(rid, code, sev, d))          # noqa: E731
    for f in REQUIRED:
        if not str(r.get(f) or "").strip():
            add("MISSING_FIELD", "ERROR", f)
    year = str(r.get("assessment_year") or "")
    if year and not re.fullmatch(r"20\d\d", year):
        add("BAD_ASSESSMENT_YEAR", "ERROR", year)
    cat = str(r.get("official_category") or "").strip()
    if cat and cat not in FOUR_CLASSES + EXCEPTIONAL:
        add("INVALID_CLASS_NAME", "ERROR", cat)
    if not str(r.get("assessment_unit_type") or "").strip():
        add("UNIT_TYPE_NOT_STATED", "REVIEW", "assessment_unit_type empty: unit identity is ambiguous")
    if not str(r.get("assessment_unit_id") or "").strip():
        add("NO_OFFICIAL_UNIT_ID", "REVIEW", "no official identifier; identity rests on state/district/name")
    method = str(r.get("extraction_method") or "").upper()
    if "OCR" in method:
        add("OCR_SOURCED", "REVIEW", "numbers came from OCR: check digits against the page image")
    stage_raw = r.get("stage_of_extraction_pct", r.get("extraction_stage_percent"))
    stage = _num(stage_raw)
    if str(stage_raw or "").strip() and stage is None:
        add("STAGE_NOT_NUMERIC", "ERROR", str(stage_raw))
    for f in ("stage_of_extraction_pct", "annual_extractable_resource", "annual_groundwater_extraction"):
        raw = str(r.get(f) or "")
        if raw and _SUSPECT_NUMBER.search(raw):
            add("OCR_DIGIT_SUSPECT", "REVIEW", f"{f}={raw!r} contains a letter often confused with a digit")
    if stage is not None and not 0 <= stage < 1000:
        add("STAGE_IMPLAUSIBLE", "ERROR", str(stage))
    if stage is not None and cat in FOUR_CLASSES and gec_class(stage) != cat:
        add("STAGE_CATEGORY_INCONSISTENT", "REVIEW", f"printed stage {stage} implies {gec_class(stage)}, printed {cat}")
    ext, avail = _num(r.get("annual_groundwater_extraction")), _num(r.get("annual_extractable_resource"))
    if stage is not None and ext is not None and avail and avail > 0:
        calc = 100.0 * ext / avail
        if abs(calc - stage) > max(STAGE_TOLERANCE_PCT, 0.02 * stage):
            add("STAGE_ARITHMETIC_MISMATCH", "REVIEW",
                f"extraction/extractable gives {calc:.2f}% but {stage} is printed (transcription error or source error)")
    return out


def identity_key(r: dict) -> tuple:
    return tuple(str(r.get(k) or "").strip().casefold() for k in
                 ("state", "district", "assessment_unit_name", "assessment_unit_type", "assessment_year"))


def duplicates_and_conflicts(records: list[dict]) -> list[Finding]:
    """Same identity key in several records: identical category = duplicate, different = conflict. Never resolved here."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        groups[identity_key(r)].append(r)
    out: list[Finding] = []
    for key, rs in groups.items():
        if len(rs) < 2:
            continue
        cats = {str(r.get("official_category")) for r in rs}
        ids = ", ".join(str(r.get("record_id")) for r in rs)
        code = "CONFLICTING_CATEGORIES" if len(cats) > 1 else "DUPLICATE_RECORD"
        for r in rs:
            out.append(Finding(str(r.get("record_id")), code, "REVIEW", f"{key} appears in: {ids}; categories {sorted(cats)}"))
    return out


def district_spelling_variants(records: list[dict]) -> list[Finding]:
    """One state, several spellings that collapse to the same letters-only key (reported, never merged)."""
    seen: dict[tuple, set] = defaultdict(set)
    for r in records:
        d = str(r.get("district") or "")
        seen[(str(r.get("state") or "").casefold(), re.sub(r"[^a-z]", "", d.casefold()))].add(d)
    return [Finding("(district)", "DISTRICT_SPELLING_VARIANTS", "REVIEW", f"{key[0]}: {sorted(v)}")
            for key, v in seen.items() if len(v) > 1]


def rung(r: dict, findings: list[Finding], source_checked_ids: set[str] = frozenset(),
         independent_ids: set[str] = frozenset(), approved_ids: set[str] = frozenset()) -> str:
    """Highest ladder rung supported by evidence. The three id sets come from outside this module (a source-row check
    against the document, a separate reviewer, the operator); a rung is never inferred from clean validators."""
    rid = str(r.get("record_id"))
    mine = [f for f in findings if f.record_id == rid]
    if any(f.severity == "ERROR" for f in mine) or str(r.get("extraction_status") or "").upper() != "EXTRACTED":
        return "TRANSCRIBED"
    if rid not in source_checked_ids or any(f.severity == "REVIEW" and f.code not in ("UNIT_TYPE_NOT_STATED", "NO_OFFICIAL_UNIT_ID") for f in mine):
        return "STRUCTURALLY_PARSED"
    if rid not in independent_ids:
        return "SOURCE_CHECKED"
    return "APPROVED_FOR_TRAINING" if rid in approved_ids else "INDEPENDENTLY_VERIFIED"


def split_exceptional(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """(four-class records, exceptional/other records). Exceptional categories are preserved, not dropped."""
    four = [r for r in records if r.get("official_category") in FOUR_CLASSES]
    return four, [r for r in records if r.get("official_category") not in FOUR_CLASSES]
