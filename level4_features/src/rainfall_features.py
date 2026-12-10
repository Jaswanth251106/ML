"""Rainfall: partition -> station-day totals (only for observation types whose semantics are known) -> features.

Observation types (config measurement_semantics.rainfall, matched on datatypeCode and unit):
- interval_total with a daily interval: one reading per station-day; two different readings on one day are a
  conflict and the day is excluded;
- accumulated: used only when its reset rule is declared ('daily_midnight'): the day total is the last reading of
  the day when readings never decrease within the day; a decrease inside the day (an undocumented counter reset)
  makes the day invalid. Cumulative values are never summed;
- unknown_interval, UNKNOWN status, or no entry: excluded and counted.
Missing days are never filled with zero: a window total is computed for a station only when its daily coverage
in the window reaches the configured fraction, and regional totals average such stations (equal weight).
"""
from __future__ import annotations

import sqlite3
import statistics
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from .groundwater_features import _csv_field, usable_status
from .io_utils import atomic_write_text, iter_jsonl_gz, write_json
from .temporal_alignment import TimeGuard, months_between, parse_day, window

DRY_DAY_MM = 2.5          # IMD rainy-day threshold: a day below 2.5 mm counts as dry


def semantics_for(cfg: dict, dtype, unit) -> dict | None:
    for e in cfg["measurement_semantics"]["rainfall"]:
        if e["datatype_code"] == dtype and e["unit"] == unit:
            return e
    return None


