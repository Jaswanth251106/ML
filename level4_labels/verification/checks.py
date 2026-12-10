"""Re-verification checks of the nationwide label database. See __init__ for what is read and written.

Checks (each writes its own CSV under independent_verification/):
  provenance        every source document of a record: file present, sha256 recomputed = inventory = record; host
                    cgwb.gov.in; text-cache stamp sha256 = file sha256.
  source_rows       EVERY record: its cited PDF page/line (text cache) contains the unit name, a category word that
                    maps to the record's category, and the district (same line, the 3 lines above, or above on page).
  annexure          per assessment year: names of Semi-Critical / Critical / Over-Exploited units in the National
                    Compilation annexure vs the national-list records of that year (unit level, second publication).
  district_tables   per year: category counts per district in the National Compilation district tables vs the list.
  state_year        180 recent state-years (+ 2017): counts, quality columns and a PASS/FAIL/... result.
  four_state_dedup  every M6 baseline row: where it went and why.
  conflicts         Rajasthan 2023 and Assam 2025 evidence.
  historical        2017 checks.
  eligibility       per recent primary record: independent evidence and a re-verified eligibility.
"""
from __future__ import annotations

import collections
import csv
import hashlib
import json
import re
import unicodedata
from pathlib import Path

from level4_labels.nationwide.states import match_state     # LGD state table + spelling aliases (lookup only)

from .official_tables import ALL_CATS, CATS4, key, parse_district_tables, parse_named_annexure

NAT = "data/processed/groundwater_labels/nationwide"
AUD = "data/audit/labels_nationwide"
OUT = AUD + "/independent_verification"
TEXT_DIRS = ("data/interim/official_groundwater_assessments/nationwide_text",
             "data/interim/official_groundwater_assessments/text")
RECENT = (2020, 2022, 2023, 2024, 2025)
# National Compilation of each assessment year (catalogue titles in official_document_inventory.csv)
COMPILATION = {2020: "CGWB-NAT-2020", 2022: "CGWB-NAT-2022", 2023: "PNM1141", 2024: "CGWB-NAT-2024",
               2025: "CGWB-NAT-2025"}
LIST_DOC = {2020: "CGWB-BLOCK-2020", 2022: "CGWB-BLOCK-2022", 2023: "CGWB-BLOCK-2023", 2024: "CGWB-BLOCK-2024",
            2025: "CGWB-BLOCK-2025", 2017: "PNM299"}

ALT_UNIT_TYPES = {"FIRKA"}               # a printed unit type that is not the National Compilation's for the state-year
ABBREV = {"C": "Critical", "S": "Safe", "SC": "Semi-Critical", "OE": "Over-Exploited"}
CAT_WORD = {"SAFE": "Safe", "SEMICRITICAL": "Semi-Critical", "SC": "Semi-Critical", "CRITICAL": "Critical",
            "OVEREXPLOITED": "Over-Exploited", "OVEREXPLOITE": "Over-Exploited", "OE": "Over-Exploited",
            "OVEREXPLOIT": "Over-Exploited", "OVEREXPOITED": "Over-Exploited", "OVEREXP": "Over-Exploited",
            "SALINE": "Saline", "SALINITY": "Saline"}

KEEP = ("record_id", "assessment_year", "cohort", "state_name", "district_name", "district_lgd_code",
        "district_identity_status", "assessment_unit_name_original", "assessment_unit_type",
        "official_assessment_unit_id", "unit_identity_status", "geometry_status", "assessment_series", "source_family",
        "category_original", "category_normalized", "extraction_stage_percent", "source_document_id", "source_page",
        "source_sha256", "source_url", "validation_status", "state_year_reconciliation", "duplicate_group_id",
        "duplicate_group_size", "primary_record", "primary_eligibility", "m6_primary_record", "conflict_resolution",
        "record_origin")


# --------------------------------------------------------------------------- io helpers
def read_csv(path: Path, keep=None):
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            yield {k: r[k] for k in keep} if keep else r


def write_csv(path: Path, rows: list[dict], cols: list[str] | None = None) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = cols or (list(rows[0].keys()) if rows else ["empty"])
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: (";".join(map(str, v)) if isinstance(v, (list, tuple, set)) else v) for k, v in r.items()})
    return len(rows)


class TextCache:
    """Pages of a document's pdftotext cache, located by doc_id; the stamp's sha256 is returned for provenance."""

    def __init__(self, root: Path):
        self.root, self._c = root, {}

    def dir(self, doc: str) -> Path | None:
        for d in TEXT_DIRS:
            p = self.root / d / doc
            if (p / "_source.json").is_file():
                return p
        return None

    def stamp(self, doc: str) -> dict | None:
        d = self.dir(doc)
        return json.loads((d / "_source.json").read_text(encoding="utf-8")) if d else None

    def pages(self, doc: str) -> list[str] | None:
        if doc not in self._c:
            if len(self._c) > 3:                       # bounded: at most 4 documents' text in memory
                self._c.pop(next(iter(self._c)))
            d = self.dir(doc)
            if d is None:
                self._c[doc] = None
            else:
                n = json.loads((d / "_source.json").read_text(encoding="utf-8"))["pages"]
                self._c[doc] = [(d / f"page_{i:04d}.txt").read_text(encoding="utf-8") for i in range(1, n + 1)]
        return self._c[doc]


def page_line(record_id: str) -> tuple[int, int] | None:
    m = re.search(r":p(\d+):l(\d+)", record_id)
    return (int(m.group(1)), int(m.group(2))) if m else None


def year(r) -> int:
    return int(r["assessment_year"])


# --------------------------------------------------------------------------- loading (compact: low RAM)
class Rec:
    """One source record with only the KEEP fields, stored in slots (about a fifth of a dict's memory)."""
    __slots__ = KEEP

    def __init__(self, row: dict):
        for k in KEEP:
            setattr(self, k, row[k])

    def __getitem__(self, k):
        return getattr(self, k)


def load_records(root: Path) -> list[Rec]:
    return [Rec(r) for r in read_csv(root / NAT / "corrected_labels.csv")]


class RamGuard:
    """Available physical memory (the measure the collectors' guards use). Abort before it gets near their limit."""

    def __init__(self, start_mib: float, abort_mib: float):
        self.start_mib, self.abort_mib = start_mib, abort_mib

    @staticmethod
    def available() -> float | None:
        try:
            from collection_parallel.procs import free_ram_mib
            return free_ram_mib()
        except Exception:                                    # pragma: no cover - non-Windows
            return None

    def check(self, where: str, start: bool = False) -> None:
        a = self.available()
        need = self.start_mib if start else self.abort_mib
        if a is not None and a < need:
            raise MemoryError(f"RAM guard at {where}: {a:.0f} MiB available < {need:.0f} MiB; deferred so the "
                              f"live collectors keep their 1024 MiB margin")


