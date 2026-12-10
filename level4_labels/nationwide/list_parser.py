"""Nationwide parser for the CGWB national block-wise category lists (GWRA 2020, 2022, 2023, 2024, 2025 and the
2017 block-wise table when it has the same five-column layout):

    Sl.No | State | District | Assessment Unit Name | Categorization

The method is the M6 LIST method (level4_labels.src.assessment_extractor.parse_list_page): cells are runs separated
by two or more spaces, column starts are calibrated per page from the rows that split into exactly five cells, other
rows are assigned by position, and wrapped cells on the lines below a row (before the next row) are appended and
flagged. The differences are scope and strictness:

* every state/UT is recognised through ``states.match_state`` (LGD names plus listed spellings), not four states;
* a row whose state text is not recognised is KEPT as an unresolved record (flag STATE_NOT_RECOGNISED), never
  dropped silently and never assigned to a state by similarity;
* the category is the printed text; only its spelling is normalized (``norm_category``).
"""
from __future__ import annotations

import re
from collections import Counter

from level4_labels.src.assessment_extractor import ROW, category_text, chunks, norm_category
from level4_labels.src.label_normalizer import parse_number

from . import states

COLS = ["SL", "STATE", "DISTRICT", "UNIT", "CATEGORY"]


def merge_state(cells: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """A state printed with a double space ('Andhra  Pradesh', 'Jammu  And  Kashmir') is one cell.

    Merged only when the row has more than five cells, so a wrapped state ('Andaman And' + next line) is never
    completed with the district cell ('Nicobar') that follows it."""
    if len(cells) >= 3:
        for k in (4, 3, 2):
            if len(cells) - (k - 1) >= 5 and len(cells) > k and states.match_state(" ".join(t for _, t in cells[1:1 + k])):
                return [cells[0], (cells[1][0], " ".join(t for _, t in cells[1:1 + k]))] + cells[1 + k:]
    return cells


GLUED_CATEGORY = re.compile(r"(?i)^(.*?\S)\s*(over[\s-]*exploited|semi[\s-]*critical|critical|safe|saline)$")


def repair_source_truncation(st: str, di: str, un: str, ca: str, flags: list) -> tuple[str, str, str, str]:
    """Two printing artefacts of the 2017 table, repaired only in their exact form and always flagged:

    * the unit-name cell overflows into the category cell, so the category is glued to a truncated name
      ('PRATHIPADU (EAST GODAVAsafe') and the category cell is empty: the trailing printed category word is split
      off; the name stays as printed (truncated) and both facts are flagged;
    * the state cell 'Andaman & Nicobar Isl(ands)' is cut and its last word 'Isl' runs into the district cell
      ('Isl N & M Andaman'): 'Isl' is moved back to the state text.
    """
    if not ca.strip():
        m = GLUED_CATEGORY.match(un)
        if m:
            un, ca = m.group(1).strip(), m.group(2)
            flags += ["CATEGORY_SPLIT_FROM_NAME_CELL", "UNIT_NAME_TRUNCATED_IN_SOURCE"]
    if states.key(st) in ("ANDAMANANDNICOBAR", "ANDAMANNICOBAR") and re.match(r"Isl\b\.?\s+\S", di):
        st, di = f"{st} Isl", di.split(None, 1)[1]
        flags.append("STATE_TEXT_TRUNCATED_IN_SOURCE")
    return st, di, un, ca


def parse_list_page(text: str, page: int, doc: dict) -> tuple[list[dict], list[dict]]:
    recs, unresolved = [], []
    lines = text.split("\n")
    rows = [(i, merge_state(chunks(ln))) for i, ln in enumerate(lines, 1) if ROW.match(ln)]
    if not rows:
        return recs, unresolved
    clean = [c for _, c in rows if len(c) == 5]
    if not clean:
        return recs, [{"page": page, "line_no": rows[0][0], "kind": "LAYOUT_NOT_RECOGNISED",
                       "detail": f"{len(rows)} numbered lines, none splits into 5 cells",
                       "original_text": lines[rows[0][0] - 1].strip()}]
    starts = [sorted(Counter(c[k][0] for c in clean).items(), key=lambda kv: -kv[1])[0][0] for k in range(5)]

    def col(pos: int) -> int:
        return max([k for k in range(5) if starts[k] <= pos + 3] or [0])

    row_lines = {i for i, _ in rows}
    wrap_dir = doc.get("wrapped_lines") or ("above" if doc.get("doc_id") == "CGWB-BLOCK-2023" else "below")
    for idx, (i, cells) in enumerate(rows):
        cols = [[] for _ in range(5)]
        for pos, t in cells:
            cols[col(pos)].append(t)
        flags = []
        if wrap_dir == "above":
            prev = rows[idx - 1][0] if idx > 0 else 0
            wrap_range = range(max(prev + 1, i - 3), i)
        else:
            nxt = rows[idx + 1][0] if idx + 1 < len(rows) else len(lines) + 1
            wrap_range = range(i + 1, min(nxt, i + 4))
        prepends = [[] for _ in range(5)]
        for j in wrap_range:
            ln = lines[j - 1]
            if not ln.strip() or j in row_lines:
                continue
            cc = chunks(ln)
            if any(parse_number(t) for _, t in cc) or len(" ".join(t for _, t in cc)) > 80:
                continue                                      # page number, footer or heading, not a wrap
            if wrap_dir == "above" and re.search(r"\b(District|Assessment\s+Unit|Categorization|Sl\.?\s*No)\b", ln, re.I):
                continue                                      # table header above first row on page
            for pos, t in cc:
                k = col(pos)
                if k in (1, 2, 3):
                    if wrap_dir == "above":
                        prepends[k].append(t)
                    else:
                        cols[k].append(t)
                    flags.append(f"WRAPPED_{COLS[k]}")
        if wrap_dir == "above":
            for k in (1, 2, 3):
                if prepends[k]:
                    cols[k] = prepends[k] + cols[k]
        sl, st, di, un, ca = (" ".join(x) for x in cols)
        st, di, un, ca = repair_source_truncation(st, di, un, ca, flags)
        sm = states.match_state(st)
        cat = category_text(ca)
        rec = {
            "doc_id": doc["doc_id"], "page": page, "line_no": i, "layout": "NATIONAL_LIST",
            "state_original": st, "state": sm["name"] if sm else None, "state_lgd_code": sm["lgd_code"] if sm else None,
            "district": di, "assessment_unit_name": un, "category_original": ca or None,
            "official_category": norm_category(ca) if cat else None, "source_row_number": sl,
            "flags": flags + (sm["flags"] if sm else []), "status": "EXTRACTED",
            "original_record": lines[i - 1].rstrip(),
        }
        if sm is None:
            rec["flags"].append("STATE_NOT_RECOGNISED")
            rec["status"] = "UNRESOLVED"
            unresolved.append({"page": page, "line_no": i, "kind": "STATE_NOT_RECOGNISED",
                               "detail": f"state text {st!r}", "original_text": lines[i - 1].strip()})
        if not un or not di:
            rec["status"] = "UNRESOLVED"
            rec["flags"].append("MISSING_NAME")
            unresolved.append({"page": page, "line_no": i, "kind": "MISSING_NAME",
                               "detail": "district or unit name empty", "original_text": lines[i - 1].strip()})
        if cat is None:
            rec["status"] = "UNRESOLVED"
            rec["flags"].append("CATEGORY_NOT_RECOGNISED")
            unresolved.append({"page": page, "line_no": i, "kind": "CATEGORY_NOT_RECOGNISED",
                               "detail": f"category text {ca!r}", "original_text": lines[i - 1].strip()})
        recs.append(rec)
    return recs, unresolved


def parse_list_document(pages: list[str], doc: dict) -> tuple[list[dict], list[dict]]:
    recs, unres = [], []
    for pno, t in enumerate(pages, 1):
        r, u = parse_list_page(t, pno, doc)
        recs += r
        unres += u
    return recs, unres

