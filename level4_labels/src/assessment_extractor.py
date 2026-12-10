"""Extraction of assessment-unit label records from the page text of official CGWB documents.

Two table layouts are recognised:

* LIST  - national "Block wise Categorization ... as per GWRA-<year>" lists:
          Sl.No | State | District | Assessment Unit Name | Categorization
* UNIT  - "STATE-WISE GROUND WATER RESOURCES OF INDIA, <year>" Annexure I of the state reports:
          Sl.No | State | District | Assessment Unit Name | Assessment Unit Type | numeric columns ... | Category

Column cells are taken from runs separated by two or more spaces. Cell boundaries are calibrated per page from
the rows that split cleanly, and any other line is assigned by position, so names containing double spaces and
wrapped names are handled without guessing. A wrapped continuation is appended and flagged.

For UNIT tables the meaning of the numeric columns is not taken from header positions. It is DISCOVERED from the
data: the index mapping is chosen that makes, on the clean rows, total extraction = irrigation + industrial +
domestic, extractable resource = total recharge - natural discharge, and stage % = extraction / extractable x 100.
Each row is then checked against those identities; a row that fails is kept with its values and flagged.
Rows whose numeric cell count differs from the table's are kept with the published category, numeric values
left empty, and flagged (never assigned by guess).
"""
from __future__ import annotations

import itertools
import re
from collections import Counter
from pathlib import Path

from .label_normalizer import normalize_category, normalize_name, normalize_state, parse_number, project_band

STATE_RX = {
    "Madhya Pradesh": re.compile(r"^madhya\s*pradesh$", re.I),
    "Odisha": re.compile(r"^(odisha|orissa)$", re.I),
    "Rajasthan": re.compile(r"^rajasthan$", re.I),
    "Tamil Nadu": re.compile(r"^tamil\s*nadu$", re.I),
}
UNIT_TYPES = re.compile(r"^(firka|block|tehsil|taluka?|mandal|watershed|district|valley|island|city|town|"
                        r"municipal.*|urban.*|command|non[- ]?command|island|tehsils?|blocks?)$", re.I)
ROW = re.compile(r"^\s*(\d{1,5})\s{2,}\S")
CAT_ANY = re.compile(r"(?i)^(over[\s_\-]*exploited|semi[\s_\-]*critical|critical|safe|saline|salinity)$")


def chunks(line: str) -> list[tuple[int, str]]:
    return [(m.start(), m.group(0)) for m in re.finditer(r"\S+(?: \S+)*", line)]


def state_of(text: str) -> str | None:
    t = " ".join(text.split())
    for s, rx in STATE_RX.items():
        if rx.match(t):
            return s
    return None


