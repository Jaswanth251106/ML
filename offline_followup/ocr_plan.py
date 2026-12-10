"""Task 1: OCR output search result and a targeted OCR execution plan (no OCR is run, nothing is installed).

A page "needs OCR" when its cached pdftotext page text has fewer than MIN_TEXT_CHARS non-blank characters. The page text
cache is the one written by the M6/nationwide label extraction (xpdf pdftotext 4.00, -table mode), one file per page.
"""
from __future__ import annotations

from pathlib import Path

from .common import FOUR_STATES, INPUTS, ROOT, read_csv

MIN_TEXT_CHARS = 20

# Resource figures are planning ESTIMATES, not measurements (no OCR tool exists here to measure with).
ESTIMATES = {
    "dpi": 300,
    "raster_page_mb_gray": "about 9 MB in memory per A4 page at 300 dpi (8-bit grey)",
    "tesseract_peak_ram_mb": "about 250-450 MB per worker (LSTM engine, one page at a time)",
    "seconds_per_page": "about 4-15 s per page on this CPU class (dense numeric tables are slower)",
    "disk_per_page_mb": "about 0.05-0.2 MB kept per page (TSV/hOCR text); temporary page image about 1-3 MB, "
                        "written under data/interim/ocr_work/ and replaced page by page",
    "workers": 1,
    "ram_guard": "start only with >= 3 GiB free and pause below 2.5 GiB; the rainfall collector stops itself below "
                 "1 GiB, so OCR must never push free RAM toward that level",
}

TOOLS = [
    {"tool": "Tesseract OCR 5.x (Windows build) + eng.traineddata (hin.traineddata only if Hindi pages are wanted)",
     "purpose": "OCR engine", "status_here": "ABSENT", "install": "unpack/install into E:/classification/tools/ocr/ "
     "(no PATH change, no global Python change); called by absolute path via subprocess", "approx_size": "~60-90 MB"},
    {"tool": "xpdf-tools 4.x pdftoppm (same family as the installed pdftotext 4.00)",
     "purpose": "render scanned pages to images", "status_here": "ABSENT (only pdftotext.exe in Git mingw64)",
     "install": "portable zip into E:/classification/tools/ocr/xpdf/", "approx_size": "~15 MB"},
    {"tool": "No Python package required", "purpose": "pytesseract/ocrmypdf/Ghostscript are NOT needed",
     "status_here": "-", "install": "-", "approx_size": "-"},
]


def text_dir_for(doc_id: str, root: Path = ROOT) -> Path | None:
    for d in INPUTS["text_dirs"]:
        p = root / d / doc_id
        if p.is_dir():
            return p
    return None


def pages_without_text(text_dir: Path, n_pages: int) -> list[int]:
    out = []
    for i in range(1, n_pages + 1):
        p = text_dir / f"page_{i:04d}.txt"
        if not p.is_file():
            out.append(i)
            continue
        t = p.read_text(encoding="utf-8", errors="replace")
        if sum(1 for ch in t if not ch.isspace()) < MIN_TEXT_CHARS:
            out.append(i)
    return out


def ranges(pages: list[int]) -> str:
    if not pages:
        return ""
    out, start, prev = [], pages[0], pages[0]
    for p in pages[1:]:
        if p == prev + 1:
            prev = p
            continue
        out.append(f"{start}-{prev}" if start != prev else str(start))
        start = prev = p
    out.append(f"{start}-{prev}" if start != prev else str(start))
    return ",".join(out)


LABEL_GAP = ("NO_UNIT_TABLE_FOUND", "NO_UNIT_TABLE_EXTRACTED", "SUMMARY_ONLY", "NO_TEXT_LAYER", "NOT_EXTRACTED")


def priority(doc: dict) -> tuple[str, str]:
    """(priority, reason). P1 can add unit-level labels or unit-type evidence for the four pilot states."""
    kind, cov, ext = doc["kind"], doc["coverage"], doc["extraction_status"]
    four = any(s.casefold() == cov.casefold() for s in FOUR_STATES)
    if kind == "methodology":
        return "P4", "methodology document; no labels expected"
    if kind == "national_appendices" or (kind == "national_report" and doc["assessment_year"] in ("2017",)):
        return "P1", ("national appendices/compilation: scanned unit/district tables cover all states incl. the four "
                      "pilot states (district tables, unit types for 2017)")
    if four and ext in LABEL_GAP:
        return "P1", f"pilot state, extraction {ext}: scanned pages may hold the unit table"
    if four:
        return "P2", "pilot state, unit table already extracted from the text layer; scanned pages are cross-checks"
    if ext in LABEL_GAP:
        return "P2", f"other state, extraction {ext}: scanned pages may hold the only unit table"
    if kind == "national_report":
        return "P3", "national report with text-layer summaries; scanned pages are figures/maps or annexures"
    return "P3", "other state, unit table already extracted; scanned pages are annexures/maps (cross-check only)"


def build(root: Path = ROOT) -> tuple[list[dict], dict]:
    inv = read_csv(root / INPUTS["document_inventory"])
    rows = []
    for d in inv:
        if d["text_status"] not in ("PARTLY_SCANNED", "NO_TEXT_LAYER"):
            continue
        n = int(d["pages"] or 0)
        td = text_dir_for(d["doc_id"], root)
        missing = pages_without_text(td, n) if td else list(range(1, n + 1))
        pr, why = priority(d)
        rows.append({
            "priority": pr, "doc_id": d["doc_id"], "kind": d["kind"], "coverage": d["coverage"],
            "assessment_year": d["assessment_year"], "title": d["title"][:160], "file_path": d["file_path"],
            "sha256": d["sha256"], "pages": n, "pages_with_text_inventory": d["pages_with_text"],
            "pages_needing_ocr": len(missing), "page_ranges_needing_ocr": ranges(missing),
            "text_status": d["text_status"], "extraction_status": d["extraction_status"],
            "unit_level": d["unit_level"], "text_cache": td.relative_to(root).as_posix() if td else "MISSING",
            "reason": why,
        })
    rows.sort(key=lambda r: (r["priority"], r["coverage"], r["doc_id"]))
    tot = {}
    for r in rows:
        t = tot.setdefault(r["priority"], {"documents": 0, "pages": 0})
        t["documents"] += 1
        t["pages"] += r["pages_needing_ocr"]
    summary = {"existing_ocr_outputs_found": False, "documents_needing_ocr": len(rows),
               "pages_needing_ocr": sum(r["pages_needing_ocr"] for r in rows), "by_priority": tot,
               "min_text_chars_rule": MIN_TEXT_CHARS, "tools": TOOLS, "estimates": ESTIMATES}
    return rows, summary


FIELDS = ["priority", "doc_id", "kind", "coverage", "assessment_year", "pages", "pages_with_text_inventory",
          "pages_needing_ocr", "page_ranges_needing_ocr", "text_status", "extraction_status", "unit_level",
          "reason", "title", "file_path", "sha256", "text_cache"]
