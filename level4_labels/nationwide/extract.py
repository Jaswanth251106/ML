"""Text and extraction steps of the nationwide label pipeline.

Text: xpdf pdftotext -table per document, cached per page and keyed by sha256 (level4_labels.src.pdf_text). For an
M6 document the M6 cache is used read only when its stamp has the same sha256; otherwise a new cache is written in
the nationwide text folder. A document without a text layer is recorded as NO_TEXT_LAYER (no OCR tool is
installed; nothing is guessed from images).

Extraction by document kind:
* national_blockwise_categorization -> unit records of every state (list_parser), assessment year of the list;
* national_report / national_appendices -> the State-wise categorization summary (Annexure III(A) style table):
  AGGREGATE counts per state, written to the summary dataset only, never turned into unit records;
* state_report -> the M6 state-report unit-table parser (level4_labels.src.assessment_extractor.parse_state_report),
  applied to the report's own state through a temporary state matcher; nothing else of M6 changes;
* other kinds -> no extraction; the document stays in the inventory as provenance.
Every source record gets the document's assessment year; a document whose assessment year is not verified
produces no usable records.
"""
from __future__ import annotations

import contextlib
import json
import re
from pathlib import Path

from level4_labels.src import pdf_text
from level4_labels.src.label_normalizer import parse_number

from . import list_parser, states
from .registry import Registry, utcnow

YEAR_OVERRIDES_KEY = "assessment_year_overrides"


def text_dir_for(row, cfg: dict, root: Path) -> Path:
    m6 = root / cfg["storage"]["m6_text_dir"] / row["doc_id"]
    stamp = m6 / "_source.json"
    if row["origin"] == "M6_EXISTING" and stamp.is_file():
        s = json.loads(stamp.read_text(encoding="utf-8"))
        if s.get("sha256") == row["sha256"] and s.get("mode") == cfg["pdf_text_tool"]["mode"]:
            return m6
    return root / cfg["storage"]["text_dir"] / row["doc_id"]


def load_pages(d: Path) -> list[str]:
    s = json.loads((d / "_source.json").read_text(encoding="utf-8"))
    return [(d / f"page_{i:04d}.txt").read_text(encoding="utf-8") for i in range(1, s["pages"] + 1)]


def usable_file(row) -> bool:
    return row["file_path"] and row["file_format"] == "pdf" and row["download_status"] in ("VERIFIED", "PRESENT_M6")


def text_step(reg: Registry, cfg: dict, root: Path, docs, log) -> None:
    tool = pdf_text.find_tool(cfg["pdf_text_tool"]["candidates"])
    if not tool:
        raise RuntimeError("pdftotext not found")
    for row in docs:
        if not usable_file(row):
            continue
        d = text_dir_for(row, cfg, root)
        if d.is_relative_to(root / cfg["storage"]["m6_text_dir"]):
            pages = load_pages(d)                                             # M6 cache, read only
        else:
            pages = pdf_text.extract_pages(tool, cfg["pdf_text_tool"]["mode"], root / row["file_path"], row["sha256"], d)
        n = sum(1 for t in pages if t.strip())
        reg.upsert_document(row["doc_id"], pages=len(pages), pages_with_text=n,
                            text_status=("TEXT_LAYER" if n == len(pages) else "PARTLY_SCANNED" if n else "NO_TEXT_LAYER"))
        if row["text_status"] is None:
            log(f"text {row['doc_id']}: {len(pages)} pages, {n} with text")


@contextlib.contextmanager
def state_scope(state_name: str):
    """Let the M6 state-report parser recognise exactly this state (all listed spellings), then restore it."""
    from level4_labels.src import assessment_extractor as ex

    class _One:
        def match(self, text):
            m = states.match_state(text)
            return m if m and m["name"] == state_name else None

    saved = ex.STATE_RX
    ex.STATE_RX = {state_name: _One()}
    try:
        yield ex
    finally:
        ex.STATE_RX = saved


def year_of(row, cfg: dict) -> int | None:
    o = cfg.get(YEAR_OVERRIDES_KEY, {}).get(row["doc_id"])
    return int(o["assessment_year"]) if o else row["assessment_year"]


