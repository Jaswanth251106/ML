"""Task 3: source-evidence review of conflicting official labels. Published values and categories are never changed.

Official GEC category boundaries (stage of extraction, %): Safe <= 70; Semi-Critical > 70 and <= 90;
Critical > 90 and <= 100; Over-Exploited > 100. They are used only to TEST a printed category against printed numbers.

Recomputation uses interval arithmetic: a printed figure with d decimals stands for a value within +/- 0.5*10^-d, so the
stage extraction/extractable*100 is known only to lie in [lo, hi]. A printed category is "consistent after recomputation"
only if the whole interval lies inside that category.

Verdicts (none of them edits a label):
  CONSISTENT_AFTER_RECOMPUTATION   printed stage is a rounded value; the recomputed interval lies in the printed class
  PRINTED_STAGE_CONTRADICTS_PRINTED_CATEGORY   the record's own stage (arithmetically sound) implies another class
  EVIDENCE_FAVOURS:<class>         every stage-bearing record of the group implies <class> and a source prints <class>
  CATEGORY_UNAFFECTED              an arithmetic mismatch that does not change the class either way
  UNRESOLVED                       evidence does not decide; operator review
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from offline_preparation.labels.evidence import FOUR_CLASSES, gec_class, identity_key

from .common import decimals, letters, num

BOUNDS = (70.0, 90.0, 100.0)
NEAR = 0.5                    # threshold proximity window (percentage points) for the rounding review
ARITH_TOL = 0.75              # same tolerance as offline_preparation STAGE_TOLERANCE_PCT


def class_interval(lo: float, hi: float) -> set[str]:
    """All classes an interval of stages can fall in (classes are ordered by stage; boundaries belong to the lower
    class, e.g. exactly 70.0 is Safe)."""
    a, b = FOUR_CLASSES.index(gec_class(lo)), FOUR_CLASSES.index(gec_class(hi))
    return set(FOUR_CLASSES[a:b + 1])


def recompute(r: dict) -> dict | None:
    """Stage interval from printed extraction and extractable resource; None if either is missing."""
    e_s, x_s = r.get("annual_groundwater_extraction", ""), r.get("annual_extractable_resource", "")
    e, x = num(e_s), num(x_s)
    if e is None or x is None or x <= 0:
        return None
    he, hx = 0.5 * 10 ** -(decimals(e_s) or 0), 0.5 * 10 ** -(decimals(x_s) or 0)
    lo, hi = max(e - he, 0) / (x + hx) * 100, (e + he) / max(x - hx, 1e-9) * 100
    return {"stage_point": round(e / x * 100, 4), "stage_lo": round(lo, 4), "stage_hi": round(hi, 4),
            "classes": sorted(class_interval(lo, hi), key=FOUR_CLASSES.index)}


def _base(r: dict) -> dict:
    return {"record_id": r["record_id"], "state": r["state"], "assessment_year": r["assessment_year"],
            "district_as_published": r["district"], "unit_name_as_published": r["assessment_unit_name"],
            "source_doc_id": r["source_doc_id"], "source_page_or_table": r["source_page_or_table"],
            "source_url": r.get("source_url", ""), "category_printed": r["category_original"],
            "official_category": r["official_category"], "stage_printed": r["stage_of_extraction_pct"],
            "extraction_printed": r["annual_groundwater_extraction"],
            "extractable_printed": r["annual_extractable_resource"],
            "printed_row_text": re.sub(r"\s+", " ", r.get("original_record", "")).strip()[:300],
            "m6_flags": r.get("flags", ""), "duplicate_status": r.get("duplicate_status", "")}


def stage_category_items(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        s, cat = num(r["stage_of_extraction_pct"]), r["official_category"]
        if s is None or cat not in FOUR_CLASSES or gec_class(s) == cat:
            continue
        rc = recompute(r)
        row = _base(r) | {"item": "STAGE_CATEGORY_MISMATCH", "stage_implied_class": gec_class(s)}
        if rc:
            row |= {"recomputed_stage": rc["stage_point"], "recomputed_interval": f"{rc['stage_lo']}-{rc['stage_hi']}",
                    "recomputed_classes": "/".join(rc["classes"])}
            if rc["classes"] == [cat]:
                row["verdict"] = "CONSISTENT_AFTER_RECOMPUTATION"
                row["evidence"] = (f"printed stage {r['stage_of_extraction_pct']} is rounded; extraction/extractable "
                                   f"lies in {rc['stage_lo']}-{rc['stage_hi']}%, wholly inside {cat}")
            elif cat not in rc["classes"]:
                row["verdict"] = "PRINTED_STAGE_CONTRADICTS_PRINTED_CATEGORY"
                row["evidence"] = (f"recomputed {rc['stage_point']}% agrees with printed stage; implies "
                                   f"{'/'.join(rc['classes'])}, not printed '{r['category_original']}'")
            else:
                row["verdict"] = "UNRESOLVED"
                row["evidence"] = f"recomputed interval spans {'/'.join(rc['classes'])}"
        else:
            row |= {"verdict": "UNRESOLVED", "evidence": "extraction or extractable resource not printed; no recomputation"}
        out.append(row)
    return out


def arithmetic_items(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        s, rc = num(r["stage_of_extraction_pct"]), recompute(r)
        if s is None or rc is None or rc["stage_lo"] - ARITH_TOL <= s <= rc["stage_hi"] + ARITH_TOL:
            continue
        same = gec_class(s) == gec_class(rc["stage_point"]) and len(rc["classes"]) == 1
        out.append(_base(r) | {
            "item": "STAGE_ARITHMETIC_MISMATCH", "stage_implied_class": gec_class(s),
            "recomputed_stage": rc["stage_point"], "recomputed_interval": f"{rc['stage_lo']}-{rc['stage_hi']}",
            "recomputed_classes": "/".join(rc["classes"]),
            "verdict": "CATEGORY_UNAFFECTED" if same and gec_class(s) == r["official_category"] else "UNRESOLVED",
            "evidence": (f"printed {s}% vs recomputed {rc['stage_point']}%: "
                         + (f"both imply {gec_class(s)}, the printed category; the label does not depend on which "
                            "figure is right (transcription or source error, kept as printed)" if same else
                            "the two figures imply different classes"))})
    return out


def _group_verdict(rs: list[dict]) -> tuple[str, str]:
    printed = {r["official_category"] for r in rs if r["official_category"] in FOUR_CLASSES}
    implied = []
    for r in rs:
        rc = recompute(r)
        if rc and len(rc["classes"]) == 1:
            implied.append((r["record_id"], rc["classes"][0]))
        elif num(r["stage_of_extraction_pct"]) is not None:
            implied.append((r["record_id"], gec_class(num(r["stage_of_extraction_pct"]))))
    classes = {c for _, c in implied}
    if len(classes) == 1 and next(iter(classes)) in printed:
        c = next(iter(classes))
        return f"EVIDENCE_FAVOURS:{c}", (f"all {len(implied)} stage-bearing record(s) imply {c} "
                                         f"({', '.join(i for i, _ in implied)}); {c} is printed by "
                                         f"{', '.join(r['record_id'] for r in rs if r['official_category'] == c)}")
    return "UNRESOLVED", f"stage-implied classes {sorted(classes) or 'none'}; printed {sorted(printed)}"


def conflict_groups(records: list[dict], key=identity_key) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        groups[key(r)].append(r)
    out = []
    for k, rs in groups.items():
        cats = {r["official_category"] for r in rs}
        if len(rs) < 2 or len(cats) < 2:
            continue
        verdict, ev = _group_verdict(rs)
        gid = "CG-" + "|".join(str(x) for x in k)
        for r in rs:
            rc = recompute(r)
            out.append(_base(r) | {
                "item": "CONFLICTING_CATEGORIES", "group_id": gid, "group_records": len(rs),
                "group_categories": "/".join(sorted(cats)),
                "stage_implied_class": gec_class(num(r["stage_of_extraction_pct"]))
                if num(r["stage_of_extraction_pct"]) is not None else "",
                "recomputed_stage": rc["stage_point"] if rc else "",
                "recomputed_classes": "/".join(rc["classes"]) if rc else "",
                "verdict": verdict, "evidence": ev})
    return out


def letters_key(r: dict) -> tuple:
    """Wider key than identity_key: letters only, unit type ignored (a national-list row has no printed type)."""
    return (letters(r["state"]), r["assessment_year"], letters(r["district"]), letters(r["assessment_unit_name"]))


def typed_letters_key(type_by_record: dict[str, str]):
    """letters_key plus the evidence-resolved unit type: a firka and a taluk that share a name are different units
    (Tamil Nadu state reports vs CGWB 2023-2025 lists) and must never be compared as one unit."""
    def key(r: dict) -> tuple:
        return letters_key(r) + (type_by_record.get(r["record_id"], "UNTYPED"),)
    return key


def cross_source_comparison(records: list[dict], state: str, year: str, doc_a: str, doc_b: str) -> dict:
    a = defaultdict(list)
    b = defaultdict(list)
    for r in records:
        if r["state"] == state and r["assessment_year"] == year:
            if r["source_doc_id"] == doc_a:
                a[letters_key(r)].append(r)
            elif r["source_doc_id"] == doc_b:
                b[letters_key(r)].append(r)
    both = set(a) & set(b)
    agree = sum(1 for k in both if {x["official_category"] for x in a[k]} == {x["official_category"] for x in b[k]})
    return {"state": state, "year": year, "source_a": doc_a, "source_b": doc_b, "units_a": len(a), "units_b": len(b),
            "matched_by_letters_key": len(both), "same_category": agree, "different_category": len(both) - agree,
            "only_in_a": len(set(a) - set(b)), "only_in_b": len(set(b) - set(a))}


def threshold_items(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        s = num(r["stage_of_extraction_pct"])
        if s is None or r["official_category"] not in FOUR_CLASSES:
            continue
        near = [b for b in BOUNDS if abs(s - b) <= NEAR]
        if not near:
            continue
        rc = recompute(r)
        if rc is None:
            verdict, ev = "NO_RECOMPUTATION", "extraction or extractable resource not printed"
        elif rc["classes"] == [r["official_category"]]:
            verdict, ev = "PRINTED_CATEGORY_CONFIRMED", f"interval {rc['stage_lo']}-{rc['stage_hi']} inside {r['official_category']}"
        elif r["official_category"] in rc["classes"]:
            verdict, ev = "ROUNDING_AMBIGUOUS", (f"interval {rc['stage_lo']}-{rc['stage_hi']} straddles a boundary; "
                                                 "printed category kept, cannot be confirmed from printed figures")
        else:
            verdict, ev = "PRINTED_CATEGORY_NOT_SUPPORTED", f"interval {rc['stage_lo']}-{rc['stage_hi']} implies {'/'.join(rc['classes'])}"
        out.append(_base(r) | {"item": "NEAR_THRESHOLD", "nearest_boundary": near[0],
                               "stage_implied_class": gec_class(s),
                               "recomputed_stage": rc["stage_point"] if rc else "",
                               "recomputed_interval": f"{rc['stage_lo']}-{rc['stage_hi']}" if rc else "",
                               "recomputed_classes": "/".join(rc["classes"]) if rc else "",
                               "verdict": verdict, "evidence": ev})
    return out


def district_variants(records: list[dict], lgd_by_record: dict[str, str]) -> list[dict]:
    seen: dict[tuple, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    count: dict[tuple, Counter] = defaultdict(Counter)
    docs: dict[tuple, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for r in records:
        k = (r["state"], letters(r["district"]))
        seen[k][r["district"]].add(lgd_by_record.get(r["record_id"], ""))
        count[k][r["district"]] += 1
        docs[k][r["district"]].add(r["source_doc_id"])
    out = []
    for (st, lk), variants in sorted(seen.items()):
        if len(variants) < 2:
            continue
        codes = {c for v in variants.values() for c in v if c}
        case_only = len({v.casefold() for v in variants}) == 1
        if len(codes) == 1:
            verdict = "SAME_LGD_DISTRICT_VERIFIED"
            ev = f"every spelling resolves to LGD district {next(iter(codes))} (M7)"
        elif not codes:
            verdict, ev = "SPELLING_ONLY_NO_LGD_CODE", "variants differ only in case/spacing/punctuation; no LGD code"
        else:
            verdict, ev = "DIFFERENT_LGD_CODES_REVIEW", f"spellings resolve to several LGD codes {sorted(codes)}"
        out.append({"state": st, "letters_key": lk, "variants": " | ".join(sorted(variants)),
                    "records_per_variant": " | ".join(f"{v}:{count[(st, lk)][v]}" for v in sorted(variants)),
                    "documents_per_variant": " | ".join(f"{v}:{'+'.join(sorted(docs[(st, lk)][v]))}"
                                                        for v in sorted(variants)),
                    "difference": "CASE_ONLY" if case_only else "CASE_SPACING_OR_PUNCTUATION",
                    "lgd_codes": ";".join(sorted(codes)), "verdict": verdict, "evidence": ev})
    return out


REVIEW_FIELDS = ["item", "group_id", "verdict", "evidence", "record_id", "state", "assessment_year",
                 "district_as_published", "unit_name_as_published", "source_doc_id", "source_page_or_table",
                 "category_printed", "official_category", "stage_printed", "stage_implied_class",
                 "extraction_printed", "extractable_printed", "recomputed_stage", "recomputed_interval",
                 "recomputed_classes", "nearest_boundary", "group_records", "group_categories",
                 "printed_row_text", "m6_flags", "duplicate_status", "source_url"]
VARIANT_FIELDS = ["state", "letters_key", "variants", "difference", "lgd_codes", "verdict", "evidence",
                  "records_per_variant", "documents_per_variant"]
