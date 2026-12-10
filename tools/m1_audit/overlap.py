"""Bounded, reproducible overlap comparisons between legacy sources (read-only).

Comparisons are restricted to an explicit scope (district, agency, date range) so that
key sets stay small. Keys are 64-bit fingerprints. Name-based keys are reported as
identity-ambiguous: they show candidate overlap, never a merge decision.
"""
from __future__ import annotations

import csv
import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Callable, Iterable, Iterator

from .common import classify_value, fp64, norm_name, parse_date


def wris_key(r: dict) -> str:
    return f"{r.get('stationCode')}\x1f{r.get('dataTime')}\x1f{r.get('datatypeCode')}\x1f{r.get('dataAcquisitionMode')}"


def value_fp(v) -> int:
    val, reason = classify_value(v)
    return fp64(repr(val) if reason == "finite" else f"<{reason}>")


class KeySet:
    """key fingerprint -> value fingerprint, plus duplicate/conflict counts within the side."""

    def __init__(self, label: str):
        self.label = label
        self.keys: dict[int, int] = {}
        self.rows = 0
        self.dup = 0
        self.dup_conflicts = 0
        self.names: Counter = Counter()

    def add(self, key: str, value, name: str | None = None) -> None:
        self.rows += 1
        k, v = fp64(key), value_fp(value)
        prev = self.keys.get(k)
        if prev is None:
            self.keys[k] = v
        else:
            self.dup += 1
            if prev != v:
                self.dup_conflicts += 1
        if name is not None:
            self.names[name] += 1


def compare(a: KeySet, b: KeySet) -> dict:
    common = a.keys.keys() & b.keys.keys()
    conflicts = sum(1 for k in common if a.keys[k] != b.keys[k])
    return {"a_rows": a.rows, "b_rows": b.rows, "a_unique_keys": len(a.keys), "b_unique_keys": len(b.keys),
            "common_keys": len(common), "a_only_keys": len(a.keys) - len(common), "b_only_keys": len(b.keys) - len(common),
            "conflicting_values_on_common_keys": conflicts, "a_internal_duplicate_keys": a.dup,
            "b_internal_duplicate_keys": b.dup, "a_internal_conflicts": a.dup_conflicts, "b_internal_conflicts": b.dup_conflicts}


# ----------------------------------------------------------------------------- iterators
def _in(day, lo, hi):
    return day is not None and (lo is None or day >= lo) and (hi is None or day <= hi)


def iter_wris_page_dirs(base: Path, districts: set[str] | None = None) -> Iterator[dict]:
    for ddir in sorted(p for p in base.iterdir() if p.is_dir()):
        if districts and ddir.name not in districts:
            continue
        for f in sorted(ddir.glob("page_*.json"), key=lambda p: int(re.sub(r"\D", "", p.stem) or -1)):
            try:
                body = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            yield from (body.get("data") or []) if isinstance(body, dict) else []


def iter_pilot_gz(base: Path, path_filter: Callable[[Path], bool] = lambda p: True) -> Iterator[dict]:
    for f in sorted(base.rglob("*.jsonl.gz")):
        if not path_filter(f):
            continue
        with gzip.open(f, "rt", encoding="utf-8") as g:
            for line in g:
                body = json.loads(line).get("response_body") or {}
                yield from body.get("data") or []


def iter_body_files(files: Iterable[Path]) -> Iterator[dict]:
    for f in files:
        try:
            body = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(body, dict):
            yield from body.get("data") or []


def iter_nwdp_csv(path: Path) -> Iterator[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader)
        for raw in reader:
            if len(raw) == len(header):
                row = dict(zip(header, raw))
                row["__value__"] = raw[-1]
                yield row


def wris_keyset(label, records, agency=None, district=None, lo=None, hi=None) -> KeySet:
    ks = KeySet(label)
    for r in records:
        if agency and r.get("agencyName") != agency:
            continue
        if district and norm_name(r.get("district")) != norm_name(district):
            continue
        if not _in(parse_date(r.get("dataTime")), lo, hi):
            continue
        ks.add(wris_key(r), r.get("dataValue"), r.get("stationName"))
    return ks


def nwdp_minute(ts: str) -> str | None:
    """'dd-mm-YYYY HH:MM' -> 'YYYY-mm-dd HH:MM'."""
    d = parse_date(ts)
    return f"{d} {ts.strip()[11:16]}" if d and len(ts.strip()) >= 16 else None


def wris_minute(ts: str) -> str | None:
    s = str(ts or "")
    return f"{s[:10]} {s[11:16]}" if len(s) >= 16 else None