# --------------------------------------------------------------------------- 1 provenance
def provenance(root: Path, recs: list[dict], tc: TextCache) -> tuple[list[dict], dict]:
    inv = {r["doc_id"]: r for r in read_csv(root / NAT / "official_document_inventory.csv")}
    used = collections.Counter(r["source_document_id"] for r in recs)
    rec_sha = {}
    for r in recs:
        rec_sha.setdefault(r["source_document_id"], set()).add(r["source_sha256"])
    out = []
    for doc in sorted(used):
        i = inv.get(doc)
        row = {"doc_id": doc, "records": used[doc], "in_inventory": "YES" if i else "NO"}
        if i:
            fp = root / i["file_path"] if i["file_path"] else None
            h = hashlib.sha256()
            if fp and fp.is_file():
                with open(fp, "rb") as f:
                    for b in iter(lambda: f.read(1 << 20), b""):
                        h.update(b)
                sha = h.hexdigest()
            else:
                sha = ""
            st = tc.stamp(doc) or {}
            host = re.sub(r"^https?://([^/]+).*$", r"\1", i["source_url"] or "")
            row.update({"title": i["title"], "kind": i["kind"], "inventory_year": i["assessment_year"],
                        "file_path": i["file_path"], "file_present": "YES" if sha else "NO", "sha256_recomputed": sha,
                        "sha_equals_inventory": sha == i["sha256"], "sha_equals_records": rec_sha[doc] == {sha},
                        "text_stamp_sha_equals": st.get("sha256") == sha, "source_host": host,
                        "host_official": host.endswith("cgwb.gov.in"), "source_url": i["source_url"]})
            row["result"] = "PASS" if all(row[k] is True for k in ("sha_equals_inventory", "sha_equals_records",
                                                                   "text_stamp_sha_equals", "host_official")) else "FAIL"
        else:
            row["result"] = "FAIL"
        out.append(row)
    return out, {"documents": len(out), "pass": sum(r["result"] == "PASS" for r in out)}


# --------------------------------------------------------------------------- 2 source rows
def cat_in_line(text: str) -> list[str]:
    """Category words of a line; a two-word form ('Semi Critical', 'Over Exploited') counts once."""
    w = re.findall(r"[A-Za-z_\-]+", text)
    found, i = [], 0
    while i < len(w):
        if i + 1 < len(w) and key(w[i] + w[i + 1]) in CAT_WORD and key(w[i]) in ("SEMI", "OVER"):
            found.append(CAT_WORD[key(w[i] + w[i + 1])])
            i += 2
            continue
        if key(w[i]) in CAT_WORD:
            found.append(CAT_WORD[key(w[i])])
        i += 1
    return found


def unit_in(u: str, text: str) -> bool:
    """Unit key inside the text key; or every word of the unit present; or the key split once into two pieces
    (>= 2 characters each) that are both present (a name broken across table columns)."""
    k = key(text)
    if not u:
        return False
    if u in k:
        return True
    return any(len(u[:i]) >= 2 and u[:i] in k and u[i:] in k and (len(u[i:]) >= 2 or len(u[:i]) >= 5)
               for i in range(2, len(u)))


def source_rows(recs: list[dict], tc: TextCache) -> tuple[list[dict], dict]:
    res = {}
    by_doc = collections.defaultdict(list)
    for r in recs:
        by_doc[r["source_document_id"]].append(r)
    for doc, rs in by_doc.items():
        pages = tc.pages(doc)
        for r in rs:
            pl = page_line(r["record_id"])
            st = {"record_id": r["record_id"], "unit": "NOT_FOUND", "category": "NOT_FOUND", "district": "NOT_FOUND"}
            if pages is None or pl is None or pl[0] > len(pages):
                st["result"] = "SOURCE_LINE_UNAVAILABLE"
                res[r["record_id"]] = st
                continue
            lines = pages[pl[0] - 1].split("\n")
            li = pl[1] - 1
            line = lines[li] if li < len(lines) else ""
            win = " ".join(lines[max(0, li - 3): li + 3])
            u = key(r["assessment_unit_name_original"])
            words = [key(x) for x in re.split(r"[\s/(),\-]+", r["assessment_unit_name_original"]) if key(x)]
            if unit_in(u, line):
                st["unit"] = "LINE"
            elif unit_in(u, win) or (words and all(x in key(win) for x in words)):
                st["unit"] = "WINDOW"
            cats = cat_in_line(line)
            ck = key(r["category_original"])
            if not cats and ABBREV.get(ck) and re.search(rf"(?<!\S){re.escape(r['category_original'].strip())}(?!\S)", line):
                cats = [ABBREV[ck]]                                       # 'C' / 'S' column abbreviations
            if not cats:                                                  # category glued to the name
                lk = key(line)
                cats = [v for w, v in CAT_WORD.items() if len(w) >= 4 and lk.endswith(w)][:1]
            near = cats or [c for j in (li + 1, li - 1, li + 2) if 0 <= j < len(lines) for c in cat_in_line(lines[j])]
            if r["category_normalized"] in cats:
                st["category"] = "LINE"
            elif r["category_normalized"] in near:
                st["category"] = "WINDOW"
            elif cats:
                st["category"] = "DIFFERENT:" + "/".join(cats)
            d = key(r["district_name"])
            d1 = key(r["district_name"].split()[0]) if r["district_name"].split() else ""
            if d and d in key(line):
                st["district"] = "LINE"
            elif len(d1) >= 5 and d1 in key(line):
                st["district"] = "LINE_FIRST_WORD"                        # name wrapped/truncated in a narrow cell
            elif d and (d in key(win) or unit_in(d, win)):
                st["district"] = "WINDOW"
            elif d and d in key(" ".join(lines[:li])):
                st["district"] = "ABOVE_ON_PAGE"
            elif d and any(d in key(" ".join(pages[p].split("\n"))) for p in range(max(0, pl[0] - 4), pl[0] - 1)):
                st["district"] = "PREVIOUS_PAGES"
            st["result"] = ("PASS" if st["unit"] != "NOT_FOUND" and st["category"] in ("LINE", "WINDOW")
                            and st["district"] != "NOT_FOUND" else "FAIL")
            res[r["record_id"]] = st
    s = collections.Counter(v["result"] for v in res.values())
    return list(res.values()), dict(s)


