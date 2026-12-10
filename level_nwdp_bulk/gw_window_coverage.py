"""Which pending India-WRIS groundwater windows have NWDP rows for the same state, district, agency and dates.

    .venv\\Scripts\\python.exe -B -m level_nwdp_bulk.gw_window_coverage --checkpoint <SNAPSHOT of groundwater.sqlite>

Read-only on every input: a checkpoint snapshot and the normalized NWDP partitions. It writes only
``data/audit/nwdp/gw_window_coverage_manifest.csv`` and ``..._summary.json``.

This is a coverage manifest, NOT a resolution of any window. Rows being present is not equivalence: station sets
differ, some values differ at identical timestamps, and some NWDP files state no unit. No window status changes,
and every window keeps ``india_wris_request_still_required = YES`` until an equivalence rule is approved.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .geo import Districts, name_key
from .settings import PROJECT_ROOT, load

STATES = ("Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu")
PENDING = ("PENDING", "RETRY_PENDING", "PARTIAL", "IN_PROGRESS")
SAME_AGENCY_M = "SAME_AGENCY_ROWS_UNIT_M"
SAME_AGENCY_NOUNIT = "SAME_AGENCY_ROWS_UNIT_UNKNOWN_ONLY"
OTHER_AGENCY = "OTHER_AGENCY_ROWS_ONLY"
NO_ROWS = "NO_NWDP_ROWS"


def district_key(districts: Districts, state: str, label: str, lgd: str = "") -> str:
    code, _ = districts.resolve(state, label, lgd or None)
    return code or "name:" + name_key(label)


def index_rows(rows, state: str, districts: Districts, wanted: set, index: dict) -> int:
    """Add NWDP rows to ``index[(state, district, month)][agency_key][day]`` = (rows, rows_in_m, modes)."""
    shared: dict[tuple, tuple] = {}      # identical cells and day strings are stored once (low-RAM machine)
    cache: dict[tuple, str] = {}
    n = 0
    for r in rows:
        k = (r["district_label"], r["district_lgd"])
        d = cache.get(k)
        if d is None:
            d = cache[k] = district_key(districts, state, *k)
        key = (state, d, r["obs_date"][:7])
        if key not in wanted or not r["value"]:
            continue
        days = index.setdefault(key, {}).setdefault(sys.intern(name_key(r["agency"])), {})
        day = sys.intern(r["obs_date"])
        old = days.get(day, (0, 0, ""))
        mode = r["mode"] or "UNKNOWN"
        modes = old[2] if mode in old[2].split(";") else ";".join(sorted({*filter(None, old[2].split(";")), mode}))
        cell = (old[0] + 1, old[1] + (r["unit"] == "m"), sys.intern(modes))
        days[day] = shared.setdefault(cell, cell)
        n += 1
    return n


def classify(by_agency: dict | None, agency: str, start: str, end_exclusive: str) -> dict:
    """Evidence class of one window. Only days inside [start, end_exclusive) count."""
    same, other = [], 0
    for ag, days in (by_agency or {}).items():
        inside = [(d, c) for d, c in days.items() if start <= d < end_exclusive]
        if ag == name_key(agency):
            same = inside
        else:
            other += sum(c[0] for _, c in inside)
    rows, rows_m = sum(c[0] for _, c in same), sum(c[1] for _, c in same)
    cls = (SAME_AGENCY_M if rows_m else SAME_AGENCY_NOUNIT if rows else OTHER_AGENCY if other else NO_ROWS)
    return {"evidence_class": cls, "same_agency_rows": rows, "same_agency_rows_unit_m": rows_m,
            "same_agency_days": len(same), "window_days": (date.fromisoformat(end_exclusive)
                                                           - date.fromisoformat(start)).days,
            "same_agency_modes": ";".join(sorted({m for _, c in same for m in c[2].split(";")})), "other_agency_rows": other}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", required=True, help="a SNAPSHOT copy of groundwater.sqlite")
    a = ap.parse_args(argv)
    cfg = load()
    districts = Districts(cfg.p("lgd_districts"),
                          cfg.p("lgd_districts").with_name("india_wris_district_crosswalk.csv"))
    con = sqlite3.connect(f"file:{Path(a.checkpoint).resolve().as_posix()}?mode=ro", uri=True)
    marks = ",".join("?" for _ in STATES)
    wins = con.execute(f"SELECT window_id, state_name, district_name, agency_name, start_date, end_exclusive, status "
                       f"FROM windows WHERE state_name IN ({marks}) AND status IN ({','.join('?' for _ in PENDING)}) "
                       "AND start_date>='2020-01-01' ORDER BY state_name, district_name, agency_name, start_date",
                       (*STATES, *PENDING)).fetchall()
    con.close()
    wanted, keyed = set(), []
    for w in wins:
        d = district_key(districts, w[1], w[2])
        months, day = set(), date.fromisoformat(w[4])
        while day < date.fromisoformat(w[5]):
            months.add(day.isoformat()[:7])
            day = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
        keyed.append((w, d, sorted(months)))
        wanted.update((w[1], d, m) for m in months)
    out_dir = PROJECT_ROOT / "data/audit/nwdp"
    counts: dict = defaultdict(Counter)
    rows_indexed, files = Counter(), Counter()
    manifest = out_dir / "gw_window_coverage_manifest.csv"
    tmp = manifest.with_suffix(".csv.tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        wr = None
        for state in STATES:                     # one state in memory at a time
            index: dict = {}
            years = {m[:4] for s, _, m in wanted if s == state}
            base = PROJECT_ROOT / "data/processed/nwdp/groundwater/partitions" / ("state=" + state.replace(" ", "_"))
            for year in sorted(years):
                for part in sorted((base / f"year={year}").glob("*.csv.gz")):
                    with gzip.open(part, "rt", encoding="utf-8", newline="") as fh:
                        rows_indexed[state] += index_rows(csv.DictReader(fh), state, districts, wanted, index)
                    files[state] += 1
                print(f"{state} {year}: {rows_indexed[state]:,} rows indexed", flush=True)
            for w, d, months in keyed:
                if w[1] != state:
                    continue
                merged: dict = defaultdict(dict)
                for m in months:
                    for ag, days in index.get((state, d, m), {}).items():
                        merged[ag].update(days)
                c = classify(merged, w[3], w[4], w[5])
                row = {"window_id": w[0], "state": state, "district": w[2], "district_key": d, "agency": w[3],
                       "start_date": w[4], "end_exclusive": w[5], "india_wris_status": w[6], **c,
                       "equivalence": "NOT_PROVEN", "india_wris_request_still_required": "YES"}
                if wr is None:
                    wr = csv.DictWriter(f, fieldnames=list(row))
                    wr.writeheader()
                wr.writerow(row)
                counts[state][c["evidence_class"]] += 1
    tmp.replace(manifest)
    summary = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "pending_windows": len(wins), "by_state": {s: dict(c) for s, c in counts.items()},
               "nwdp_rows_in_pending_window_months": dict(rows_indexed), "partition_files_read": dict(files),
               "windows_resolved_by_this_manifest": 0,
               "note": "Presence of rows only. Not equivalence; no India-WRIS window is satisfied or changed."}
    (out_dir / "gw_window_coverage_summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