def name_time_keyset_nwdp(label, path: Path, district_lgd: str | None = None, district: str | None = None,
                          lo=None, hi=None) -> KeySet:
    ks = KeySet(label)
    for row in iter_nwdp_csv(path):
        if district_lgd and row.get("District LGD Code") != district_lgd:
            continue
        if district and norm_name(row.get("District")) != norm_name(district):
            continue
        minute = nwdp_minute(row.get("Data Acquisition Time", ""))
        if not minute or not _in(minute[:10], lo, hi):
            continue
        name = norm_name(row.get("Station"))
        ks.add(f"{name}\x1f{minute}", row["__value__"], name)
    return ks


def name_time_keyset_wris(label, records, agency=None, district=None, lo=None, hi=None) -> KeySet:
    ks = KeySet(label)
    for r in records:
        if agency and r.get("agencyName") != agency:
            continue
        if district and norm_name(r.get("district")) != norm_name(district):
            continue
        minute = wris_minute(r.get("dataTime"))
        if not minute or not _in(minute[:10], lo, hi):
            continue
        name = norm_name(r.get("stationName"))
        ks.add(f"{name}\x1f{minute}", r.get("dataValue"), name)
    return ks


def name_identity(a: KeySet, b: KeySet) -> dict:
    an, bn = set(a.names), set(b.names)
    return {"a_station_names": len(an), "b_station_names": len(bn), "exact_normalised_name_matches": len(an & bn),
            "a_only_names_sample": sorted(an - bn)[:8], "b_only_names_sample": sorted(bn - an)[:8]}


def value_pairs_nwdp_wris(nwdp_path: Path, wris_records: Iterable[dict], agency: str, district: str,
                          lo=None, hi=None, limit: int = 200000) -> dict:
    """Small-scope value comparison on (normalised name, minute) to characterise sign/units differences."""
    left = {}
    for row in iter_nwdp_csv(nwdp_path):
        if norm_name(row.get("District")) != norm_name(district):
            continue
        minute = nwdp_minute(row.get("Data Acquisition Time", ""))
        if not minute or not _in(minute[:10], lo, hi):
            continue
        v, reason = classify_value(row["__value__"])
        if reason == "finite":
            left[(norm_name(row.get("Station")), minute)] = v
        if len(left) >= limit:
            break
    rel = Counter()
    for r in wris_records:
        if r.get("agencyName") != agency or norm_name(r.get("district")) != norm_name(district):
            continue
        minute = wris_minute(r.get("dataTime"))
        k = (norm_name(r.get("stationName")), minute)
        if k not in left:
            continue
        v, reason = classify_value(r.get("dataValue"))
        if reason != "finite":
            rel["wris_nonfinite"] += 1
        elif abs(v - left[k]) < 1e-9:
            rel["equal"] += 1
        elif abs(v + left[k]) < 1e-9:
            rel["sign_flipped"] += 1
        else:
            rel["different"] += 1
    return dict(rel)


def label_keyset(label: str, path: Path, year_col: str | None, dist_col: str, unit_col: str, cat_col: str,
                 year: str | None = None) -> KeySet:
    ks = KeySet(label)
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if year and year_col and str(row.get(year_col, "")).strip() != year:
                continue
            key = f"{norm_name(row.get(dist_col))}\x1f{norm_name(row.get(unit_col))}"
            cat = norm_name(row.get(cat_col)).replace(" ", "-")
            ks.add(key, cat, key)
    return ks


def label_agreement(a_path, a_cols, b_path, b_cols, year=None) -> dict:
    """Category agreement on (district, unit name) for ONE cycle; name-based, report-only."""
    def load(path, cols):
        out = {}
        dup = 0
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                yc, dc, uc, cc = cols
                if year and yc and str(row.get(yc, "")).strip() != year:
                    continue
                k = (norm_name(row.get(dc)), norm_name(row.get(uc)))
                if k in out:
                    dup += 1
                out[k] = norm_name(row.get(cc)).replace(" ", "-")
        return out, dup
    a, ad = load(a_path, a_cols)
    b, bd = load(b_path, b_cols)
    common = a.keys() & b.keys()
    disagree = sorted(f"{k[0]}/{k[1]}: {a[k]} vs {b[k]}" for k in common if a[k] != b[k])
    return {"a_rows_keys": len(a), "b_rows_keys": len(b), "a_duplicate_name_keys": ad, "b_duplicate_name_keys": bd,
            "common_name_keys": len(common), "a_only": len(a.keys() - b.keys()), "b_only": len(b.keys() - a.keys()),
            "category_disagreements": len(disagree), "disagreement_examples": disagree[:10],
            "disagreement_types": dict(Counter(f"{a[k] or '<blank>'} vs {b[k] or '<blank>'}" for k in common if a[k] != b[k]))}