# --------------------------------------------------------------------------- 3 annexure / 4 district tables
def edit1(a: str, b: str, k: int = 2) -> bool:
    """Levenshtein distance <= k (small k, short strings)."""
    if abs(len(a) - len(b)) > k:
        return False
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        if min(cur) > k:
            return False
        prev = cur
    return prev[-1] <= k


ROMAN = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5", "VI": "6", "VII": "7", "VIII": "8", "IX": "9", "X": "10"}


def nkey(s: str | None) -> tuple[str, str]:
    """(base key, trailing numeral) of a unit name; Roman and Arabic numerals compare equal."""
    toks = [t for t in re.split(r"[^A-Za-z0-9]+", (s or "").upper()) if t]
    num = ""
    if toks and (toks[-1] in ROMAN or toks[-1].isdigit()):
        num = ROMAN.get(toks[-1], toks[-1])
        toks = toks[:-1]
    return key("".join(toks)), num


def same_district(a: str, b: str) -> bool:
    a, b = key(a), key(b)
    return a == b or edit1(a, b) or (min(len(a), len(b)) >= 4 and (a in b or b in a))


def name_variant(a: str, b: str) -> bool:
    """Spelling variant: same trailing numeral and base keys within edit distance 2, or one base (>= 4 chars) a
    prefix of the other (printed names truncated in a narrow column)."""
    (ab, an), (bb, bn) = nkey(a), nkey(b)
    if an != bn or not ab or not bb:
        return False
    if ab == bb or edit1(ab, bb) or (min(len(ab), len(bb)) >= 4 and (ab.startswith(bb) or bb.startswith(ab))):
        return True
    ta, tb = (sorted(t for t in re.split(r"[^A-Z0-9]+", key_words(x)) if t and t not in ("AT", "AND")) for x in (a, b))
    return len(ta) > 1 and len(ta) == len(tb) and edit1("".join(ta), "".join(tb))      # word order differs


def key_words(s: str) -> str:
    return re.sub(r"[^A-Z0-9 ]", " ", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper())


def list_records(recs, yr):
    return [r for r in recs if year(r) == yr and r["source_family"] == "CGWB_NATIONAL_LIST"]


def annexure_check(recs, tc: TextCache, yr: int) -> tuple[list[dict], dict, list[dict]]:
    """Match every annexure name to a national-list record of the same state (exact key in the same district; else
    same unit key unique in the state; else a unique spelling variant in the same district with edit distance <= 2
    or one key a prefix of the other). Each list record that is non-Safe and matched nothing is LIST_ONLY."""
    pages = tc.pages(COMPILATION[yr])
    ann, probs = parse_named_annexure(pages, match_state) if pages else ([], [])
    L = list_records(recs, yr)
    by_state = collections.defaultdict(list)
    for r in L:
        by_state[r["state_name"]].append(r)
    out, used = [], set()
    for a in ann:
        cand = by_state.get(a["state"], [])
        ak, dk = key(a["unit_name"]), key(a["district"])
        how, m = None, [r for r in cand if key(r["assessment_unit_name_original"]) == ak and key(r["district_name"]) == dk]
        if len(m) == 1:
            how = "EXACT"
        else:
            m = [r for r in cand if key(r["assessment_unit_name_original"]) == ak]
            if len(m) == 1:
                how = "EXACT_NAME_OTHER_DISTRICT_SPELLING"
            else:
                m = [r for r in cand if r["record_id"] not in used and same_district(r["district_name"], a["district"])
                     and name_variant(r["assessment_unit_name_original"], a["unit_name"])]
                m = [r for r in m if r["category_normalized"] == a["category"]] or m
                how = "NAME_VARIANT_SAME_DISTRICT" if len(m) == 1 else None
        row = {"assessment_year": yr, "state": a["state"], "annexure_district": a["district"],
               "annexure_unit": a["unit_name"], "annexure_category": a["category"],
               "annexure_ref": f"{COMPILATION[yr]} PDF page {a['page']} line {a['line_no']}"}
        if how:
            r = m[0]
            used.add(r["record_id"])
            row.update({"list_record_id": r["record_id"], "list_district": r["district_name"],
                        "list_unit": r["assessment_unit_name_original"], "list_category": r["category_normalized"],
                        "match": how, "result": "AGREE" if r["category_normalized"] == a["category"] else "CATEGORY_DIFFERS"})
        else:
            row.update({"match": "AMBIGUOUS" if m else "NONE", "result": "ANNEXURE_UNIT_NOT_FOUND_IN_LIST"})
        out.append(row)
    for r in L:
        if r["record_id"] not in used and r["category_normalized"] in CATS4:
            out.append({"assessment_year": yr, "state": r["state_name"], "list_record_id": r["record_id"],
                        "list_district": r["district_name"], "list_unit": r["assessment_unit_name_original"],
                        "list_category": r["category_normalized"], "match": "NONE",
                        "result": "LIST_NON_SAFE_NOT_NAMED_IN_ANNEXURE"})
    stats = collections.Counter(o["result"] for o in out)
    stats["annexure_pages_states"] = len({a["state"] for a in ann})
    return out, dict(stats), [dict(p, doc=COMPILATION[yr]) for p in probs]


def district_check(recs, tc: TextCache, yr: int) -> tuple[list[dict], set]:
    pages = tc.pages(COMPILATION[yr])
    rows, _ = parse_district_tables(pages, match_state) if pages else ([], [])
    states_with = {r["state"] for r in rows}
    L = list_records(recs, yr)
    cnt = collections.defaultdict(collections.Counter)
    names = {}
    for r in L:
        k = (r["state_name"], key(r["district_name"]))
        cnt[k][r["category_normalized"]] += 1
        names[k] = r["district_name"]
    out, seen = [], set()
    for t in rows:
        if t["district"] == "__TOTAL__":
            continue
        k = (t["state"], key(t["district"]))
        how = "EXACT"
        if k not in cnt:
            v = [kk for kk in cnt if kk[0] == t["state"] and kk not in seen and (edit1(kk[1], k[1]) or (
                min(len(kk[1]), len(k[1])) >= 4 and (kk[1].startswith(k[1]) or k[1].startswith(kk[1]))))]
            k, how = (v[0], "NAME_VARIANT") if len(v) == 1 else (None, "NONE")
        lc = cnt.get(k, collections.Counter()) if k else collections.Counter()
        if k:
            seen.add(k)
        off = {c: t[f"count_{c}"] for c in ALL_CATS}
        lst = {c: lc.get(c, 0) for c in ALL_CATS}
        out.append({"assessment_year": yr, "state": t["state"], "table_district": t["district"],
                    "list_district": names.get(k, ""), "match": how, "official_total": t["total"],
                    "list_total": sum(lst.values()), **{f"official_{c}": off[c] for c in ALL_CATS},
                    **{f"list_{c}": lst[c] for c in ALL_CATS}, "table_flags": t["flags"],
                    "table_ref": f"{COMPILATION[yr]} PDF page {t['page']} line {t['line_no']}",
                    "result": ("AGREE" if off == lst and t["total"] == sum(lst.values()) else
                               "TABLE_ROW_UNPARSED" if t["flags"] else "DIFFERS")})
    for k in cnt:
        if k[0] in states_with and k not in seen:
            out.append({"assessment_year": yr, "state": k[0], "list_district": names[k], "match": "NONE",
                        "list_total": sum(cnt[k].values()), "result": "LIST_DISTRICT_NOT_IN_TABLE"})
    return out, states_with


