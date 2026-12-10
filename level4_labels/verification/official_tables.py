"""Parsers for two National-Compilation tables used as second, independent official evidence.

1. Named-unit annexure ("CATEGORIZATION of ASSESSMENT UNITS, <year>" / <STATE>): per district, the NAMES of the
   Semi-Critical, Critical and Over-Exploited assessment units. A unit not named there is, in that publication,
   neither Semi-Critical, Critical nor Over-Exploited.
2. District-wise table ("DYNAMIC GROUND WATER RESOURCES OF INDIA, <year>" / <State>; columns Name of District,
   Total No., Safe, Semi-Critical, Critical, Over-Exploited, Saline as (No., %) pairs): category COUNTS per district.

Both are page-layout parsers over pdftotext -table output. Columns are located from the page's own header line; a
value is assigned to the header column whose start is nearest. Nothing is inferred: a cell that cannot be placed is
reported in `problems`.
"""
from __future__ import annotations

import re
import unicodedata

CATS4 = ("Semi-Critical", "Critical", "Over-Exploited")
ALL_CATS = ("Safe", "Semi-Critical", "Critical", "Over-Exploited", "Saline")


def key(s: str | None) -> str:
    """Comparison key: ASCII upper-case letters and digits only (case, spacing, punctuation and '_' ignored)."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().upper().replace("&", "AND")
    return re.sub(r"[^A-Z0-9]", "", s)


def cells(line: str) -> list[tuple[int, str]]:
    """(start column, text) of the cells of a -table line; cells are separated by two or more spaces."""
    return [(m.start(), m.group(0).strip()) for m in re.finditer(r"\S+(?: \S+)*", line)]


def page_state(lines: list[str], match_state) -> dict | None:
    """The state named on its own line within the first 8 non-empty lines of a page."""
    seen = 0
    for ln in lines:
        if not ln.strip():
            continue
        seen += 1
        if seen > 8:
            break
        t = ln.strip()
        if re.search(r"(?i)compilation|resources|categori|assessment|quality|india", t):
            continue
        m = match_state(t)
        if m:
            return m
    return None


# --------------------------------------------------------------------------- named-unit annexure
ANNEX_TITLE = re.compile(r"(?i)categori[sz]ation\s+of\s+assessment\s+units?\b")
ANNEX_HEADER = re.compile(r"(?i)name\s+of\s+semi.?critical")


def parse_named_annexure(pages: list[str], match_state) -> tuple[list[dict], list[dict]]:
    """Rows {page, line_no, state, district, category, unit_name, wrapped}; and problems.

    A district continues across a page break while the state is unchanged; a district-column cell without its own
    serial number continues the district name of the line above; adjacent name cells of one column on one line are one
    name; a name cell without a serial number continues the previous name of its column."""
    out, problems = [], []
    district, last, prev_state, dist_rows = None, {}, None, []
    for pno, text in enumerate(pages, 1):
        lines = text.split("\n")
        if not ANNEX_TITLE.search("\n".join(lines[:8])):
            continue
        hdr_i = next((i for i, ln in enumerate(lines) if ANNEX_HEADER.search(ln)), None)
        if hdr_i is None:
            continue
        st = page_state(lines[:hdr_i], match_state)
        if st is None:
            problems.append({"page": pno, "line_no": hdr_i + 1, "problem": "STATE_NOT_IDENTIFIED", "text": ""})
            continue
        if st["name"] != prev_state:
            district, last, dist_rows = None, {}, []
        prev_state = st["name"]
        hdr = lines[hdr_i]
        pos = {
            "Semi-Critical": re.search(r"(?i)name\s+of\s+semi", hdr).start(),
            "Critical": re.search(r"(?i)name\s+of\s+critical", hdr).start(),
            "Over-Exploited": re.search(r"(?i)name\s+of\s+over", hdr).start(),
        }
        dist_start = re.search(r"(?i)name\s+of\s+district", hdr).start()
        first_cat = min(pos.values())
        prev_dist_line = None
        for i in range(hdr_i + 1, len(lines)):
            ln = lines[i]
            if re.search(r"(?i)abstract|total\s+no", ln):
                break
            cs = [(p, t) for p, t in cells(ln) if not re.fullmatch(r"(?i)assessment\s+units?", t)]
            if not cs:
                continue
            if len(cs) == 1 and re.fullmatch(r"\d{1,4}", cs[0][1]) and cs[0][0] > 40:
                continue                                                 # page number
            serial_pos = [p for p, t in cs if re.fullmatch(r"\d{1,4}\.?", t)]
            names = [(p, t) for p, t in cs if not re.fullmatch(r"\d{1,4}\.?", t)]
            placed = []                                                  # (category, text) in line order
            for p, t in names:
                if p < first_cat - 4:
                    if p >= dist_start - 4:
                        if any(sp < dist_start - 1 for sp in serial_pos):
                            district, last, dist_rows = t, {}, []
                        elif district is not None and prev_dist_line is not None and i - prev_dist_line <= 3:
                            district += " " + t                          # wrapped district name
                            for row_ in dist_rows:                       # rows already emitted under it
                                row_["district"] = district
                        else:
                            district, last, dist_rows = t, {}, []
                        prev_dist_line = i
                    else:
                        problems.append({"page": pno, "line_no": i + 1, "problem": "CELL_LEFT_OF_DISTRICT", "text": t})
                    continue
                cat = min(pos, key=lambda c: abs(pos[c] - p))
                if abs(pos[cat] - p) > 14:
                    if placed and p > pos[placed[-1][0]]:                # 'Purasawalkam -  Perambur-I': one name
                        placed[-1][1]["unit_name"] += " " + t
                        continue
                    problems.append({"page": pno, "line_no": i + 1, "problem": "CELL_NOT_UNDER_A_HEADER", "text": t})
                    continue
                has_serial = any(pos[cat] - 16 <= sp < p for sp in serial_pos)
                if placed and placed[-1][0] == cat:                      # 'Sri  Hargobindpur': one name
                    placed[-1][1]["unit_name"] += " " + t
                    continue
                if not has_serial and cat in last:                       # wrapped continuation of the previous name
                    last[cat]["unit_name"] += " " + t
                    last[cat]["wrapped"] = True
                    continue
                if district is None:
                    problems.append({"page": pno, "line_no": i + 1, "problem": "NO_DISTRICT", "text": t})
                    continue
                row = {"page": pno, "line_no": i + 1, "state": st["name"], "district": district, "category": cat,
                       "unit_name": t, "wrapped": False}
                out.append(row)
                dist_rows.append(row)
                last[cat] = row
                placed.append((cat, row))
    return out, problems


# --------------------------------------------------------------------------- district-wise counts
DIST_TITLE = re.compile(r"(?i)dynamic\s+ground\s+water\s+resources\s+of\s+india")
DIST_HEADER = re.compile(r"(?i)name\s+of\s+district\s+total")


def parse_district_tables(pages: list[str], match_state) -> tuple[list[dict], list[dict]]:
    """Rows {page, line_no, state, district, total, count_<cat>..., pct_ok}; the state's Total row has district
    '__TOTAL__'."""
    out, problems = [], []
    for pno, text in enumerate(pages, 1):
        lines = text.split("\n")
        if not DIST_TITLE.search("\n".join(lines[:6])):
            continue
        hdr_i = next((i for i, ln in enumerate(lines[:20]) if DIST_HEADER.search(ln)), None)
        if hdr_i is None:
            continue
        st = page_state(lines[:hdr_i], match_state)
        if st is None:
            problems.append({"page": pno, "line_no": hdr_i + 1, "problem": "STATE_NOT_IDENTIFIED", "text": ""})
            continue
        hdr = lines[hdr_i]
        pos = {}
        for cat, rx in (("Safe", r"\bSafe\b"), ("Semi-Critical", r"(?i)semi"), ("Over-Exploited", r"(?i)over"),
                        ("Saline", r"(?i)saline")):
            m = re.search(rx, hdr)
            if m:
                pos[cat] = m.start()
        m = re.search(r"(?i)(?<![a-z\- ])critical", hdr) or next(
            (mm for mm in re.finditer(r"(?i)critical", hdr) if not re.search(r"(?i)semi[\s\-]?$", hdr[:mm.start()])), None)
        if m:
            pos["Critical"] = m.start()
        if len(pos) < 4:
            problems.append({"page": pno, "line_no": hdr_i + 1, "problem": "HEADER_COLUMNS_NOT_FOUND", "text": hdr.strip()})
            continue
        for i in range(hdr_i + 1, len(lines)):
            ln = lines[i]
            m = re.match(r"^\s*(\d{1,3})?\s*([A-Za-z][A-Za-z .()&'\-/]*?)\s{2,}(\d+)(\s.*)?$", ln)
            if not m:
                continue
            name = m.group(2).strip()
            if not m.group(1) and not re.fullmatch(r"(?i)total", name):
                continue
            total = int(m.group(3))
            rest0 = m.end(3)
            nums = [(rest0 + mm.start(), mm.group(0)) for mm in re.finditer(r"\d+(?:\.\d+)?", ln[rest0:])]
            counts, flags = {c: 0 for c in ALL_CATS}, []
            if len(nums) % 2:
                flags.append("ODD_CELLS")
            for j in range(0, len(nums) - 1, 2):
                (p, v), (_, pct) = nums[j], nums[j + 1]
                if "." in v:
                    flags.append("COUNT_NOT_INTEGER")
                    continue
                cat = min(pos, key=lambda c: abs(pos[c] - p))
                if total and abs(int(v) / total * 100 - float(pct)) > 0.6:
                    flags.append("PERCENT_MISMATCH")
                counts[cat] += int(v)
            if sum(counts.values()) != total:
                flags.append("COUNTS_NOT_EQUAL_TOTAL")
            out.append({"page": pno, "line_no": i + 1, "state": st["name"],
                        "district": "__TOTAL__" if re.fullmatch(r"(?i)total", name) else name, "total": total,
                        **{f"count_{c}": counts[c] for c in ALL_CATS}, "flags": ";".join(flags)})
    return out, problems