def finish(rec: dict, row, year: int, method: str) -> dict:
    rec["source_record_id"] = f"{row['doc_id']}:p{rec['page']}:l{rec['line_no']}"
    rec["assessment_year"] = year
    rec["source_kind"] = row["kind"]
    rec["extraction_method"] = method
    return rec


# --------------------------------------------------------------------------- national state-wise summary tables
SUMMARY_HEAD = re.compile(r"(?i)categori[sz]ation\s+of\s+(blocks|assessment\s+units)")
CATS = ["Safe", "Semi-Critical", "Critical", "Over-Exploited", "Saline"]


def parse_statewise_summary(pages: list[str], row, year: int) -> list[dict]:
    """State rows of the national 'CATEGORIZATION OF BLOCKS/ MANDALS/ TALUKAS IN INDIA (<year>)' table.

    Kept: state text, total assessed units (first number after the name) and the category counts. Category counts are
    assigned to the header column whose 'Nos.' position is nearest; each count must agree with its printed percentage
    of the total (count/total*100 within 0.6), otherwise the row is kept with counts unassigned and flagged."""
    out = []
    for pno, text in enumerate(pages, 1):
        lines = text.split("\n")
        if not SUMMARY_HEAD.search(" ".join(lines[:12])) or not re.search(r"(?i)semi.?critical", text):
            continue
        hdr = next((ln for ln in lines if re.search(r"(?i)\bsafe\b.*semi.?critical.*\bcritical\b.*over", ln)), None)
        nos = next((ln for ln in lines if ln.count("Nos") >= 3), None)
        if not hdr or not nos:
            continue
        cat_pos = [m.start() for m in re.finditer(r"Nos", nos)]
        if len(cat_pos) < 5:
            continue
        cat_pos = cat_pos[:5]
        for i, ln in enumerate(lines, 1):
            m = re.match(r"^\s*(?:(\d{1,2})\.?\s{2,})?([A-Za-z&].*?)\s{2,}(\d+)(\s.*)?$", ln)
            if not m:
                continue
            name = m.group(2)
            sm = states.match_state(name)
            if not m.group(1) and sm is None:
                continue                                  # a row without serial is taken only if it names a state
            if sm is None:                                              # name wrapped onto the lines around it
                prev = next((lines[j].strip() for j in (i - 2, i - 3) if j >= 0 and lines[j].strip()), "")
                nxt = next((lines[j].strip() for j in (i, i + 1) if j < len(lines) and lines[j].strip()), "")
                prev, nxt = ("" if re.search(r"\d", x) else x for x in (prev, nxt))
                for cand in (f"{prev} {name}", f"{name} {nxt}", f"{prev} {name} {nxt}"):
                    sm = states.match_state(cand)
                    if sm:
                        name = cand.strip()
                        break
            total = int(m.group(3))
            rest_start = m.end(3)
            nums = [(rest_start + mm.start(), mm.group(0)) for mm in re.finditer(r"\d+(?:\.\d+)?", ln[rest_start:])]
            counts, flags = {}, []
            if len(nums) % 2:
                flags.append("ODD_NUMBER_OF_CELLS")
            for j in range(0, len(nums) - 1, 2):                        # (count, percent) pairs
                (pos, val), (_, pct) = nums[j], nums[j + 1]
                if "." in val:
                    flags.append("COUNT_NOT_INTEGER")
                    continue
                c = min(range(5), key=lambda q: abs(cat_pos[q] - pos))
                if total and abs(int(val) / total * 100 - float(pct)) > 0.6:
                    flags.append("COUNT_PERCENT_MISMATCH")
                if CATS[c] in counts:
                    flags.append("COLUMN_COLLISION")
                counts[CATS[c]] = counts.get(CATS[c], 0) + int(val)
            if sum(counts.values()) != total:
                flags.append("COUNTS_DO_NOT_SUM_TO_TOTAL")
            out.append({"doc_id": row["doc_id"], "assessment_year": year, "page": pno, "line_no": i,
                        "state_original": name, "state": sm["name"] if sm else None, "total_assessed_units": total,
                        **{f"count_{c}": counts.get(c, 0) for c in CATS}, "flags": flags,
                        "original_record": ln.rstrip()})
    return out