# --------------------------------------------------------------------------- 5 official state totals (re-read)
def summary_rows(root: Path, tc: TextCache) -> dict:
    """(state, year) -> official counts. Taken from statewise_official_summaries.csv only after the cited PDF line is
    re-read from the text cache and every count re-found there as a (count, percent) pair consistent with the total."""
    out = {}
    for s in read_csv(root / NAT / "statewise_official_summaries.csv"):
        if not s["state"]:
            continue
        yr = int(s["assessment_year"])
        pages = tc.pages(s["doc_id"])
        line = pages[int(s["page"]) - 1].split("\n")[int(s["line_no"]) - 1] if pages else ""
        nums = re.findall(r"\d+(?:\.\d+)?", line)
        total = int(s["total_assessed_units"])
        pairs = [(int(nums[j]), float(nums[j + 1])) for j in range(len(nums) - 1) if "." not in nums[j]
                 and (j + 1 < len(nums))]
        counts = {c: int(s[f"count_{c}"]) for c in ALL_CATS}
        ok = str(total) in nums and sum(counts.values()) == total and all(
            v == 0 or any(a == v and abs(v / total * 100 - p) <= 0.6 for a, p in pairs) for v in counts.values())
        k = (s["state"], yr)
        cur = out.get(k)
        if cur and cur["doc"] == s["doc_id"]:                      # a state printed on two rows (e.g. DNH + Daman & Diu)
            cur["total"] += total
            for c in ALL_CATS:
                cur[c] += counts[c]
            cur["line"] = f"{cur['line']}+{s['line_no']}"
            cur["line_confirmed"] = cur["line_confirmed"] and ok
            continue
        rec = {"doc": s["doc_id"], "page": s["page"], "line": s["line_no"], "total": total, **counts,
               "line_confirmed": ok}
        if cur is None or (ok and not cur["line_confirmed"]):
            out[k] = rec
    return out


def state_year(recs, summ, ann_rows, dist_rows, src, conflicts_ids, lgd_states, dup=None) -> list[dict]:
    dup = dup or {}
    by = collections.defaultdict(list)
    for r in recs:
        by[(r["state_name"], year(r))].append(r)
    ann = collections.defaultdict(collections.Counter)
    for a in ann_rows:
        ann[(a["state"], a["assessment_year"])][a["result"]] += 1
        if a.get("annexure_category"):
            ann[(a["state"], a["assessment_year"])]["n_" + a["annexure_category"]] += 1
    dist = collections.defaultdict(collections.Counter)
    for d in dist_rows:
        dist[(d["state"], d["assessment_year"])][d["result"]] += 1
    ann_states = {(a["state"], a["assessment_year"]) for a in ann_rows if a.get("annexure_category")}
    out = []
    for st in lgd_states:
        for yr in RECENT + (2017,):
            rs = by.get((st, yr), [])
            lst = [r for r in rs if r["source_family"] == "CGWB_NATIONAL_LIST"]
            prim = [r for r in rs if r["primary_record"] == "YES"]
            lc = collections.Counter(r["category_normalized"] for r in lst)
            o = summ.get((st, yr))
            series_p = collections.Counter(r["assessment_series"] for r in prim)
            row = {"state": st, "assessment_year": yr, "cohort": "HISTORICAL" if yr == 2017 else "RECENT",
                   "total_source_records": len(rs), "national_list_records": len(lst),
                   "state_report_records": len(rs) - len(lst), "primary_records": len(prim),
                   "primary_series": " | ".join(f"{k}:{v}" for k, v in sorted(series_p.items())),
                   "four_class_primary": sum(r["category_normalized"] in ("Safe",) + CATS4 for r in prim),
                   "saline_primary": sum(r["category_normalized"] == "Saline" for r in prim),
                   "duplicate_source_records": sum(r["primary_record"] == "NO" and r["duplicate_group_size"] not in ("", "1")
                                                   and r["record_id"] not in conflicts_ids for r in rs),
                   "conflicting_records": sum(r["record_id"] in conflicts_ids for r in rs),
                   "primary_missing_unit_identity": sum(not r["unit_identity_status"].startswith("IDENTITY_VERIFIED") for r in prim),
                   "primary_missing_district_identity": sum(r["district_identity_status"] != "IDENTITY_VERIFIED" for r in prim),
                   "primary_missing_geometry": sum(r["geometry_status"] != "GEOMETRY_VERIFIED" for r in prim),
                   "source_row_check_fail": sum(src.get(r["record_id"], {}).get("result") != "PASS" for r in prim),
                   "duplicate_primaries_found": sum(r["record_id"] in dup for r in prim),
                   **{f"list_{c}": lc.get(c, 0) for c in ALL_CATS}}
            if o:
                row.update({"official_doc": f"{o['doc']} PDF page {o['page']} line {o['line']}",
                            "official_line_confirmed": o["line_confirmed"], "official_total": o["total"],
                            **{f"official_{c}": o[c] for c in ALL_CATS}})
            a, d = ann.get((st, yr), collections.Counter()), dist.get((st, yr), collections.Counter())
            row.update({"annexure_agree": a["AGREE"], "annexure_category_differs": a["CATEGORY_DIFFERS"],
                        "annexure_unit_not_in_list": a["ANNEXURE_UNIT_NOT_FOUND_IN_LIST"],
                        "list_non_safe_not_in_annexure": a["LIST_NON_SAFE_NOT_NAMED_IN_ANNEXURE"],
                        "district_rows_agree": d["AGREE"], "district_rows_differ": d["DIFFERS"] + d["LIST_DISTRICT_NOT_IN_TABLE"],
                        "district_rows_unparsed": d["TABLE_ROW_UNPARSED"]})
            # result
            notes = []
            if yr == 2017:
                row["result"] = "NOT_APPLICABLE" if not rs else "PARTIAL"
                row["result_reason"] = ("historical cohort: only national category totals exist (Table 1.2); no "
                                        "state-wise 2017 table parsed" if rs else "no 2017 records")
                out.append(row)
                continue
            if not o or not lst:
                row["result"] = "SOURCE_UNAVAILABLE" if not o else "FAIL"
                row["result_reason"] = "no official state-wise count" if not o else "official count but no list records"
                out.append(row)
                continue
            counts_eq = all(lc.get(c, 0) == o[c] for c in ALL_CATS) and len(lst) == o["total"]
            nonsafe = sum(o[c] for c in CATS4)
            unit_level_ok = (a["CATEGORY_DIFFERS"] == 0 and a["ANNEXURE_UNIT_NOT_FOUND_IN_LIST"] == 0
                             and a["LIST_NON_SAFE_NOT_NAMED_IN_ANNEXURE"] == 0)
            unit_level_done = (st, yr) in ann_states or nonsafe == 0
            if row["conflicting_records"] or not unit_level_ok:
                row["result"] = "CONFLICT"
                notes.append("official publications disagree on unit categories" if not unit_level_ok else
                             "national list vs state report disagreement (conflict groups)")
            elif not counts_eq:
                row["result"] = "FAIL"
                notes.append("list counts differ from the official state-wise table")
            else:
                row["result"] = "PASS"
                if not unit_level_done:
                    row["result"] = "PARTIAL"
                    notes.append("counts agree; no named-unit annexure parsed for this state-year")
                n_dup = row["duplicate_primaries_found"]
                if n_dup:
                    row["result"] = "PARTIAL"
                    notes.append(f"{n_dup} primary records duplicate a unit-year already primary under another "
                                 f"spelling (excluded by the re-verification)")
                if len(prim) - n_dup > o["total"]:
                    row["result"] = "PARTIAL"
                    notes.append(f"{len(prim) - n_dup} primary records for {o['total']} official units: a second unit "
                                 f"system is also primary ({row['primary_series']})")
                if not row["official_line_confirmed"]:
                    row["result"] = "PARTIAL"
                    notes.append("official line not re-confirmed")
                if row["source_row_check_fail"]:
                    row["result"] = "PARTIAL"
                    notes.append(f"{row['source_row_check_fail']} primary records failed the source-line check")
            row["result_reason"] = "; ".join(notes) or "category counts equal the official table; every named " \
                                                         "non-Safe unit agrees"
            out.append(row)
    return out


