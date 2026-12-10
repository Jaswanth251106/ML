"""Groundwater: partition -> validated station-day values -> station-month -> unit / district features.

Semantics: a reading enters only through a measurement-semantics entry (config measurement_semantics.groundwater)
matched on (mode_dataset, datatype_code, unit). The entry states the quantity and how a value becomes the
canonical quantity used here, depth to water below ground level in metres (positive = below ground, larger =
deeper water table). Entries with status UNKNOWN, or readings with no entry, are excluded and counted. Manual and
telemetric readings are never mixed inside a station (the station key includes the mode).

Duplicates: identical (station, time, value) readings collapse to one; readings with the same station and time but
different values are a conflict and all of them are excluded (counted per partition). High-frequency telemetry is
reduced to one value per station-day (mean of distinct-time readings) and then one per station-month (median of
station-days), so a 6-hourly station has the same weight as a quarterly manual well.
"""
from __future__ import annotations

import csv
import os
import sqlite3
import statistics
from collections import defaultdict
from datetime import date
from pathlib import Path

from .io_utils import atomic_write_text, iter_csv_rows, write_json
from .temporal_alignment import TimeGuard, months_between, parse_day, window

GW_SD_COLS = ["station_key", "day", "depth_bgl_m", "n_readings", "semantics_status", "datatype_code", "unit",
              "mode_dataset"]


def semantics_for(cfg: dict, mode: str, dtype: str, unit: str) -> dict | None:
    for e in cfg["measurement_semantics"]["groundwater"]:
        if e["mode_dataset"] == mode and e["datatype_code"] in (dtype, "*") and e["unit"] == unit:
            return e
    return None


def usable_status(status: str, cfg: dict, strict: bool) -> bool:
    if status == "VERIFIED":
        return True
    if status == "PROVISIONAL":
        return (not strict) or bool(cfg["measurement_semantics"].get("accept_provisional"))
    return False