def merge_state(cells: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """A state name printed with a double space ('Madhya  Pradesh') is one cell, not two."""
    if len(cells) >= 3:
        for k in (2, 3):
            if len(cells) > k and state_of(" ".join(t for _, t in cells[1:1 + k])):
                return [cells[0], (cells[1][0], " ".join(t for _, t in cells[1:1 + k]))] + cells[1 + k:]
    return cells


def category_text(t: str) -> str | None:
    t = " ".join(t.split())
    return t if CAT_ANY.match(t) else None


def norm_category(t: str | None) -> str | None:
    if t is None:
        return None
    if t.strip() in CATEGORY_CODES:
        return CATEGORY_CODES[t.strip()]
    c = normalize_category(t.replace("_", " "))
    if c is None and re.match(r"(?i)^salinity$", t.strip()):
        return "Saline"
    return c


# ---------------------------------------------------------------------- LIST layout
def parse_list_page(text: str, page: int, doc: dict) -> tuple[list[dict], list[dict]]:
    recs, unresolved = [], []
    lines = text.split("\n")
    rows = []                                                 # (line_no, cells(list of (start,text)))
    for i, ln in enumerate(lines, 1):
        if ROW.match(ln):
            rows.append((i, merge_state(chunks(ln))))
    if not rows:
        return recs, unresolved
    clean = [c for _, c in rows if len(c) == 5]
    if not clean:
        if not re.search(r"(?i)madhya\s+pradesh|odisha|orissa|rajasthan|tamil\s*nadu", text):
            return recs, unresolved                           # another state's page: not part of this scope
        return recs, [{"page": page, "line_no": rows[0][0], "kind": "LAYOUT_NOT_RECOGNISED",
                       "detail": "no row splits into 5 cells", "original_text": lines[rows[0][0] - 1]}]
    starts = [sorted(Counter(c[k][0] for c in clean).items(), key=lambda kv: -kv[1])[0][0] for k in range(5)]

    def col(pos: int) -> int:
        return max([k for k in range(5) if starts[k] <= pos + 3] or [0])

    row_lines = {i for i, _ in rows}
    for idx, (i, cells) in enumerate(rows):
        cols = [[] for _ in range(5)]
        for pos, t in cells:
            cols[col(pos)].append(t)
        flags = []
        # continuation lines (wrapped names) directly below, before the next row
        nxt = rows[idx + 1][0] if idx + 1 < len(rows) else len(lines) + 1
        for j in range(i + 1, min(nxt, i + 4)):
            ln = lines[j - 1]
            if not ln.strip() or j in row_lines:
                continue
            cc = chunks(ln)
            if any(parse_number(t) for _, t in cc) or len(" ".join(t for _, t in cc)) > 80:
                continue                                      # page number, footer or heading, not a wrap
            for pos, t in cc:
                k = col(pos)
                if k in (1, 2, 3):
                    cols[k].append(t)
                    flags.append(f"WRAPPED_{['SL','STATE','DISTRICT','UNIT','CATEGORY'][k]}")
        sl, st, di, un, ca = (" ".join(x) for x in cols)
        state = state_of(st)
        if state is None:
            continue                                          # another state's row
        cat = category_text(ca)
        rec = base_record(doc, page, i, state, st, di, un, None, ca or None, flags, lines[i - 1], "LIST")
        if not un or not di:
            rec["extraction_status"] = "UNRESOLVED"
            unresolved.append({"page": page, "line_no": i, "kind": "MISSING_NAME", "detail": "district or unit "
                               "name empty", "original_text": lines[i - 1].strip()})
        if cat is None:
            rec["flags"].append("CATEGORY_NOT_RECOGNISED")
            rec["extraction_status"] = "UNRESOLVED"
            unresolved.append({"page": page, "line_no": i, "kind": "CATEGORY_NOT_RECOGNISED",
                               "detail": f"category text {ca!r}", "original_text": lines[i - 1].strip()})
        rec["source_row_number"] = sl
        recs.append(rec)
    return recs, unresolved


# ---------------------------------------------------------------------- UNIT rows in state reports
UNIT_HEADER = re.compile(r"(?i)assessment\s*unit|\bblocks?\b|\bfirkas?\b|\btehsils?\b|\btaluka?s?\b|\bmandals?\b|"
                         r"\burban\b")
DISTRICT_HEADER = re.compile(r"(?i)\bdistrict\b")
NOT_DISTRICT = re.compile(r"(?i)total|state|assessment|categor|ground|water|annexure|table|dynamic|resources|"
                          r"district|recharge|extraction|area|safe|critical|exploit|saline|command|page")
DISTRICT_LINE = re.compile(r"^\s*(?:\d{1,3}\s+)?([A-Z][A-Z .&()'\-]{2,40}?)\s*$")


CATEGORY_CODES = {"OE": "Over-Exploited", "SC": "Semi-Critical", "C": "Critical"}   # printed codes (RJ 2023)
MAX_UNIT_NAME_WORDS = 8          # longer "names" are running text, not table rows


def numeric_cell(t: str) -> bool:
    return parse_number(t) is not None or t in ("-", "--", "NA", "N.A.")


def split_category_row(cells: list[tuple[int, str]]) -> dict | None:
    """(serial) (state) names (unit type) numbers... category  ->  parts, or None if not such a row."""
    if len(cells) < 3:
        return None
    cats = []
    body = list(cells)
    while body and parse_number(body[-1][1]) is None and (
            category_text(body[-1][1].replace("-", " ").replace("_", " ")) or body[-1][1] in CATEGORY_CODES):
        cats.insert(0, body.pop())
    if not cats:
        return None
    nums = []
    while body and numeric_cell(body[-1][1]):
        nums.insert(0, body.pop())
    if not nums or not body:
        return None
    if any(category_text(t.replace("-", " ").replace("_", " ")) for _, t in body[1:]):
        cats.insert(0, (None, "COMPARISON"))          # two-year comparison row: a second category inside the row
    serial = None
    if re.fullmatch(r"\d{1,5}\.?", body[0][1]):
        serial = body.pop(0)[1]
    st_text = None
    for n in (3, 2, 1):
        if len(body) > n and state_of(" ".join(t for _, t in body[:n])):
            st_text = " ".join(t for _, t in body[:n])
            body = body[n:]
            break
    utype = utype_cell = None
    if body and UNIT_TYPES.match(body[-1][1]):
        utype_cell = body.pop()
        utype = utype_cell[1]
    if not body:
        return None
    return {"serial": serial, "state_text": st_text, "names": body, "unit_type": utype, "unit_type_cell": utype_cell,
            "nums": nums, "cats": cats}


def discover_page_columns(rows: list[list[str]], integers: bool) -> dict:
    """Column roles on one table page, confirmed by the GEC identities (see module docstring)."""
    out = {"soe": None, "extraction": None, "extractable": None, "recharge": None, "confirmed": False}
    if not rows:
        return out
    width = len(rows[0])
    tol = 2.0 if integers else 0.06
    f = lambda r, i: float(r[i])  # noqa: E731
    best_t, best = None, 0
    for t in range(3, width):
        ok = 0
        for r in rows:
            try:
                ok += abs(f(r, t) - f(r, t - 1) - f(r, t - 2) - f(r, t - 3)) <= max(tol, abs(f(r, t)) * 0.002)
            except ValueError:
                pass
        if ok > best:
            best_t, best = t, ok
    soe = width - 1
    out["soe"] = soe
    if best_t is not None and best >= max(2, len(rows) // 2) and best_t != soe:
        out["extraction"] = best_t
        best_e, be = None, 0
        for e in range(0, width):
            if e in (best_t, soe):
                continue
            ok = 0
            for r in rows:
                try:
                    ok += f(r, e) > 0 and abs(f(r, best_t) / f(r, e) * 100 - f(r, soe)) <= (1.5 if integers else 0.6)
                except ValueError:
                    pass
            if ok > be:
                best_e, be = e, ok
        if best_e is not None and be >= max(2, len(rows) // 2):
            out["extractable"], out["confirmed"] = best_e, True
            if best_e >= 2:
                ok = 0
                for r in rows:
                    try:
                        ok += abs(f(r, best_e) - (f(r, best_e - 2) - f(r, best_e - 1))) <= max(tol, abs(f(r, best_e)) * .002)
                    except ValueError:
                        pass
                if ok >= max(2, len(rows) // 2):
                    out["recharge"] = best_e - 2
    return out


SERIAL_PREFIX = re.compile(r"^\s*\d{1,3}\.?\s+\S")


def _next_row_line(lines: list[str], i: int, window: int = 4):
    """(line no, line, parts) of the first data row within `window` lines below line i, if no other text intervenes."""
    for j in range(i + 1, min(len(lines), i + window) + 1):
        if not lines[j - 1].strip():
            continue
        s = split_category_row(chunks(lines[j - 1]))
        return (j, lines[j - 1], s) if s else None
    return None


def _aligned_single_name(cells: list[tuple[int, str]], s: dict) -> bool:
    return len(s["names"]) == 1 and len(cells) == 1 and abs(cells[0][0] - s["names"][0][0]) <= 2


def _fragment_chunks(line: str, names: list[tuple[int, str]]):
    """Chunks of a line that holds only name-cell fragments aligned (+-2) with the row's name cells, else None."""
    if not line.strip():
        return None
    cs = chunks(line)
    if split_category_row(cs) or any(numeric_cell(t) for _, t in cs):
        return None
    if not all(any(abs(p - pos) <= 2 for pos, _ in names) for p, _ in cs):
        return None
    return cs


def wrapped_fragment_lines(lines: list[str], i: int, names: list, direction: str, max_lines: int = 3) -> list:
    """Consecutive fragment lines next to the row at line i (1-based), in reading order: [(line no, chunks)]."""
    step = -1 if direction == "above" else 1
    out, j, blanks = [], i + step, 0
    while 1 <= j <= len(lines) and len(out) < max_lines:
        if not lines[j - 1].strip():
            blanks += 1
            if blanks > 3:                                  # table mode leaves up to 3 blank lines
                break
            j += step
            continue
        blanks = 0
        cs = _fragment_chunks(lines[j - 1], names)
        if cs is None:
            break
        out.append((j, cs))
        j += step
    return out[::-1] if direction == "above" else out


def join_wrapped(parts: list[str], mode: str, official_names: set | None) -> tuple[str, str]:
    """Join the line pieces of one wrapped cell. A line break may or may not stand for a space; when an official
    name (LGD, same state) equals exactly one of the possible joins, that spacing is used; otherwise the document's
    wrap mode decides ('char': no space, 'word': one space) and the spacing is flagged as unverified.
    The printed letters are never changed."""
    if len(parts) == 1:
        return parts[0], "NAME_SPACING_NOT_APPLICABLE"
    default = ("" if mode == "char" else " ").join(parts)
    if official_names:
        hits = set()
        for combo in itertools.product(("", " "), repeat=len(parts) - 1):
            s = parts[0] + "".join(sep + p for sep, p in zip(combo, parts[1:]))
            if normalize_name(s) in official_names:
                hits.add(s)
        if default in hits:                          # several official spellings (LGD and GEC list) incl. the default
            return default, "NAME_SPACING_FROM_OFFICIAL_NAME"
        if len(hits) == 1:
            return hits.pop(), "NAME_SPACING_FROM_OFFICIAL_NAME"
        if hits and len({normalize_name(h) for h in hits}) == 1:
            # the variants differ only in spacing next to brackets, which the normalized name ignores
            # ('KHARCHI (MARWAR JUNCTION)' / 'KHARCHI(MARWAR JUNCTION)'): keep the fully spaced form
            return max(hits, key=lambda h: (h.count(" "), h)), "NAME_SPACING_FROM_OFFICIAL_NAME"
    return default, "NAME_SPACING_UNVERIFIED"


def _is_official_join(parts: list[str], official_names: set | None) -> bool:
    if not official_names:
        return False
    return any(normalize_name(parts[0] + "".join(sep + p for sep, p in zip(combo, parts[1:]))) in official_names
               for combo in itertools.product(("", " "), repeat=len(parts) - 1))


def _cell_parts(names, above, below):
    """Per name cell: fragment texts above (reading order) + own text + fragment texts below."""
    out = []
    for pos, t in names:
        a = [c[1] for _, cs in above for c in cs if abs(c[0] - pos) <= 2]
        b = [c[1] for _, cs in below for c in cs if abs(c[0] - pos) <= 2]
        out.append((pos, a + [t] + b))
    return out


def assign_wrapped_fragments(lines: list[str], row_items: list, direction: str, official_names: set | None) -> dict:
    """Decide, for every fragment line between two table rows, whether it continues the row above (name wrapped
    below the row) or the row below (wrapped above). One document can use both (RJ 2023: 'PEESANGAN_RUR' / 'AL'
    below, 'KHARCHI' above '(MARWAR' / 'JUNCTION)' below). The split of each gap is chosen to maximise the number of
    name cells that equal an official name (LGD or a CGWB GEC list of the same state); ties keep the document's
    configured direction. Without official names this is exactly the configured direction.
    row_items: [(line no, names)] of the page's rows in order. Returns {line no: (above_lines, below_lines)}."""
    n = len(row_items)
    if not n:
        return {}
    gaps = []                                         # gaps[k]: fragment lines between row k and row k+1
    for k in range(n - 1):
        (i, na), (j, nb) = row_items[k], row_items[k + 1]
        down = wrapped_fragment_lines(lines, i, na, "below")
        up = wrapped_fragment_lines(lines, j, nb, "above")
        lo = [x for x in down if x[0] < j]
        hi = [x for x in up if x[0] > i]
        if [x[0] for x in lo] == [x[0] for x in hi]:
            gaps.append((lo, 0, len(lo)))             # contested: any split
        else:                                         # separated by other text: each row keeps its own side
            gaps.append((lo + hi, len(lo), len(lo)))
    first_above = wrapped_fragment_lines(lines, row_items[0][0], row_items[0][1], "above") if direction == "above" else []
    last_below = wrapped_fragment_lines(lines, row_items[-1][0], row_items[-1][1], "below") if direction == "below" else []

    def side(k, s_prev, s_next):
        above = first_above if k == 0 else gaps[k - 1][0][s_prev:]
        below = last_below if k == n - 1 else gaps[k][0][:s_next]
        return above, below

    def score(k, s_prev, s_next):
        above, below = side(k, s_prev, s_next)
        return sum(_is_official_join(parts, official_names) for _, parts in _cell_parts(row_items[k][1], above, below))

    def options(k):                                   # possible splits of gap k
        if k >= n - 1:
            return [0]
        g, a, b = gaps[k]
        return list(range(a, b + 1))

    def pref(k, s):                                   # tie-break towards the configured direction
        g, a, b = gaps[k]
        return int(s == (b if direction == "below" else a))

    best = {s: ((score(0, 0, s), pref(0, s) if n > 1 else 0), [s]) for s in options(0)}
    for k in range(1, n):
        nb = {}
        for s in options(k):
            cands = []
            for sp, ((sc, pf), path) in best.items():
                cands.append(((sc + score(k, sp, s), pf + (pref(k, s) if k < n - 1 else 0)), path + [s]))
            nb[s] = max(cands, key=lambda c: c[0])
        best = nb
    path = max(best.values(), key=lambda c: c[0])[1]
    out = {}
    for k, (i, _) in enumerate(row_items):
        out[i] = side(k, path[k - 1] if k else 0, path[k])
    return out


def parse_state_report(pages: list[str], doc: dict) -> tuple[list[dict], list[dict], dict]:
    state = normalize_state(doc["coverage"])
    recs, unresolved = [], []
    table_level = None
    district = None                                   # section district; continues across page breaks
    typed_doc = False                                 # True once a unit page shows unit types on its rows
    stats = Counter()
    for pno, text in enumerate(pages, 1):
        lines = text.split("\n")
        head = " ".join(l for l in lines[:40] if l.strip())
        # unit tables: unit words in the header, or district sub-sections ("DISTRICT TOTAL" lines, district
        # name lines between unit rows); district tables have neither
        sectioned = bool(re.search(r"(?im)^\s*district\s+total\b", text))
        if re.search(r"(?i)district[\s\-]*wise", head) and not sectioned:
            table_level = "DISTRICT"
        elif UNIT_HEADER.search(head) or sectioned:
            table_level = "ASSESSMENT_UNIT"
        elif DISTRICT_HEADER.search(head) and re.search(r"(?i)categor", head):
            table_level = "DISTRICT"
        rows = []
        prefixes = {}                                 # row line -> (fragment line no, text) of a wrapped unit name
        for i, ln in enumerate(lines, 1):
            cells = chunks(ln)
            if not cells:
                continue
            m = DISTRICT_LINE.match(ln)
            if m and not NOT_DISTRICT.search(m.group(1)) and not any(numeric_cell(t) for _, t in cells[1:]):
                nxt = _next_row_line(lines, i)
                if not SERIAL_PREFIX.match(ln) and nxt and _aligned_single_name(cells, nxt[2]):
                    # a section heading always carries its serial ('22 MAYURBHANJ'); a bare word in the unit-name
                    # column right above a row is the first line of that row's wrapped unit name
                    prefixes[nxt[0]] = (i, m.group(1).strip())
                    continue
                district = m.group(1).strip()
                continue
            s = split_category_row(cells)
            if s:
                rows.append((i, ln, s, district))
        if not rows:
            continue
        typed = sum(1 for _, _, s, _ in rows if s["unit_type"])
        if typed and not typed_doc and typed < len(rows) / 2:
            # a page without a type column (most rows untyped) where a unit name is itself a type word: RJ 2023
            # 'BHILWARA  MANDAL' (Mandal block). The word is the unit-name cell, not a printed unit type.
            for _, _, s, _ in rows:
                if s["unit_type"] and len(s["names"]) == 1:
                    s["names"].append(s["unit_type_cell"])
                    s["unit_type"] = None
                    s["type_word_restored"] = True
            typed = sum(1 for _, _, s, _ in rows if s["unit_type"])
        if table_level == "ASSESSMENT_UNIT" and typed_doc and typed == 0:
            table_level = "DISTRICT"                  # this document types every unit row; untyped rows are district rows
        if table_level != "ASSESSMENT_UNIT":
            stats["district_level_rows_skipped"] += len(rows)
            continue
        typed_doc = typed_doc or typed >= len(rows) / 2
        width = Counter(len(s["nums"]) for _, _, s, _ in rows).most_common(1)[0][0]
        full = [[t for _, t in s["nums"]] for _, _, s, _ in rows
                if len(s["nums"]) == width and all(parse_number(t) is not None for _, t in s["nums"])]
        integers = bool(full) and all("." not in x for r in full for x in r)
        cols = discover_page_columns(full, integers)
        has_soe_header = bool(re.search(r"(?i)stage\s+of", text))
        direction = doc.get("wrapped_name_lines", "above")
        mode = doc.get("wrapped_name_mode", "char" if direction == "above" else "word")
        wraps = assign_wrapped_fragments(lines, [(i, list(s["names"])) for i, _, s, _ in rows if len(s["names"]) >= 2],
                                         direction, doc.get("_official_names"))
        for i, ln, s, ctx_district in rows:
            flags = ["UNIT_TYPE_WORD_IS_UNIT_NAME"] if s.get("type_word_restored") else []
            names = list(s["names"])
            if any(re.search(r"(?i)\btotal\b", t) for _, t in names):
                stats["total_rows_skipped"] += 1
                continue
            if len(s["cats"]) > 1:
                stats["comparison_rows_skipped"] += 1
                unresolved.append({"page": pno, "line_no": i, "kind": "COMPARISON_ROW_SKIPPED",
                                   "detail": "row carries categories for two years; not used as a label",
                                   "original_text": ln.strip()})
                continue
            # wrapped names: long name cells continue on extra lines in the same column, above the row
            # (RJ 2025: 'SAWAI' / 'MADHOPU' above 'R') or below it (RJ 2023: 'SAWAI' row, 'MADHOPUR' below); each gap
            # between rows is assigned by assign_wrapped_fragments. Only rows that carry district and unit are joined;
            # in one-name-cell tables a bare line above is either a serial-numbered section heading or a prefix.
            above, below = wraps.get(i, ([], []))
            joined = []
            for pos, parts in _cell_parts(names, above, below):
                if len(parts) > 1:
                    text, how = join_wrapped(parts, mode, doc.get("_official_names"))
                    joined.append((pos, text))
                    flags += ["NAME_JOINED_FROM_WRAPPED_LINE", how]
                else:
                    joined.append((pos, parts[0]))
            if above or below:
                ln = " / ".join([lines[j - 1].strip() for j, _ in above] + [ln.strip()]
                                + [lines[j - 1].strip() for j, _ in below])
            names = joined
            if len(names) >= 2:
                row_district, unit = names[0][1], " ".join(t for _, t in names[1:])
                if len(names) > 2:
                    flags.append("NAME_SPLIT_BY_POSITION")
            else:
                # a separate variable: the section district (above) must survive to the next page
                row_district, unit = ctx_district, names[0][1]
                if i in prefixes:
                    fl, ptext = prefixes[i]
                    unit, how = join_wrapped([ptext, unit], "word", doc.get("_official_names"))
                    flags += ["NAME_JOINED_FROM_WRAPPED_LINE", how]
                    ln = lines[fl - 1].strip() + " / " + ln.strip()
                if row_district is None:
                    flags.append("DISTRICT_NOT_FOUND_ON_PAGE")
                else:
                    flags.append("DISTRICT_FROM_SECTION_HEADER")
            if len(unit.split()) > MAX_UNIT_NAME_WORDS:
                # running text that happens to end in a category word, not a table row (longest real name: 6 words)
                stats["prose_lines_skipped"] += 1
                unresolved.append({"page": pno, "line_no": i, "kind": "PROSE_LINE_SKIPPED",
                                   "detail": f"name cell has {len(unit.split())} words; not used as a label",
                                   "original_text": ln.strip()})
                continue
            rec = base_record(doc, pno, i, state, s["state_text"], row_district, unit, s["unit_type"], s["cats"][0][1],
                              flags, ln, "STATE_REPORT_UNIT_TABLE")
            rec["source_row_number"] = s["serial"]
            if s["cats"][0][1].strip() in CATEGORY_CODES:
                rec["flags"].append("CATEGORY_PRINTED_AS_CODE")
            nums = [t for _, t in s["nums"]]
            rec["numeric_cells"] = nums
            if len(nums) == width and all(parse_number(x) is not None for x in nums):
                if cols["confirmed"] or has_soe_header:
                    rec["stage_of_extraction_pct"] = parse_number(nums[cols["soe"]])
                    if not cols["confirmed"]:
                        rec["flags"].append("SOE_BY_HEADER_POSITION_NOT_CROSS_CHECKED")
                if cols["extraction"] is not None:
                    rec["annual_groundwater_extraction"] = parse_number(nums[cols["extraction"]])
                if cols["extractable"] is not None:
                    rec["annual_extractable_resource"] = parse_number(nums[cols["extractable"]])
                if cols["recharge"] is not None:
                    rec["annual_groundwater_recharge"] = parse_number(nums[cols["recharge"]])
                if integers:
                    rec["flags"].append("VALUES_PRINTED_AS_INTEGERS")
            else:
                rec["flags"].append("NUMERIC_CELLS_IRREGULAR_VALUES_NOT_ASSIGNED")
            if rec["official_category"] is None:
                rec["flags"].append("CATEGORY_NOT_RECOGNISED")
                rec["extraction_status"] = "UNRESOLVED"
                unresolved.append({"page": pno, "line_no": i, "kind": "CATEGORY_NOT_RECOGNISED",
                                   "detail": f"category text {s['cats'][0][1]!r}", "original_text": ln.strip()})
            band = project_band(rec["stage_of_extraction_pct"])
            if band and rec["official_category"] in ("Safe", "Semi-Critical", "Critical", "Over-Exploited") \
                    and band != rec["official_category"]:
                rec["flags"].append(f"CATEGORY_DIFFERS_FROM_SOE_BAND({band})")
            recs.append(rec)
            stats["unit_rows"] += 1
    return recs, unresolved, dict(stats)


# ---------------------------------------------------------------------- common
def base_record(doc, page, line_no, state, state_text, district, unit, utype, cat_text, flags, line, layout) -> dict:
    cat = norm_category(cat_text)
    return {
        "record_id": f"{doc['doc_id']}:p{page}:l{line_no}",
        "doc_id": doc["doc_id"], "table_ref": layout, "page": page, "line_no": line_no,
        "state": state, "state_original": state_text, "district": district, "district_normalized": normalize_name(district),
        "assessment_unit_name": unit, "assessment_unit_name_normalized": normalize_name(unit),
        "assessment_unit_type": utype, "assessment_unit_id": None,
        "assessment_year": doc["assessment_year"], "official_category": cat, "category_original": cat_text,
        "stage_of_extraction_pct": None, "annual_extractable_resource": None, "annual_groundwater_extraction": None,
        "annual_groundwater_recharge": None,
        "record_level": "ASSESSMENT_UNIT",
        "extraction_method": f"xpdf pdftotext -table; {layout} layout parser; page {page} line {line_no}",
        "extraction_status": "EXTRACTED", "flags": list(flags), "original_record": line.rstrip(),
    }


def extract_document(doc: dict, row, text_dir: Path, cfg: dict) -> dict:
    n = row["pages"] or 0
    pages = [(text_dir / f"page_{i:04d}.txt").read_text(encoding="utf-8") for i in range(1, n + 1)]
    with_text = sum(1 for t in pages if t.strip())
    out = {"records": [], "unresolved": [], "has_unit_level": "NO", "has_categories": "UNKNOWN",
           "has_soe_pct": "UNKNOWN", "status": "NOT_EXTRACTED", "note": ""}
    if with_text == 0:
        out.update(status="NO_TEXT_LAYER", has_categories="UNKNOWN (scanned)", has_soe_pct="UNKNOWN (scanned)",
                   note=f"{n} scanned pages without a text layer; OCR is not available locally, nothing extracted")
        out["unresolved"].append({"page": None, "line_no": None, "kind": "SCANNED_DOCUMENT",
                                  "detail": out["note"], "original_text": None})
        return out
    if doc["kind"] == "national_blockwise_categorization":
        for pno, t in enumerate(pages, 1):
            r, u = parse_list_page(t, pno, doc)
            out["records"] += r
            out["unresolved"] += u
        out.update(has_unit_level="YES", has_categories="YES", has_soe_pct="NO",
                   status="EXTRACTED" if out["records"] else "NO_FOUR_STATE_ROWS",
                   note="national category list (no stage-of-extraction values); unit type not stated in the list")
        for r in out["records"]:
            r["assessment_unit_type"] = None
            r["flags"].append("UNIT_TYPE_NOT_STATED_IN_SOURCE")
        return out
    if doc["kind"] in ("national_report", "national_appendices"):
        out.update(status="NO_UNIT_TABLE_EXTRACTED", has_unit_level="NO (state and district aggregates only)",
                   has_categories="AGGREGATE COUNTS ONLY", has_soe_pct="STATE/DISTRICT LEVEL ONLY",
                   note="national compilation: unit-level categories are taken from the national block-wise lists "
                        "and state reports; this document is kept as provenance for state and district aggregates")
        return out
    if doc["kind"] == "state_leaflet":
        out.update(status="NO_UNIT_TABLE_EXTRACTED", has_unit_level="NO", has_categories="NO", has_soe_pct="NO",
                   note="short state leaflet (summary and quality); no assessment-unit table; kept as provenance")
        return out
    recs, unres, info = parse_state_report(pages, doc)
    out["records"], out["unresolved"] = recs, unres
    if recs:
        with_soe = sum(1 for r in recs if r["stage_of_extraction_pct"] is not None)
        out.update(has_unit_level="YES", has_categories="YES", has_soe_pct=f"YES ({with_soe}/{len(recs)} rows)",
                   status="EXTRACTED", note=f"state report unit tables; {info}")
    else:
        out.update(has_unit_level="NO (not found)", has_categories="SEE DOCUMENT", has_soe_pct="NO (not found)",
                   status="NO_UNIT_TABLE_FOUND", note=f"no unit-level category rows found; {info}")
    return out