# --------------------------------------------------------------------------- 6 four-state deduplication
FOUR = ("Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu")


def four_state_dedup(root: Path, recs) -> tuple[list[dict], dict]:
    """Every M6 baseline row, traced. Two records are treated as the same unit-year only when: same assessment year and
    state; same district key; same unit key; and both documents carry the same number of units for that state-year
    (same unit system). Unit names alone are never enough. The result is compared with the nationwide grouping."""
    m6 = {r["record_id"]: r for r in read_csv(root / "data/processed/groundwater_labels/official_labels_corrected.csv",
                                              ("record_id", "state", "district", "assessment_unit_name",
                                               "assessment_year", "official_category", "source_doc_id",
                                               "duplicate_status"))}
    nw = {r["record_id"]: r for r in recs if r["state_name"] in FOUR and year(r) in RECENT + (2017,)}
    doc_count = collections.Counter((r["source_document_id"], r["state_name"], year(r)) for r in nw.values())
    groups = collections.defaultdict(list)
    for r in nw.values():
        k = (year(r), r["state_name"], key(r["district_name"]), key(r["assessment_unit_name_original"]),
             doc_count[(r["source_document_id"], r["state_name"], year(r))])
        groups[k].append(r)
    gid = {r["record_id"]: k for k, rs in groups.items() for r in rs}
    prim_in = {k: [r for r in rs if r["primary_record"] == "YES"] for k, rs in groups.items()}
    prim_sy = collections.defaultdict(list)
    for r in nw.values():
        if r["primary_record"] == "YES":
            prim_sy[(year(r), r["state_name"])].append(r)
    out = []
    for rid, m in m6.items():
        r = nw.get(rid)
        row = {"m6_record_id": rid, "state": m["state"], "assessment_year": m["assessment_year"],
               "district": m["district"], "unit": m["assessment_unit_name"], "m6_category": m["official_category"],
               "m6_source_doc": m["source_doc_id"], "m6_primary": "NO" if m["duplicate_status"].startswith("DUPLICATE") else "YES"}
        if r is None:
            row.update({"in_nationwide": "NO", "outcome": "MISSING_FROM_NATIONWIDE"})
            out.append(row)
            continue
        k = gid[rid]
        mates = [x for x in groups[k] if x["record_id"] != rid]
        p = prim_in[k]
        row.update({"in_nationwide": "YES", "nw_primary": r["primary_record"], "nw_category": r["category_normalized"],
                    "category_unchanged": r["category_normalized"] == m["official_category"],
                    "nw_group": r["duplicate_group_id"], "nw_validation": r["validation_status"],
                    "independent_group_size": len(groups[k]),
                    "independent_group_docs": " ".join(sorted({x["source_document_id"] for x in groups[k]})),
                    "units_in_doc_state_year": k[4],
                    "independent_primary": " ".join(x["record_id"] for x in p)})
        cats = {x["category_normalized"] for x in groups[k]}
        if r["record_id"] in {x["record_id"] for x in p}:
            row["outcome"] = "PRIMARY_KEPT"
        elif r["conflict_resolution"] == "UNRESOLVED":
            row["outcome"] = "QUARANTINED_CONFLICT"
        elif p and len(cats) == 1:
            row["outcome"] = "DUPLICATE_SAME_UNIT_YEAR_SAME_CATEGORY"
            row["kept_as"] = p[0]["record_id"]
        elif p:
            row["outcome"] = "DUPLICATE_CATEGORY_DIFFERS_FROM_PRIMARY"
            row["kept_as"] = p[0]["record_id"]
        elif r["primary_eligibility"].startswith("NOT_ELIGIBLE"):
            row["outcome"] = "NOT_PRIMARY_" + r["primary_eligibility"]
        else:
            # the document's unit count differs from the official one (e.g. RJ-2023: 309 rows for 302 units), so it
            # is a different publication of the same assessment: look for the same unit-year among the primaries
            pool = prim_sy.get((year(r), r["state_name"]), [])
            ku, kd = key(r["assessment_unit_name_original"]), key(r["district_name"])
            cand = [x for x in pool if key(x["assessment_unit_name_original"]) == ku and key(x["district_name"]) == kd]
            if not cand:
                cand = [x for x in pool if key(x["assessment_unit_name_original"]) == ku
                        and same_district(x["district_name"], r["district_name"])]
            if not cand:
                cand = [x for x in pool if same_district(x["district_name"], r["district_name"])
                        and name_variant(x["assessment_unit_name_original"], r["assessment_unit_name_original"])]
            if len(cand) == 1:
                row["kept_as"] = cand[0]["record_id"]
                row["outcome"] = ("SAME_UNIT_YEAR_PRIMARY_FROM_OTHER_PUBLICATION_SAME_CATEGORY"
                                  if cand[0]["category_normalized"] == r["category_normalized"] else
                                  "SAME_UNIT_YEAR_PRIMARY_FROM_OTHER_PUBLICATION_CATEGORY_DIFFERS")
            else:
                row["outcome"] = "NO_PRIMARY_FOUND_FOR_UNIT_YEAR" if not cand else "AMBIGUOUS_PRIMARY_FOR_UNIT_YEAR"
                row["nw_group_primary"] = " ".join(x["record_id"] for x in cand)
        out.append(row)
    s = collections.Counter((o["m6_primary"], o["outcome"]) for o in out)
    m6_unit_years = {gid[o["m6_record_id"]] for o in out if o["in_nationwide"] == "YES" and o["m6_primary"] == "YES"}
    summary = {f"{a}|{b}": v for (a, b), v in sorted(s.items())}
    summary["m6_primary_distinct_unit_years_independent_key"] = len(m6_unit_years)
    summary["m6_primary_rows_without_any_nationwide_primary_or_quarantine"] = sum(
        1 for o in out if o["m6_primary"] == "YES" and o["outcome"] in ("NO_PRIMARY_FOUND_FOR_UNIT_YEAR",
                                                                         "AMBIGUOUS_PRIMARY_FOR_UNIT_YEAR",
                                                                         "MISSING_FROM_NATIONWIDE"))
    summary["nationwide_primary_four_state_recent"] = sum(1 for r in nw.values() if r["primary_record"] == "YES"
                                                          and year(r) in RECENT)
    return out, summary


