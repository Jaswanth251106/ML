"""Bounded-memory Step 3 Environmental Data Readiness QA runner.

Reads read-only:
  - data/processed/groundwater/reconciled_five_state_v1_20261209_v1/partitions/**/*.csv.gz
  - data/processed/rainfall/collection/partitions.__building__/**/*.jsonl.gz
  - data/checkpoints/rainfall.sqlite (mode=ro)
Writes versioned Step 3 audit outputs under:
  - data/audit/step3_env_readiness_20261210/
"""
from __future__ import annotations

import csv
import gzip
import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

H12_WINDOWS = [
    ("2022", "2020-04-01", "2021-03-31"),
    ("2023", "2021-04-01", "2022-03-31"),
    ("2024", "2022-04-01", "2023-03-31"),
    ("2025", "2023-04-01", "2024-03-31"),
]

DEPTH_CODES = {"GGZ", "HGZ"}
ELEV_CODES = {"MS4", "MSL"}


def _h12_year(date_str: str) -> str | None:
    d = date_str[:10]
    for yr, s, e in H12_WINDOWS:
        if s <= d <= e:
            return yr
    return None


def _season_bit(date_str: str) -> int:
    # bit 1 = pre-monsoon (Mar-May), bit 2 = post-monsoon (Oct-Dec)
    m = date_str[5:7]
    if m in ("03", "04", "05"):
        return 1
    if m in ("10", "11", "12"):
        return 2
    return 0