# --------------------------------------------------------------------------- dispatcher
def extract_step(reg: Registry, cfg: dict, root: Path, docs, log) -> None:
    summaries_path = root / cfg["storage"]["audit_dir"] / "_statewise_summaries.json"
    summaries = json.loads(summaries_path.read_text(encoding="utf-8")) if summaries_path.is_file() else {}
    for row in docs:
        row = reg.document(row["doc_id"])                 # current state (the text step may have just run)
        if not usable_file(row) or not row["pages"]:
            continue
        year = year_of(row, cfg)
        pages = load_pages(text_dir_for(row, cfg, root))
        kind = row["kind"]
        recs, unres, unit_level, note = [], [], "NO", ""
        if row["pages_with_text"] == 0:
            status, note = "NO_TEXT_LAYER", f"{row['pages']} scanned pages; no OCR tool installed; nothing extracted"
            unres = [{"page": None, "line_no": None, "kind": "SCANNED_DOCUMENT", "detail": note}]
        elif year is None:
            status, note = "YEAR_UNVERIFIED", "assessment year not established; records not produced"
        elif kind == "national_blockwise_categorization":
            recs, unres = list_parser.parse_list_document(pages, {"doc_id": row["doc_id"]})
            recs = [finish(r, row, year, "xpdf pdftotext -table; nationwide LIST parser") for r in recs]
            status, unit_level = "EXTRACTED", "YES (all states; unit type not printed)"
            note = f"{len(recs)} unit rows, {len(unres)} unresolved"
        elif kind in ("national_report", "national_appendices"):
            summ = parse_statewise_summary(pages, row, year)
            summaries[row["doc_id"]] = summ
            status = "SUMMARY_ONLY" if summ else "NO_UNIT_TABLE_EXTRACTED"
            unit_level = "NO (state aggregate counts only)"
            note = f"{len(summ)} state rows of the state-wise categorization table" if summ else \
                "no state-wise categorization table recognised; kept as provenance"
        elif kind == "state_report":
            st = row["coverage"]
            if st is None:
                status, note = "STATE_UNVERIFIED", "state not identified"
            else:
                doc = {"doc_id": row["doc_id"], "assessment_year": year, "kind": kind, "coverage": st}
                with state_scope(st) as ex:
                    r6, u6, info = ex.parse_state_report(pages, doc)
                for r in r6:
                    r["state"], r["state_lgd_code"] = st, states.match_state(st)["lgd_code"]
                    r["layout"] = "STATE_REPORT_UNIT_TABLE"
                    r["status"] = r.pop("extraction_status")
                    r["page"], r["line_no"] = r["page"], r["line_no"]
                    finish(r, row, year, "xpdf pdftotext -table; M6 state-report unit-table parser (state-scoped)")
                recs, unres = r6, u6
                status = "EXTRACTED" if recs else "NO_UNIT_TABLE_FOUND"
                unit_level = "YES" if recs else "NO (not found)"
                note = f"{len(recs)} unit rows; {json.dumps(info)}"
        else:
            status, note = "NOT_EXTRACTED", f"kind {kind}: no label extraction"
        # source_record_id must be unique per document
        seen = {}
        for r in recs:
            k = r["source_record_id"]
            if k in seen:
                seen[k] += 1
                r["source_record_id"] = f"{k}:{seen[k]}"
            else:
                seen[k] = 0
        reg.replace_records(row["doc_id"], recs, unres)
        usable = sum(1 for r in recs if r.get("status") == "EXTRACTED")
        reg.upsert_document(row["doc_id"], extraction_status=status, extraction_note=note[:500], unit_level=unit_level,
                            usable_records=usable, extracted_utc=utcnow())
        log(f"extract {row['doc_id']} ({row['coverage']} {year} {kind}): {status}, {usable} usable records; {note[:140]}")
    summaries_path.parent.mkdir(parents=True, exist_ok=True)
    summaries_path.write_text(json.dumps(summaries, ensure_ascii=False, indent=0), encoding="utf-8")


__all__ = ["text_step", "extract_step", "parse_statewise_summary", "state_scope", "parse_number"]