# --------------------------------------------------------------------------- 7 conflicts
GEC = [(70.0, "Safe"), (90.0, "Semi-Critical"), (100.0, "Critical"), (float("inf"), "Over-Exploited")]
GEC_REF = ("Stage of extraction <=70% Safe; >70-<=90% Semi-critical; >90-<=100% Critical; >100% Over-exploited "
           "(GEC-2015 criteria as printed in CGWB-NAT-2025 PDF page 43, section 2.1.1.11.1)")


def gec_category(stage: str) -> str | None:
    try:
        v = float(stage)
    except (TypeError, ValueError):
        return None
    return next(c for lim, c in GEC if v <= lim)


def conflicts(recs, ann_rows) -> list[dict]:
    out = []
    ann = {}
    for a in ann_rows:
        if a.get("list_record_id"):
            ann[a["list_record_id"]] = a
    groups = collections.defaultdict(list)
    for r in recs:
        if r["conflict_resolution"] == "UNRESOLVED":
            groups[r["duplicate_group_id"]].append(r)
    for g, rs in sorted(groups.items()):
        lst = [r for r in rs if r["source_family"] == "CGWB_NATIONAL_LIST"]
        a = ann.get(lst[0]["record_id"]) if lst else None
        if a is None and lst:
            a_cat = "not named in annexure (=> not SC/C/OE)"
        else:
            a_cat = a["annexure_category"] if a and a.get("annexure_category") else "not named in annexure (=> not SC/C/OE)"
        for r in rs:
            gc = gec_category(r["extraction_stage_percent"])
            out.append({"conflict_group": g, "state": r["state_name"], "assessment_year": r["assessment_year"],
                        "district": r["district_name"], "unit": r["assessment_unit_name_original"],
                        "record_id": r["record_id"], "source_document": r["source_document_id"],
                        "source_page": r["source_page"], "category_printed": r["category_original"],
                        "category_normalized": r["category_normalized"],
                        "stage_of_extraction_printed": r["extraction_stage_percent"],
                        "category_implied_by_printed_stage_under_GEC2015": gc or "",
                        "printed_category_consistent_with_printed_stage": "" if gc is None else gc == r["category_normalized"],
                        "national_compilation_annexure": f"{a_cat}" + (f" [{a['annexure_ref']}]" if a and a.get("annexure_ref") else ""),
                        "criteria_reference": GEC_REF})
    return out


# --------------------------------------------------------------------------- 8 historical 2017
TABLE_1_2 = {"doc": "CGWB-NAT-2024", "page": 29,
             "values": {"Safe": 4310, "Semi-Critical": 972, "Critical": 313, "Over-Exploited": 1186, "Saline": 100,
                        "total": 6881}}


def historical(recs, tc: TextCache) -> tuple[list[dict], dict]:
    h = [r for r in recs if year(r) == 2017]
    prim = [r for r in h if r["primary_record"] == "YES"]
    pages = tc.pages(TABLE_1_2["doc"]) or []
    page = pages[TABLE_1_2["page"] - 1] if len(pages) >= TABLE_1_2["page"] else ""
    found = {c: bool(re.search(rf"(?<![\d.]){v}(?![\d.])", page)) for c, v in TABLE_1_2["values"].items()}
    cnt = collections.Counter(r["category_normalized"] for r in prim)
    keys = collections.Counter((r["state_name"], key(r["district_name"]), key(r["assessment_unit_name_original"])) for r in prim)
    rec20 = collections.defaultdict(set)
    for r in recs:
        if year(r) == 2020 and r["source_family"] == "CGWB_NATIONAL_LIST":
            rec20[r["state_name"]].add(key(r["assessment_unit_name_original"]))
    by = collections.defaultdict(set)
    for r in prim:
        by[r["state_name"]].add(key(r["assessment_unit_name_original"]))
    rows = []
    for st in sorted(by):
        a, b = by[st], rec20.get(st, set())
        rows.append({"state": st, "units_2017": len(a), "units_2020_list": len(b),
                     "unit_name_jaccard_2017_2020": round(len(a & b) / len(a | b), 3) if a | b else "",
                     "compatibility": ("SAME_NAME_SET_LIKELY" if b and len(a & b) / len(a | b) >= 0.8 else
                                       "PARTLY_DIFFERENT_UNITS" if b and len(a & b) / len(a | b) >= 0.5 else
                                       "DIFFERENT_UNIT_SYSTEM_OR_REORGANISED"),
                     "note": "name overlap only; identity across years is not certified by this"})
    summary = {"records_2017": len(h), "primary_2017": len(prim), "cohort_values": sorted({r["cohort"] for r in h}),
               "source_documents": sorted({r["source_document_id"] for r in h}),
               "primary_category_counts": dict(cnt),
               "table_1_2_values": TABLE_1_2["values"], "table_1_2_values_found_on_page": found,
               "primary_plus_unresolved_equals_table_total": None,
               "duplicate_unit_keys_among_primaries": sum(v - 1 for v in keys.values() if v > 1),
               "any_2017_in_recent_training_candidates": None}
    return rows, summary