def run_gwl_qa(root: Path) -> dict:
    pdir = root / "data/processed/groundwater/reconciled_five_state_v1_20261209_v1/partitions"
    by_state_datum = Counter()
    by_state_mode = Counter()
    by_datum_mode = Counter()
    outliers = Counter()
    stations_by_state_mode: dict[tuple[str, str], set[str]] = defaultdict(set)
    # (state, h12_yr, datum_group, mode, station_code) -> [count, season_mask]
    stn_win: dict[tuple[str, str, str, str, str], list[int]] = {}
    total = 0

    for gz in sorted(pdir.rglob("*.csv.gz")):
        with gzip.open(gz, "rt", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            hdr = next(r)
            idx_st = hdr.index("state")
            idx_sc = hdr.index("station_code")
            idx_dt = hdr.index("data_time")
            idx_val = hdr.index("data_value")
            idx_dc = hdr.index("datatype_code")
            idx_md = hdr.index("acquisition_mode")
            for row in r:
                total += 1
                st = row[idx_st]
                sc = row[idx_sc]
                dt = row[idx_dt]
                dc = row[idx_dc]
                md = row[idx_md]
                by_state_datum[(st, dc)] += 1
                by_state_mode[(st, md)] += 1
                by_datum_mode[(dc, md)] += 1
                stations_by_state_mode[(st, md)].add(sc)

                try:
                    v = float(row[idx_val])
                    if abs(v) > 500 or v in (-999.0, -999.999, 999.0):
                        outliers[(dc, "extreme_or_sentinel")] += 1
                    elif dc in DEPTH_CODES and v < 0:
                        outliers[(dc, "negative_depth")] += 1
                except ValueError:
                    outliers[(dc, "unparseable")] += 1

                hyr = _h12_year(dt)
                if hyr is not None:
                    dg = "DEPTH" if dc in DEPTH_CODES else ("ELEVATION" if dc in ELEV_CODES else "OTHER")
                    key = (st, hyr, dg, md, sc)
                    rec = stn_win.get(key)
                    sb = _season_bit(dt)
                    if rec is None:
                        stn_win[key] = [1, sb]
                    else:
                        rec[0] += 1
                        rec[1] |= sb

    # Summarize H12 eligibility (>=4 readings AND both pre+post monsoon bitmask == 3)
    h12_summary = []
    agg = Counter()
    for (st, hyr, dg, md, _sc), (cnt, mask) in stn_win.items():
        agg[(st, hyr, dg, md, "any_station")] += 1
        if cnt >= 4:
            agg[(st, hyr, dg, md, "ge4_readings")] += 1
        if cnt >= 4 and mask == 3:
            agg[(st, hyr, dg, md, "ge4_and_pre_post")] += 1

    keys = sorted({(k[0], k[1], k[2], k[3]) for k in agg})
    for st, hyr, dg, md in keys:
        h12_summary.append({
            "state": st,
            "target_year": hyr,
            "datum_group": dg,
            "acquisition_mode": md,
            "stations_with_any": agg[(st, hyr, dg, md, "any_station")],
            "stations_ge4": agg[(st, hyr, dg, md, "ge4_readings")],
            "stations_ge4_pre_post": agg[(st, hyr, dg, md, "ge4_and_pre_post")],
        })

    # Manual/Telemetric station overlap per state
    overlap = {}
    for st in sorted({k[0] for k in stations_by_state_mode}):
        ms = stations_by_state_mode.get((st, "Manual"), set())
        ts = stations_by_state_mode.get((st, "Telemetric"), set())
        overlap[st] = {
            "manual_stations": len(ms),
            "telemetric_stations": len(ts),
            "overlap_stations": len(ms & ts),
        }

    return {
        "total_accepted_rows": total,
        "by_state_datum": {f"{k[0]}|{k[1]}": v for k, v in sorted(by_state_datum.items())},
        "by_state_mode": {f"{k[0]}|{k[1]}": v for k, v in sorted(by_state_mode.items())},
        "by_datum_mode": {f"{k[0]}|{k[1]}": v for k, v in sorted(by_datum_mode.items())},
        "outliers": {f"{k[0]}|{k[1]}": v for k, v in sorted(outliers.items())},
        "manual_telemetric_station_overlap": overlap,
        "h12_station_coverage": h12_summary,
    }


def run_rainfall_qa(root: Path) -> dict:
    con = sqlite3.connect("file:data/checkpoints/rainfall.sqlite?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    raw_root = root / "data/raw/rainfall/collection"
    by_state_year = Counter()
    by_product = Counter()
    value_stats = Counter()
    stn_days: dict[tuple[str, str, str, str], set[str]] = defaultdict(set)
    dup_stn_day_count = Counter()
    pilot_states = ("Madhya Pradesh", "Odisha", "Rajasthan")

    q = (
        "SELECT u.state, u.district_name, p.raw_path "
        "FROM windows w "
        "JOIN units u ON u.unit_id = w.unit_id "
        "JOIN pages p ON p.window_id = w.window_id "
        "WHERE w.status = 'COMPLETE' AND u.state IN ('Madhya Pradesh', 'Odisha', 'Rajasthan')"
    )
    for wrow in con.execute(q):
        st = wrow["state"]
        body = gzip.decompress((raw_root / wrow["raw_path"]).read_bytes())
        payload = json.loads(body)
        for rec in payload.get("data") or []:
            dt = rec.get("dataTime") or ""
            yr = dt[:4] if len(dt) >= 4 else "unknown"
            by_state_year[(st, yr)] += 1

            dtc = str(rec.get("datatypeCode") or "")
            desc = str(rec.get("description") or "")
            unit = str(rec.get("unit") or "")
            mode = str(rec.get("dataAcquisitionMode") or "")
            stype = str(rec.get("stationType") or "")
            by_product[(dtc, desc, unit, mode, stype)] += 1

            val = rec.get("dataValue")
            if val is None:
                value_stats[(dtc, "null")] += 1
            else:
                fv = float(val)
                if fv == 0.0:
                    value_stats[(dtc, "zero")] += 1
                elif fv < 0.0:
                    value_stats[(dtc, "negative")] += 1
                else:
                    value_stats[(dtc, "positive")] += 1

            hyr = _h12_year(dt)
            if hyr is not None:
                sc = str(rec.get("stationCode") or "")
                d = dt[:10]
                k = (st, hyr, dtc, sc)
                if d in stn_days[k]:
                    dup_stn_day_count[(st, dtc)] += 1
                else:
                    stn_days[k].add(d)

    # 80 / 90 / 95% sensitivity for 365-day H12 windows (292, 329, 347 days)
    sensitivity = []
    agg = Counter()
    for (st, hyr, dtc, _sc), days in stn_days.items():
        n = len(days)
        agg[(st, hyr, dtc, "total_stations")] += 1
        if n >= 292:
            agg[(st, hyr, dtc, "ge80")] += 1
        if n >= 329:
            agg[(st, hyr, dtc, "ge90")] += 1
        if n >= 347:
            agg[(st, hyr, dtc, "ge95")] += 1

    for st, hyr, dtc in sorted({(k[0], k[1], k[2]) for k in agg}):
        sensitivity.append({
            "state": st,
            "target_year": hyr,
            "datatype_code": dtc,
            "total_stations": agg[(st, hyr, dtc, "total_stations")],
            "pass_80pct": agg[(st, hyr, dtc, "ge80")],
            "pass_90pct": agg[(st, hyr, dtc, "ge90")],
            "pass_95pct": agg[(st, hyr, dtc, "ge95")],
        })

    # Read 55 REVIEW_REQUIRED windows from rainfall.sqlite (mode=ro)
    rev55 = [
        dict(r)
        for r in con.execute(
            "SELECT w.window_id, u.state, u.district_name, u.agency_name, w.start_date, w.end_date, "
            "w.pages_done, w.records_saved, w.last_error "
            "FROM windows w JOIN units u ON u.unit_id = w.unit_id "
            "WHERE w.status = 'REVIEW_REQUIRED' ORDER BY u.state, u.district_name, w.start_date"
        )
    ]

    return {
        "staging_states_exported": sorted({k[0] for k in by_state_year}),
        "staging_rows_by_state_year": {f"{k[0]}|{k[1]}": v for k, v in sorted(by_state_year.items())},
        "staging_total_rows": sum(by_state_year.values()),
        "products": [
            {"datatypeCode": k[0], "description": k[1], "unit": k[2], "mode": k[3], "stationType": k[4], "rows": v}
            for k, v in sorted(by_product.items(), key=lambda kv: -kv[1])
        ],
        "value_stats": {f"{k[0]}|{k[1]}": v for k, v in sorted(value_stats.items())},
        "duplicate_station_day_rows_in_h12": {f"{k[0]}|{k[1]}": v for k, v in sorted(dup_stn_day_count.items())},
        "coverage_sensitivity_80_90_95": sensitivity,
        "review_required_55_windows": rev55,
    }


def main() -> None:
    import sys
    root = Path(".")
    out_dir = root / "data/audit/step3_env_readiness_20261210"
    out_dir.mkdir(parents=True, exist_ok=True)

    if "--rainfall-only" not in sys.argv:
        gwl = run_gwl_qa(root)
        (out_dir / "step3_gwl_qa_summary.json").write_text(json.dumps(gwl, indent=2), encoding="utf-8")
        with (out_dir / "step3_gwl_h12_coverage.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(gwl["h12_station_coverage"][0].keys()))
            w.writeheader()
            w.writerows(gwl["h12_station_coverage"])
    else:
        gwl = json.loads((out_dir / "step3_gwl_qa_summary.json").read_text(encoding="utf-8"))

    rf = run_rainfall_qa(root)
    (out_dir / "step3_rainfall_qa_summary.json").write_text(json.dumps(rf, indent=2), encoding="utf-8")
    with (out_dir / "step3_rainfall_sensitivity_80_90_95.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rf["coverage_sensitivity_80_90_95"][0].keys()))
        w.writeheader()
        w.writerows(rf["coverage_sensitivity_80_90_95"])
    with (out_dir / "step3_rainfall_55_review_windows.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rf["review_required_55_windows"][0].keys()))
        w.writeheader()
        w.writerows(rf["review_required_55_windows"])

    print(json.dumps({
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "gwl_total_rows": gwl["total_accepted_rows"],
        "gwl_outliers": gwl["outliers"],
        "gwl_overlap": gwl["manual_telemetric_station_overlap"],
        "rf_staging_total_rows": rf["staging_total_rows"],
        "rf_products": rf["products"],
        "rf_55_review_by_state": dict(Counter(r["state"] for r in rf["review_required_55_windows"])),
    }, indent=2))


if __name__ == "__main__":
    main()