def station_days_for_partition(part: Path, state: str, year: str, cfg: dict, out_dir: Path) -> dict:
    """Write out_dir/station_day_<state>_<year>.csv and stations_<state>_<year>.json; return the audit counts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tmpdb = out_dir / f"_tmp_{state}_{year}.sqlite"
    if tmpdb.exists():
        tmpdb.unlink()
    con = sqlite3.connect(tmpdb)
    con.execute("CREATE TABLE r (sk TEXT, t TEXT, day TEXT, v REAL, sem TEXT, dt TEXT, unit TEXT, mode TEXT)")
    excluded_flags = set(cfg["groundwater_processing"]["excluded_qc_flags"])
    audit = defaultdict(int)
    stations: dict[str, dict] = {}
    batch = []
    for r in iter_csv_rows(part):
        audit["rows_in"] += 1
        flags = set(filter(None, (r.get("qc_flags") or "").split(";")))
        bad = sorted(flags & excluded_flags)
        if bad:
            audit["excluded_qc:" + bad[0]] += 1
            continue
        if r.get("identity_status") != "STATION_CODE" or not r.get("source_station_code"):
            audit["excluded_no_station_identity"] += 1
            continue
        mode, dtype, unit = r["mode_dataset"], r["datatype_code"], r["unit"]
        sem = semantics_for(cfg, mode, dtype, unit)
        if sem is None or sem["status"] == "UNKNOWN" or not sem.get("transform_to_depth_bgl_m"):
            audit[f"excluded_semantics_unknown:{mode}|{dtype}|{unit}"] += 1
            continue
        try:
            v = float(r["value_numeric"])
        except ValueError:
            audit["excluded_value_unparsed"] += 1
            continue
        depth = -v if sem["transform_to_depth_bgl_m"] == "negate" else v
        t = r.get("data_time_parsed") or ""
        d = parse_day(t)
        if d is None:
            audit["excluded_time_unparsed"] += 1
            continue
        sk = f"{r['agency']}|{r['source_station_code']}|{mode}"
        st = stations.get(sk)
        if st is None:
            st = stations[sk] = {"station_key": sk, "agency": r["agency"], "station_code": r["source_station_code"],
                                 "mode_dataset": mode, "station_name": r.get("station_name", ""),
                                 "coords": {}, "flags": set(), "request_state": r.get("request_state", ""),
                                 "request_district": r.get("request_district", ""), "state_reported": r.get("state", ""),
                                 "district_reported": r.get("district", ""), "datatype_codes": set(), "units": set()}
        xy = (r.get("latitude_text", ""), r.get("longitude_text", ""))
        st["coords"][xy] = st["coords"].get(xy, 0) + 1
        st["flags"] |= flags & {"COORD_MISSING", "COORD_ZERO", "COORD_OUT_OF_INDIA_BBOX"}
        st["datatype_codes"].add(dtype)
        st["units"].add(unit)
        batch.append((sk, t, d.isoformat(), depth, sem["status"], dtype, unit, mode))
        audit["readings_accepted"] += 1
        if len(batch) >= 20000:
            con.executemany("INSERT INTO r VALUES (?,?,?,?,?,?,?,?)", batch)
            batch = []
    if batch:
        con.executemany("INSERT INTO r VALUES (?,?,?,?,?,?,?,?)", batch)
    con.commit()
    total = con.execute("SELECT count(*) FROM r").fetchone()[0]
    distinct = con.execute("SELECT count(*) FROM (SELECT DISTINCT sk, t, v FROM r)").fetchone()[0]
    audit["exact_duplicate_readings_collapsed"] = total - distinct
    con.execute("CREATE TABLE c AS SELECT sk, t FROM (SELECT DISTINCT sk, t, v FROM r) GROUP BY sk, t HAVING count(*) > 1")
    audit["conflicting_time_keys_excluded"] = con.execute("SELECT count(*) FROM c").fetchone()[0]
    rows = con.execute(
        "SELECT sk, day, avg(v), count(*), min(sem), min(dt), min(unit), min(mode) FROM "
        "(SELECT DISTINCT r.sk, r.t, r.day, r.v, r.sem, r.dt, r.unit, r.mode FROM r "
        " LEFT JOIN c ON c.sk = r.sk AND c.t = r.t WHERE c.sk IS NULL) GROUP BY sk, day ORDER BY sk, day").fetchall()
    con.close()
    tmpdb.unlink()
    lines = [",".join(GW_SD_COLS)]
    for sk, day, v, n, sem, dt, unit, mode in rows:
        lines.append(",".join(_csv_field(x) for x in (sk, day, repr(round(v, 6)), n, sem, dt, unit, mode)))
    atomic_write_text(out_dir / f"station_day_{state}_{year}.csv", "\n".join(lines) + "\n")
    audit["station_days"] = len(rows)
    reg = []
    for sk, st in sorted(stations.items()):
        coords = sorted(st["coords"])
        reg.append({**{k: v for k, v in st.items() if k not in ("coords", "flags", "datatype_codes", "units")},
                    "coordinates": [list(c) for c in coords],
                    "flags": sorted(st["flags"] | ({"COORD_INCONSISTENT"} if len(coords) > 1 else set())),
                    "datatype_codes": sorted(st["datatype_codes"]), "units": sorted(st["units"])})
    write_json(out_dir / f"stations_{state}_{year}.json", reg)
    audit["stations"] = len(reg)
    return dict(audit)


def _csv_field(x) -> str:
    s = str(x)
    return '"' + s.replace('"', '""') + '"' if any(ch in s for ch in ',"\n') else s


def load_station_days(sd_dir: Path) -> tuple[dict[str, list[tuple[date, float, str]]], dict]:
    """All station-day rows from the partition intermediates; the same station-day in two partitions is kept once
    if identical, excluded if different (conflict)."""
    seen: dict[tuple[str, str], tuple[float, str]] = {}
    conflicts = set()
    for p in sorted(sd_dir.glob("station_day_*.csv")):
        with p.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                k = (r["station_key"], r["day"])
                val = (float(r["depth_bgl_m"]), r["semantics_status"])
                if k in seen and seen[k] != val:
                    conflicts.add(k)
                seen.setdefault(k, val)
    series: dict[str, list] = defaultdict(list)
    for (sk, day), (v, sem) in seen.items():
        if (sk, day) not in conflicts:
            series[sk].append((date.fromisoformat(day), v, sem))
    for sk in series:
        series[sk].sort()
    return dict(series), {"station_days": len(seen), "cross_partition_conflicts_excluded": len(conflicts)}


def load_station_registry(sd_dir: Path) -> dict[str, dict]:
    import json
    reg: dict[str, dict] = {}
    for p in sorted(sd_dir.glob("stations_*.json")):
        for st in json.loads(p.read_text(encoding="utf-8")):
            cur = reg.get(st["station_key"])
            if cur is None:
                reg[st["station_key"]] = st
            else:
                coords = {tuple(c) for c in cur["coordinates"]} | {tuple(c) for c in st["coordinates"]}
                cur["coordinates"] = [list(c) for c in sorted(coords)]
                cur["flags"] = sorted(set(cur["flags"]) | set(st["flags"])
                                      | ({"COORD_INCONSISTENT"} if len(coords) > 1 else set()))
    return reg


def theil_sen(points: list[tuple[float, float]]) -> float | None:
    slopes = [(y2 - y1) / (x2 - x1) for i, (x1, y1) in enumerate(points) for (x2, y2) in points[i + 1:] if x2 != x1]
    return statistics.median(slopes) if slopes else None


def _month_index(m: str) -> float:
    y, mm = int(m[:4]), int(m[5:7])
    return y + (mm - 0.5) / 12.0


def gw_features(series: dict[str, list[tuple[date, float, str]]], stations: list[str], cutoff: date, cfg: dict,
                strict: bool, prefix: str = "gwl") -> dict:
    """Features for one geographic unit (or district) at one cutoff from its stations' station-day series."""
    src = date.fromisoformat(cfg["temporal"]["source_start_date"])
    guard = TimeGuard(cutoff, src)
    seasons = cfg["temporal"]["groundwater_seasons"]
    w365 = window(cutoff, 365)
    w730 = window(cutoff, 730)
    sm: dict[str, dict[str, float]] = {}                # station -> month -> median of station-days
    sd_in_365 = 0
    semantics = set()
    for sk in stations:
        days = defaultdict(list)
        for d, v, sem in series.get(sk, []):
            if not guard.admit(d) or not usable_status(sem, cfg, strict):
                continue
            semantics.add(sem)
            days[f"{d.year:04d}-{d.month:02d}"].append(v)
            if w365[0] <= d <= w365[1]:
                sd_in_365 += 1
        if days:
            sm[sk] = {m: statistics.median(vs) for m, vs in days.items()}
    m365 = months_between(max(w365[0], src), w365[1])
    f: dict = {}
    contributing = [sk for sk in sm if any(m in sm[sk] for m in m365)]

    def regional(months):
        out = {}
        for m in months:
            vals = [sm[sk][m] for sk in sm if m in sm[sk]]
            if vals:
                out[m] = statistics.median(vals)
        return out

    r365 = regional(m365)
    vals = list(r365.values())
    f[f"{prefix}_mean"] = statistics.fmean(vals) if vals else None
    f[f"{prefix}_median"] = statistics.median(vals) if vals else None
    f[f"{prefix}_min"] = min(vals) if vals else None
    f[f"{prefix}_max"] = max(vals) if vals else None
    f[f"{prefix}_std"] = statistics.stdev(vals) if len(vals) >= 2 else None

    def recent(n):
        ms = months_between(max(window(cutoff, 31 * n)[0], src), cutoff)[-n:]
        reg = regional(ms)
        v = [reg[m] for m in ms if m in reg]
        return statistics.fmean(v) if v else None

    f[f"{prefix}_recent_3m_mean"] = recent(3)
    f[f"{prefix}_recent_6m_mean"] = recent(6)
    f[f"{prefix}_recent_12m_mean"] = recent(12)
    # seasonal: the latest pre- and post-monsoon seasons that end on or before the cutoff, same water year
    sy = cutoff.year if cutoff.month > max(seasons["post_monsoon_months"]) else cutoff.year - 1
    pre_m = [f"{sy:04d}-{m:02d}" for m in seasons["pre_monsoon_months"]]
    post_m = [f"{sy:04d}-{m:02d}" for m in seasons["post_monsoon_months"]]
    pre_ok = all(date(sy, m, 1) >= src for m in seasons["pre_monsoon_months"])
    pre_vals, post_vals, paired = [], [], []
    for sk, mm in sm.items():
        a = [mm[m] for m in pre_m if m in mm] if pre_ok else []
        b = [mm[m] for m in post_m if m in mm]
        if a:
            pre_vals.append(statistics.median(a))
        if b:
            post_vals.append(statistics.median(b))
        if a and b:
            paired.append(statistics.median(b) - statistics.median(a))
    f[f"{prefix}_premonsoon_depth"] = statistics.median(pre_vals) if pre_vals else None
    f[f"{prefix}_postmonsoon_depth"] = statistics.median(post_vals) if post_vals else None
    f[f"{prefix}_seasonal_change"] = statistics.median(paired) if paired else None    # post - pre, per station
    # trend over up to 24 months (Theil-Sen per station, median across stations; m/yr, + = deepening)
    m730 = months_between(max(w730[0], src), cutoff)
    slopes = []
    for sk, mm in sm.items():
        pts = [(_month_index(m), mm[m]) for m in m730 if m in mm]
        if len(pts) >= 6:
            s = theil_sen(pts)
            if s is not None:
                slopes.append(s)
    f[f"{prefix}_trend_m_per_year"] = statistics.median(slopes) if slopes else None
    f[f"{prefix}_trend_window_months"] = len(m730)
    # change over the preceding year: mean of the last 12 regional months minus the 12 before (needs 24 months)
    if len(m730) >= 24:
        r730 = regional(m730)
        a = [r730[m] for m in m730[-12:] if m in r730]
        b = [r730[m] for m in m730[-24:-12] if m in r730]
        f[f"{prefix}_change_1y"] = (statistics.fmean(a) - statistics.fmean(b)) if a and b else None
    else:
        f[f"{prefix}_change_1y"] = None
    f[f"{prefix}_observation_count"] = sd_in_365
    f[f"{prefix}_station_count"] = len(contributing)
    f[f"{prefix}_months_observed"] = len(r365)
    f[f"{prefix}_coverage_ratio"] = len(r365) / len(m365) if m365 else 0.0
    f[f"{prefix}_missing_months"] = len(m365) - len(r365)
    f[f"{prefix}_semantics_status"] = ("VERIFIED" if semantics == {"VERIFIED"} else
                                       "PROVISIONAL" if semantics else "NONE_USABLE")
    f[f"{prefix}_refused_after_cutoff"] = guard.refused_after_cutoff
    return f


def stations_needed_files(sd_dir: Path) -> list[Path]:
    return sorted(sd_dir.glob("station_day_*.csv"))


def remove_partition_outputs(sd_dir: Path, state: str, year: str) -> None:
    for name in (f"station_day_{state}_{year}.csv", f"stations_{state}_{year}.json"):
        p = sd_dir / name
        if p.exists():
            os.remove(p)