# --------------------------------------------------------------------------- 9 eligibility
def eligibility(recs, src, ann_rows, dist_rows, sy_rows, prev_ids: set, dup=None, pair=None) -> tuple[list[dict], dict]:
    dup, pair = dup or {}, pair or {}
    ann_by_list = {a["list_record_id"]: a for a in ann_rows if a.get("list_record_id")}
    sy = {(r["state"], r["assessment_year"]): r for r in sy_rows}
    dist = {}
    for d in dist_rows:
        if d.get("list_district"):
            dist[(d["state"], d["assessment_year"], key(d["list_district"]))] = d
    ann_states = {(a["state"], a["assessment_year"]) for a in ann_rows if a.get("annexure_category")}
    group_list = {}
    for r in recs:
        if r["source_family"] == "CGWB_NATIONAL_LIST" and r["duplicate_group_id"]:
            group_list.setdefault(r["duplicate_group_id"], r)
    out = []
    for r in recs:
        if r["primary_record"] != "YES" or year(r) not in RECENT:
            continue
        yr, st = year(r), r["state_name"]
        s = sy.get((st, yr), {})
        lr = r if r["source_family"] == "CGWB_NATIONAL_LIST" else (group_list.get(r["duplicate_group_id"])
                                                                   or pair.get(r["record_id"]))
        a = ann_by_list.get(lr["record_id"]) if lr else None
        cat = r["category_normalized"]
        if lr is None:
            unit_ev = "NO_NATIONAL_LIST_RECORD_IN_GROUP"
        elif lr["category_normalized"] != cat:
            unit_ev = "PRIMARY_DIFFERS_FROM_LIST"
        elif cat in CATS4:
            unit_ev = ("ANNEXURE_AGREES" if a and a["result"] == "AGREE" else
                       "ANNEXURE_DIFFERS" if a and a["result"] == "CATEGORY_DIFFERS" else "NOT_NAMED_IN_ANNEXURE")
        else:
            named = a is not None and a.get("annexure_category")
            unit_ev = ("ANNEXURE_NAMES_IT_NON_SAFE" if named else
                       "NOT_NAMED_CONSISTENT" if ((st, yr) in ann_states or sum(s.get(f"official_{c}", 0) or 0 for c in CATS4) == 0)
                       else "NO_ANNEXURE_FOR_STATE_YEAR")
        d = dist.get((st, yr, key(lr["district_name"]))) if lr else None
        dist_ev = d["result"] if d else "NO_DISTRICT_TABLE"
        sr = src.get(r["record_id"], {}).get("result", "NOT_CHECKED")
        reasons = []
        if r["record_id"] in dup:
            v = "EXCLUDED_" + dup[r["record_id"]]
            reasons.append("same unit-year is already primary from the state report (spelling differs)")
        elif r["conflict_resolution"] == "UNRESOLVED":
            v = "QUARANTINED_SOURCE_CONFLICT"
            reasons.append("national list and state report categories differ")
        elif unit_ev in ("ANNEXURE_DIFFERS", "NOT_NAMED_IN_ANNEXURE", "ANNEXURE_NAMES_IT_NON_SAFE", "PRIMARY_DIFFERS_FROM_LIST"):
            v = "QUARANTINED_SOURCE_CONFLICT"
            reasons.append(f"national list category {cat} vs National Compilation annexure: {unit_ev}")
        elif sr != "PASS":
            v = "NOT_VERIFIED"
            reasons.append(f"source-line check {sr}")
        elif lr is None and r["assessment_unit_type"].upper() in ALT_UNIT_TYPES:
            v = "VERIFIED_SOURCE_ROW_ALTERNATE_UNIT_SYSTEM" if cat != "Saline" else "VERIFIED_SALINE_ALTERNATE_UNIT_SYSTEM"
            reasons.append(f"the source prints unit type {r['assessment_unit_type']} (series {r['assessment_series']}), "
                           "not the National-Compilation unit system; the same territory is labelled by the national "
                           "list in that year")
        elif lr is None:
            v = "NOT_VERIFIED"
            reasons.append("state-report unit with no national-list counterpart (spelling or district differs, or the "
                           "unit is absent from the list); not corroborated by a second publication")
        elif s.get("result") in ("PASS", "PARTIAL", "CONFLICT") and unit_ev in ("ANNEXURE_AGREES", "NOT_NAMED_CONSISTENT") \
                and dist_ev in ("AGREE", "NO_DISTRICT_TABLE", "TABLE_ROW_UNPARSED", "DIFFERS", "LIST_DISTRICT_NOT_IN_TABLE"):
            if dist_ev == "DIFFERS" and cat == "Saline":
                v = "NOT_VERIFIED"
                reasons.append("district counts differ; Saline not confirmed at unit level")
            else:
                v = "VERIFIED_SALINE" if cat == "Saline" else "VERIFIED_FOUR_CLASS"
                if s.get("result") == "CONFLICT":
                    reasons.append("state-year has a quarantined unit; this unit's own category agrees in both publications")
        elif unit_ev == "NO_ANNEXURE_FOR_STATE_YEAR" and s.get("result") in ("PASS", "PARTIAL"):
            v = "VERIFIED_SALINE" if cat == "Saline" else "VERIFIED_FOUR_CLASS_COUNTS_ONLY"
            reasons.append("state counts agree; unit not individually corroborated")
        else:
            v = "NOT_VERIFIED"
            reasons.append(f"state-year {s.get('result')}; unit evidence {unit_ev}; district {dist_ev}")
        out.append({"record_id": r["record_id"], "state": st, "assessment_year": yr, "district": r["district_name"],
                    "assessment_unit": r["assessment_unit_name_original"], "category": cat,
                    "assessment_series": r["assessment_series"], "source_family": r["source_family"],
                    "source_document": r["source_document_id"], "source_page": r["source_page"],
                    "source_row_check": sr, "national_list_record": lr["record_id"] if lr else "",
                    "annexure_evidence": unit_ev, "annexure_ref": (a or {}).get("annexure_ref", ""),
                    "district_table_evidence": dist_ev, "district_table_ref": (d or {}).get("table_ref", ""),
                    "state_year_result": s.get("result", ""),
                    "previous_validation_status": r["validation_status"],
                    "previous_training_candidate": r["record_id"] in prev_ids,
                    "paired_list_record_by_spelling_variant": pair[r["record_id"]]["record_id"] if r["record_id"] in pair else "",
                    "verified_eligibility": v, "reason": "; ".join(reasons)})
    # conflict groups (no primary record): national-list record corroborated by the National Compilation annexure AND by
    # the dissenting state report's own printed stage of extraction (GEC-2015) -> resolvable, listed separately; the
    # precedence decision stays with the user, so these never enter the verified primary counts.
    groups = collections.defaultdict(list)
    for r in recs:
        if r["conflict_resolution"] == "UNRESOLVED" and year(r) in RECENT:
            groups[r["duplicate_group_id"]].append(r)
    for g, rs in sorted(groups.items()):
        lst = [r for r in rs if r["source_family"] == "CGWB_NATIONAL_LIST"]
        if len(lst) != 1:
            continue
        lr = lst[0]
        a = ann_by_list.get(lr["record_id"])
        ann_ok = bool(a and a["result"] == "AGREE")
        diss = [r for r in rs if r is not lr and r["category_normalized"] != lr["category_normalized"]]
        stage_ok = bool(diss) and all(gec_category(r["extraction_stage_percent"]) == lr["category_normalized"] for r in diss)
        out.append({"record_id": lr["record_id"], "state": lr["state_name"], "assessment_year": year(lr),
                    "district": lr["district_name"], "assessment_unit": lr["assessment_unit_name_original"],
                    "category": lr["category_normalized"], "assessment_series": lr["assessment_series"],
                    "source_family": lr["source_family"], "source_document": lr["source_document_id"],
                    "source_page": lr["source_page"], "source_row_check": src.get(lr["record_id"], {}).get("result", ""),
                    "national_list_record": lr["record_id"], "annexure_evidence": "ANNEXURE_AGREES" if ann_ok else "NO",
                    "annexure_ref": (a or {}).get("annexure_ref", ""), "state_year_result": "CONFLICT",
                    "previous_validation_status": lr["validation_status"], "previous_training_candidate": False,
                    "verified_eligibility": ("CONFLICT_RESOLVABLE_LIST_CORROBORATED_AWAITING_DECISION"
                                             if ann_ok and stage_ok else "QUARANTINED_SOURCE_CONFLICT"),
                    "reason": "not a primary record (conflict group " + g + "); dissenting: " + "; ".join(
                        f"{r['source_document_id']} p{r['source_page']} prints {r['category_original']!r} with stage "
                        f"{r['extraction_stage_percent']}% (GEC-2015 => {gec_category(r['extraction_stage_percent'])})"
                        for r in diss)})
    return out, dict(collections.Counter(o["verified_eligibility"] for o in out))


