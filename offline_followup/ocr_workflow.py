"""Task B: targeted OCR workflow (design + tested parsing/comparison logic). Nothing here runs OCR by itself.

Stages: select scanned pages -> render (pdftoppm) -> OCR (Tesseract TSV, word confidences) -> line assembly ->
candidate assessment rows -> comparison with existing M6 labels -> review queue. OCR candidates are never labels:
review_status is always OCR_CANDIDATE_PENDING_MANUAL_VERIFICATION and extraction_method starts with "OCR".
`run_ocr.py` (the executor) refuses to start without config/ocr_approval.json, the tools, and RAM headroom.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

from offline_preparation.labels.evidence import gec_class

from .common import INPUTS, ROOT, letters, num, read_csv
from .ocr_plan import ranges

LOW_CONFIDENCE = 80.0                    # Tesseract word confidence (0-100) below which a value is flagged
CONFUSABLE = re.compile(r"[OoIlSBZ|]")    # letters OCR confuses with 0 1 5 8 2 inside numbers
CATEGORY_TOKENS = {
    "safe": "Safe", "semi-critical": "Semi-Critical", "semicritical": "Semi-Critical", "semi_critical": "Semi-Critical",
    "sc": "Semi-Critical", "critical": "Critical", "over-exploited": "Over-Exploited", "overexploited": "Over-Exploited",
    "over_exploited": "Over-Exploited", "oe": "Over-Exploited", "saline": "Saline",
}
REVIEW_STATUS = "OCR_CANDIDATE_PENDING_MANUAL_VERIFICATION"


# ---------------------------------------------------------------- inventory enrichment (metadata only)
def record_pages_by_doc(root: Path = ROOT, doc_ids: set[str] | None = None) -> dict[str, list[int]]:
    """Pages from which text-layer records were already extracted (nationwide raw extraction), per document."""
    out: dict[str, set] = defaultdict(set)
    for r in read_csv(root / INPUTS["raw_extracted_labels"], ("source_document_id", "source_page"),
                      (lambda r: r["source_document_id"] in doc_ids) if doc_ids else None):
        try:
            out[r["source_document_id"]].add(int(r["source_page"]))
        except ValueError:
            pass
    return {k: sorted(v) for k, v in out.items()}


def likely_table_pages(scanned: list[int], record_pages: list[int], margin: int = 3) -> list[int]:
    """Scanned pages inside or next to the span of pages that already yielded table rows. Anything else is UNKNOWN
    content: it is not assumed to hold labels."""
    if not record_pages:
        return []
    lo, hi = min(record_pages) - margin, max(record_pages) + margin
    return [p for p in scanned if lo <= p <= hi]


def enrich_manifest(plan_rows: list[dict], record_pages: dict[str, list[int]], state_year: dict[tuple, dict],
                    extracted_by_doc: Counter) -> list[dict]:
    out = []
    for r in plan_rows:
        scanned = _expand(r["page_ranges_needing_ocr"])
        rp = record_pages.get(r["doc_id"], [])
        lt = likely_table_pages(scanned, rp)
        sy = state_year.get((r["coverage"], r["assessment_year"]), {})
        expected = int(sy.get("national_list_rows") or 0) if sy else 0
        got = extracted_by_doc.get(r["doc_id"], 0)
        state_doc = r["kind"] in ("state_report", "state_summary", "state_leaflet")
        missing = max(expected - got, 0) if (state_doc and expected) else ""
        out.append(dict(r, records_extracted_from_text_layer=got, record_pages=ranges(rp),
                        scanned_pages_adjacent_to_table_pages=len(lt), scanned_table_page_ranges=ranges(lt),
                        expected_units_from_national_list=expected or "", potentially_missing_records=missing,
                        missing_records_meaning="national-list units of this state-year with no record from this "
                        "state document (their category exists in the national list; the state table's stage and "
                        "resource figures are what is missing)" if missing not in ("", 0) else "",
                        content_of_other_scanned_pages="UNKNOWN (not assumed to contain labels)"))
    return out


def _expand(rng: str) -> list[int]:
    out = []
    for part in filter(None, (rng or "").split(",")):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def ocr_priority(row: dict, pilot_states=("Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu")) -> tuple:
    """Sort key: demonstrated gap first (missing records, scanned table pages, no unit table), then source importance,
    then pilot states, then fewer pages (cheaper evidence first)."""
    gap = 0 if (row.get("potentially_missing_records") not in ("", 0, "0")) else 1
    table = 0 if int(row.get("scanned_pages_adjacent_to_table_pages") or 0) else 1
    no_table = 0 if row["extraction_status"] in ("NO_UNIT_TABLE_FOUND", "NO_TEXT_LAYER", "NO_UNIT_TABLE_EXTRACTED",
                                                 "SUMMARY_ONLY") else 1
    importance = {"national_appendices": 0, "state_report": 1, "national_report": 2, "state_summary": 3,
                  "state_leaflet": 4, "methodology": 9}.get(row["kind"], 5)
    pilot = 0 if row["coverage"] in pilot_states else 1
    return (min(gap, table) if row["kind"] != "methodology" else 2, no_table, importance, pilot,
            int(row["pages_needing_ocr"] or 0), row["doc_id"])


# ---------------------------------------------------------------- commands (built, never executed here)
def render_command(pdftoppm: str, pdf: Path, page: int, out_prefix: Path, dpi: int = 300) -> list[str]:
    return [pdftoppm, "-f", str(page), "-l", str(page), "-r", str(dpi), "-gray", "-png", str(pdf), str(out_prefix)]


def ocr_command(tesseract: str, image: Path, out_base: Path, lang: str = "eng", psm: int = 6) -> list[str]:
    """psm 6 = a single uniform block of text (table pages); TSV keeps per-word confidence and position."""
    return [tesseract, str(image), str(out_base), "-l", lang, "--psm", str(psm), "tsv"]


# ---------------------------------------------------------------- parsing
def parse_tsv(tsv: str) -> list[dict]:
    """Tesseract TSV -> lines with text, word confidences and bounding box (level 5 rows are words)."""
    lines: dict[tuple, dict] = {}
    rows = tsv.splitlines()
    if not rows:
        return []
    head = rows[0].split("\t")
    for raw in rows[1:]:
        f = raw.split("\t")
        if len(f) < len(head):
            continue
        r = dict(zip(head, f))
        if r.get("level") != "5" or not r.get("text", "").strip():
            continue
        k = (int(r["page_num"]), int(r["block_num"]), int(r["par_num"]), int(r["line_num"]))
        L = lines.setdefault(k, {"words": [], "confs": [], "left": int(r["left"]), "top": int(r["top"])})
        L["words"].append(r["text"])
        L["confs"].append(float(r["conf"]))
    out = []
    for i, (k, L) in enumerate(sorted(lines.items(), key=lambda kv: (kv[1]["top"], kv[1]["left"]))):
        out.append({"line_no": i + 1, "text": " ".join(L["words"]), "words": L["words"], "confs": L["confs"],
                    "mean_conf": round(sum(L["confs"]) / len(L["confs"]), 1), "min_conf": min(L["confs"])})
    return out


_NUM = re.compile(r"^[0-9OoIlSBZ|][0-9OoIlSBZ|.,]*$")


def extract_candidates(lines: list[dict], doc: dict, page: int, engine: str = "tesseract", engine_version: str = "") -> list[dict]:
    """Rows that end in a category token after at least one number: [district] unit ... stage category.
    District is taken from the doc context column when the row has two leading words; uncertain parts are flagged."""
    out = []
    for L in lines:
        words, confs = L["words"], L["confs"]
        if len(words) < 3:
            continue
        cat_tok = words[-1].strip(".,;:").casefold()
        cat = CATEGORY_TOKENS.get(cat_tok)
        if not cat:
            if len(words) >= 2 and f"{words[-2]}-{words[-1]}".casefold().strip(".,") in CATEGORY_TOKENS:
                cat, words, confs = CATEGORY_TOKENS[f"{words[-2]}-{words[-1]}".casefold().strip(".,")], words[:-1], confs[:-1]
            else:
                continue
        body, bconf = words[:-1], confs[:-1]
        nums = [(i, w) for i, w in enumerate(body) if _NUM.match(w) and any(ch.isdigit() for ch in w)]
        if not nums:
            continue
        si, stage_raw = nums[-1]
        first_num = nums[0][0]
        name_words = [w for w in body[:first_num] if not w.isdigit()]
        if not name_words:
            continue
        flags = []
        if CONFUSABLE.search(stage_raw):
            flags.append("CONFUSABLE_CHARACTERS_IN_STAGE")
        stage = num(stage_raw.translate(str.maketrans("OoIlSBZ|", "00115820")))
        if stage is None:
            flags.append("STAGE_NOT_NUMERIC")
        if bconf[si] < LOW_CONFIDENCE:
            flags.append(f"LOW_CONFIDENCE_STAGE({bconf[si]:.0f})")
        if min(confs[-1:] or [100]) < LOW_CONFIDENCE:
            flags.append("LOW_CONFIDENCE_CATEGORY")
        if stage is not None and cat in ("Safe", "Semi-Critical", "Critical", "Over-Exploited") and gec_class(stage) != cat:
            flags.append(f"STAGE_IMPLIES_{gec_class(stage).upper()}")
        district = name_words[0] if len(name_words) >= 2 else doc.get("district_context", "")
        unit = " ".join(name_words[1:]) if len(name_words) >= 2 else name_words[0]
        out.append({
            "candidate_id": f"OCR:{doc['doc_id']}:p{page}:l{L['line_no']}", "doc_id": doc["doc_id"], "page": page,
            "line_no": L["line_no"], "source_sha256": doc.get("sha256", ""), "state": doc.get("coverage", ""),
            "assessment_year": doc.get("assessment_year", ""), "district_ocr": district, "unit_name_ocr": unit,
            "category_ocr": cat, "category_token": words[-1], "stage_ocr": stage if stage is not None else "",
            "stage_token": stage_raw, "mean_conf": L["mean_conf"], "min_conf": L["min_conf"],
            "ocr_line_text": L["text"], "extraction_method": f"OCR:{engine} {engine_version}".strip(),
            "flags": ";".join(flags), "review_status": REVIEW_STATUS, "approved_label": "NO"})
    return out


# ---------------------------------------------------------------- comparison with existing labels
def candidate_key(state: str, year: str, district: str, unit: str) -> tuple:
    return (letters(state), str(year), letters(district), letters(unit))


def compare_with_labels(candidates: list[dict], labels: list[dict]) -> list[dict]:
    """Classify each candidate; a candidate equal to an existing label is rejected (never inserted twice)."""
    existing: dict[tuple, list[dict]] = defaultdict(list)
    for r in labels:
        existing[candidate_key(r["state"], r["assessment_year"], r["district"], r["assessment_unit_name"])].append(r)
    seen: dict[tuple, str] = {}
    out = []
    for c in candidates:
        k = candidate_key(c["state"], c["assessment_year"], c["district_ocr"], c["unit_name_ocr"])
        ex = existing.get(k, [])
        if k in seen:
            status, ref = "DUPLICATE_WITHIN_OCR_REJECTED", seen[k]
        elif ex and any(e["official_category"] == c["category_ocr"] for e in ex):
            status, ref = "MATCHES_EXISTING_LABEL_REJECTED", ";".join(e["record_id"] for e in ex)
        elif ex:
            status, ref = "CONFLICTS_WITH_EXISTING_LABEL_REVIEW", ";".join(
                f"{e['record_id']}={e['official_category']}" for e in ex)
        else:
            status, ref = "NEW_CANDIDATE_REVIEW", ""
        seen.setdefault(k, c["candidate_id"])
        out.append(dict(c, comparison=status, comparison_reference=ref,
                        insertable_after_review="NO" if status.endswith("REJECTED") else "ONLY_AFTER_MANUAL_VERIFICATION"))
    return out


TOOLS_ASSESSMENT = [
    {"tool": "Tesseract 5.x (UB Mannheim Windows build) + pdftoppm (xpdf-tools 4.x)", "recommendation": "RECOMMENDED",
     "dependencies": "two standalone executables + eng.traineddata; no Python packages", "install_size": "~70-100 MB",
     "ram": "~250-450 MB per page (one worker)", "speed": "~4-15 s/page at 300 dpi", "tables": "fair: TSV word boxes "
     "and confidences let rows be reassembled; columns need checking", "cpu": "any x64; no GPU",
     "compatibility": "called via subprocess; does not touch .venv", "maintenance": "mature, widely used, offline"},
    {"tool": "OCRmyPDF (adds a text layer, then the existing pdftotext -table parsers can be reused)",
     "recommendation": "ALTERNATIVE (more dependencies)", "dependencies": "Python package + Tesseract + Ghostscript "
     "(+ pikepdf, pdfminer); Ghostscript installer writes outside the project", "install_size": "~150-250 MB",
     "ram": "~300-600 MB", "speed": "similar to Tesseract plus PDF rebuild", "tables": "same engine as Tesseract",
     "cpu": "any x64", "compatibility": "new Python deps in an isolated venv", "maintenance": "active"},
    {"tool": "PaddleOCR (PP-Structure tables)", "recommendation": "NOT NOW (heavy)", "dependencies": "paddlepaddle, "
     "opencv, numpy pinning", "install_size": "~1-2 GB", "ram": "~1.5-3 GB", "speed": "~2-6 s/page CPU",
     "tables": "good table structure", "cpu": "x64 with AVX", "compatibility": "conflicts likely with .venv numpy 2.x",
     "maintenance": "active but fast-moving"},
    {"tool": "EasyOCR", "recommendation": "NOT RECOMMENDED", "dependencies": "PyTorch", "install_size": "~2 GB",
     "ram": "~1.5-2.5 GB", "speed": "slow on CPU", "tables": "none (text boxes only)", "cpu": "x64",
     "compatibility": "heavy new dependency", "maintenance": "active"},
]