def station_days_for_partition(part: Path, state: str, year: str, cfg: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    tmpdb = out_dir / f"_tmp_{state}_{year}.sqlite"
    if tmpdb.exists():
        tmpdb.unlink()
    con = sqlite3.connect(tmpdb)
    con.execute("CREATE TABLE r (sk TEXT, t TEXT, day TEXT, v REAL, kind TEXT, sem TEXT, dt TEXT)")
    audit = defaultdict(int)
    stations: dict[str, dict] = {}
    batch = []
    for line in iter_jsonl_gz(part):
        audit["rows_in"] += 1
        rec = line.get("record") or {}
        code = rec.get("stationCode")
        if code in (None, "", "-"):
            audit["excluded_no_station_code"] += 1
            continue
        dtype, unit = rec.get("datatypeCode"), rec.get("unit")
        sem = semantics_for(cfg, dtype, unit)
        kind = (sem or {}).get("observation_type")
        if sem is None or sem["status"] == "UNKNOWN" or kind not in ("interval_total", "accumulated") or (
                kind == "accumulated" and sem.get("reset_rule") != "daily_midnight"):
            audit[f"excluded_semantics:{dtype}|{unit}|{kind or 'no_entry'}|{(sem or {}).get('status', '-')}"] += 1
            continue
        try:
            v = float(rec.get("dataValue"))
        except (TypeError, ValueError):
            audit["excluded_value_missing_or_non_numeric"] += 1
            continue
        if v != v or v < 0:
            audit["excluded_value_negative_or_nan"] += 1
            continue
        t = str(rec.get("dataTime") or "")
        d = parse_day(t)
        if d is None:
            audit["excluded_time_unparsed"] += 1
            continue
        sk = f"{rec.get('agencyName') or line.get('agency_requested')}|{code}|{dtype}"
        st = stations.get(sk)
        if st is None:
            st = stations[sk] = {"station_key": sk, "agency": rec.get("agencyName"), "station_code": code,
                                 "datatype_code": dtype, "station_name": rec.get("stationName"), "coords": {},
                                 "request_state": line.get("state_requested"),
                                 "request_district": line.get("district_requested"),
                                 "request_district_id": line.get("district_id"),
                                 "state_reported": rec.get("state"), "district_reported": rec.get("district")}
        xy = (str(rec.get("latitude") if rec.get("latitude") is not None else ""),
              str(rec.get("longitude") if rec.get("longitude") is not None else ""))
        st["coords"][xy] = st["coords"].get(xy, 0) + 1
        batch.append((sk, t, d.isoformat(), v, kind, sem["status"], dtype))
        audit["readings_accepted"] += 1
        if len(batch) >= 20000:
            con.executemany("INSERT INTO r VALUES (?,?,?,?,?,?,?)", batch)
            batch = []
    if batch:
        con.executemany("INSERT INTO r VALUES (?,?,?,?,?,?,?)", batch)
    con.commit()
    total = con.execute("SELECT count(*) FROM r").fetchone()[0]
    con.execute("CREATE TABLE u AS SELECT DISTINCT sk, t, day, v, kind, sem, dt FROM r")
    audit["exact_duplicate_readings_collapsed"] = total - con.execute("SELECT count(*) FROM u").fetchone()[0]
    con.execute("CREATE TABLE c AS SELECT sk, t FROM u GROUP BY sk, t HAVING count(*) > 1")
    audit["conflicting_time_keys_excluded"] = con.execute("SELECT count(*) FROM c").fetchone()[0]
    rows = con.execute("SELECT u.sk, u.day, u.t, u.v, u.kind, u.sem, u.dt FROM u LEFT JOIN c ON c.sk = u.sk AND "
                       "c.t = u.t WHERE c.sk IS NULL ORDER BY u.sk, u.day, u.t").fetchall()
    con.close()
    tmpdb.unlink()
    by_day = defaultdict(list)
    for sk, day, t, v, kind, sem, dt in rows:
        by_day[(sk, day)].append((t, v, kind, sem, dt))
    out = ["station_key,day,rain_mm,semantics_status,datatype_code,observation_type"]
    n_days = 0
    for (sk, day), rs in sorted(by_day.items()):
        kind = rs[0][2]
        if kind == "interval_total":
            if len({v for _, v, *_ in rs}) > 1:
                audit["excluded_day_multiple_daily_readings"] += 1
                continue
            total_mm = rs[0][1]
        else:
            vals = [v for _, v, *_ in rs]
            if any(b < a for a, b in zip(vals, vals[1:])):
                audit["excluded_day_counter_reset_inside_day"] += 1
                continue
            total_mm = vals[-1]
        out.append(",".join(_csv_field(x) for x in (sk, day, repr(total_mm), rs[0][3], rs[0][4], kind)))
        n_days += 1
    atomic_write_text(out_dir / f"station_day_{state}_{year}.csv", "\n".join(out) + "\n")
    audit["station_days"] = n_days
    reg = [{**{k: v for k, v in st.items() if k != "coords"}, "coordinates": [list(c) for c in sorted(st["coords"])],
            "flags": (["COORD_INCONSISTENT"] if len(st["coords"]) > 1 else [])
            + (["COORD_MISSING"] if any(not a or not b for a, b in st["coords"]) else [])}
           for _, st in sorted(stations.items())]
    write_json(out_dir / f"stations_{state}_{year}.json", reg)
    audit["stations"] = len(reg)
    return dict(audit)


def load_station_days(sd_dir: Path) -> tuple[dict, dict]:
    import csv
    seen, conflicts = {}, set()
    for p in sorted(sd_dir.glob("station_day_*.csv")):
        with p.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                k = (r["station_key"], r["day"])
                val = (float(r["rain_mm"]), r["semantics_status"])
                if k in seen and seen[k] != val:
                    conflicts.add(k)
                seen.setdefault(k, val)
    series = defaultdict(dict)
    for (sk, day), (v, sem) in seen.items():
        if (sk, day) not in conflicts:
            series[sk][date.fromisoformat(day)] = (v, sem)
    return dict(series), {"station_days": len(seen), "cross_partition_conflicts_excluded": len(conflicts)}


def _station_window(days: dict, a: date, b: date):
    n = (b - a).days + 1
    vals = [days[a + timedelta(i)] for i in range(n) if (a + timedelta(i)) in days]
    return n, vals


def rain_features(series: dict, stations: list[str], cutoff: date, cfg: dict, strict: bool, prefix: str = "rain") -> dict:
    src = date.fromisoformat(cfg["temporal"]["source_start_date"])
    frac = float(cfg["eligibility"]["rainfall_station_min_day_fraction"])
    seasons = cfg["temporal"]["rainfall_seasons"]
    guard = TimeGuard(cutoff, src)
    st_days: dict[str, dict] = {}
    sems = set()
    for sk in stations:
        d = {}
        for day, (v, sem) in series.get(sk, {}).items():
            if guard.admit(day) and usable_status(sem, cfg, strict):
                d[day] = v
                sems.add(sem)
        if d:
            st_days[sk] = d
    f: dict = {}

    def total(a: date, b: date):
        """Mean over stations with coverage >= frac of their window totals; None if the window starts before the
        source or no station qualifies."""
        if a < src:
            return None, 0
        tots = []
        for d in st_days.values():
            n, vals = _station_window(d, a, b)
            if n and len(vals) / n >= frac:
                tots.append(sum(vals))
        return (statistics.fmean(tots) if tots else None), len(tots)

    for w in cfg["temporal"]["windows_days"]:
        a, b = window(cutoff, w)
        f[f"{prefix}_{w}d_mm"], f[f"{prefix}_{w}d_stations"] = total(a, b)
    sy = cutoff.year if cutoff.month > max(seasons["post_monsoon_months"]) else cutoff.year - 1
    for name in ("pre_monsoon", "monsoon", "post_monsoon"):
        ms = seasons[f"{name}_months"]
        a = date(sy, ms[0], 1)
        last = ms[-1]
        b = (date(sy + (last == 12), 1 if last == 12 else last + 1, 1) - timedelta(days=1))
        f[f"{prefix}_{name}_mm"] = total(a, b)[0] if b <= cutoff else None
    # monthly totals over the 12 months ending at the cutoff month (complete months only)
    months = months_between(window(cutoff, 365)[0], cutoff)[-12:]
    monthly = []
    for m in months:
        y, mm = int(m[:4]), int(m[5:7])
        a = date(y, mm, 1)
        b = min(cutoff, date(y + (mm == 12), 1 if mm == 12 else mm + 1, 1) - timedelta(days=1))
        v, _ = total(a, b)
        if v is not None:
            monthly.append(v)
    f[f"{prefix}_monthly_mean_mm"] = statistics.fmean(monthly) if len(monthly) == 12 else None
    f[f"{prefix}_monthly_cv"] = (statistics.pstdev(monthly) / statistics.fmean(monthly)
                                 if len(monthly) == 12 and statistics.fmean(monthly) > 0 else None)
    # longest dry spell in the last 365 days, only for stations with no missing day in that window
    a, b = window(cutoff, 365)
    spells = []
    if a >= src:
        for d in st_days.values():
            n, vals = _station_window(d, a, b)
            if len(vals) == n:
                run = best = 0
                for i in range(n):
                    if d[a + timedelta(i)] < DRY_DAY_MM:
                        run += 1
                        best = max(best, run)
                    else:
                        run = 0
                spells.append(best)
    f[f"{prefix}_max_dry_spell_days_365d"] = statistics.median(spells) if spells else None
    # coverage in the last 365 days (or since the source start)
    a2 = max(a, src)
    n = (b - a2).days + 1
    have = [h for h in (len(_station_window(d, a2, b)[1]) for d in st_days.values()) if h > 0]
    f[f"{prefix}_station_count"] = len(have)               # stations reporting at least one day in the window
    f[f"{prefix}_coverage_ratio"] = (sum(have) / (n * len(have))) if have and n > 0 else 0.0
    f[f"{prefix}_missing_days_365d"] = (365 - max(have)) if have else 365
    yrs = (cutoff - src).days / 365.25
    f[f"{prefix}_anomaly_pct"] = None                     # baseline needs >= anomaly_baseline_min_years
    f[f"{prefix}_anomaly_status"] = ("EXCLUDED_BASELINE_TOO_SHORT" if yrs < cfg["temporal"]["anomaly_baseline_min_years"]
                                     else "NOT_IMPLEMENTED_FOR_LONG_BASELINE")
    f[f"{prefix}_semantics_status"] = ("VERIFIED" if sems == {"VERIFIED"} else "PROVISIONAL" if sems else "NONE_USABLE")
    f[f"{prefix}_refused_after_cutoff"] = guard.refused_after_cutoff
    return f