# --------------------------------------------------------------------------- 10 duplicate primaries (spelling variants)
def duplicate_primaries(recs, summ) -> tuple[dict, dict, list[dict]]:
    """Primary records of one unit-year counted twice because the national list and a state report spell the unit
    differently. Only for state-years whose same-system primaries exceed the official unit count. A state report is
    'same system' when its unit count for the state-year equals the official count (the merge's own eligibility rule).
    Returns (dup: list record_id -> reason, pair: state-report record_id -> list record, rows)."""
    doc_n = collections.Counter((r["source_document_id"], r["state_name"], year(r)) for r in recs)
    groups_with_list = {r["duplicate_group_id"] for r in recs if r["source_family"] == "CGWB_NATIONAL_LIST"}
    groups_with_sr = {r["duplicate_group_id"] for r in recs if r["source_family"] != "CGWB_NATIONAL_LIST"}
    by = collections.defaultdict(list)
    for r in recs:
        if r["primary_record"] == "YES" and year(r) in RECENT:
            by[(r["state_name"], year(r))].append(r)
    dup, pair, rows = {}, {}, []
    for (st, yr), prim in sorted(by.items()):
        o = summ.get((st, yr))
        if not o:
            continue
        same = [r for r in prim if r["source_family"] == "CGWB_NATIONAL_LIST"
                or doc_n[(r["source_document_id"], st, yr)] == o["total"]]
        excess = len(same) - o["total"]
        if excess <= 0:
            continue
        L = [r for r in same if r["source_family"] == "CGWB_NATIONAL_LIST" and r["duplicate_group_id"] not in groups_with_sr]
        S = [r for r in same if r["source_family"] != "CGWB_NATIONAL_LIST" and r["duplicate_group_id"] not in groups_with_list]
        free = {r["record_id"]: r for r in S}
        unpaired = []
        for l in L:
            m = [s for s in free.values() if same_district(s["district_name"], l["district_name"])
                 and name_variant(s["assessment_unit_name_original"], l["assessment_unit_name_original"])]
            if len(m) == 1:
                s = m[0]
                del free[s["record_id"]]
                pair[s["record_id"]] = l
                same_cat = s["category_normalized"] == l["category_normalized"]
                dup[l["record_id"]] = ("DUPLICATE_PRIMARY_SPELLING_VARIANT" if same_cat else
                                       "DUPLICATE_PRIMARY_SPELLING_VARIANT_CATEGORY_DIFFERS")
                rows.append({"state": st, "assessment_year": yr, "list_record_id": l["record_id"],
                             "list_unit": l["assessment_unit_name_original"], "list_district": l["district_name"],
                             "list_category": l["category_normalized"], "state_report_record_id": s["record_id"],
                             "state_report_unit": s["assessment_unit_name_original"],
                             "state_report_category": s["category_normalized"], "finding": dup[l["record_id"]]})
            else:
                unpaired.append(l)
        rest = excess - sum(1 for l in L if l["record_id"] in dup)
        for l in unpaired:
            if rest > 0:
                f = ("PROBABLE_DUPLICATE_COUNT_EXCESS" if rest == len(unpaired) else "UNRESOLVED_COUNT_EXCESS")
                dup[l["record_id"]] = f
                rows.append({"state": st, "assessment_year": yr, "list_record_id": l["record_id"],
                             "list_unit": l["assessment_unit_name_original"], "list_district": l["district_name"],
                             "list_category": l["category_normalized"], "finding": f,
                             "candidates": " | ".join(s["assessment_unit_name_original"] for s in free.values()
                                                       if same_district(s["district_name"], l["district_name"]))})
    return dup, pair, rows
