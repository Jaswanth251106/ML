"""Evapotranspiration: district-level series and features.

The ET source serves one value per district per day with no unit and no statement of whether it is actual or
reference ET (config measurement_semantics.evapotranspiration). Therefore:
- ET is attached only at district level (``ctx_district_et_*``); it is never assigned to a block or firka;
- coverage features (days observed, coverage ratio) are always produced;
- numeric ET features (totals, means) are produced only when both ``unit_verified`` and ``quantity_verified`` are
  true. Otherwise the numeric columns are absent and the reason is reported. A value is never assumed to be mm.
Two different values for one district-day (from two source district ids or two lines) are a conflict: the day is
excluded and counted, never averaged.
"""
from __future__ import annotations

import csv
import statistics
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from .groundwater_features import _csv_field
from .io_utils import atomic_write_text, iter_jsonl_gz, write_json
from .temporal_alignment import TimeGuard, parse_day, window


def et_semantics(cfg: dict) -> dict:
    s = cfg["measurement_semantics"]["evapotranspiration"]
    ok = bool(s.get("unit_verified")) and bool(s.get("quantity_verified"))
    return {"numeric_allowed": ok, "unit": s.get("unit") if ok else None,
            "status": "VERIFIED" if ok else "UNVERIFIED_UNIT_OR_QUANTITY"}


def district_days_for_partition(part: Path, state: str, year: str, cfg: dict, out_dir: Path, resolver) -> dict:
    """Write out_dir/et_day_<state>_<year>.csv (lgd_district_code, day, value, source ids) and return audit."""
    out_dir.mkdir(parents=True, exist_ok=True)
    audit = defaultdict(int)
    vals: dict[tuple[str, str], set] = defaultdict(set)
    srcids: dict[tuple[str, str], set] = defaultdict(set)
    units_reported = defaultdict(int)
    unresolved = defaultdict(int)
    for line in iter_jsonl_gz(part):
        audit["rows_in"] += 1
        rec = line.get("record") or {}
        units_reported[str(line.get("unit_reported_by_source"))] += 1
        d = parse_day(rec.get("date") or "")
        if d is None:
            audit["excluded_date_unparsed"] += 1
            continue
        try:
            v = float(rec.get("dataValue"))
        except (TypeError, ValueError):
            audit["excluded_value_missing_or_non_numeric"] += 1
            continue
        if v != v:
            audit["excluded_value_nan"] += 1
            continue
        st_name = line.get("state_requested") or rec.get("stateName") or ""
        dist_name = rec.get("districtName") or line.get("district_requested") or ""
        code, method = resolver.resolve(st_name, dist_name, line.get("district_id"))
        if code is None:
            unresolved[f"{st_name}|{dist_name}|{line.get('district_id')}|{method}"] += 1
            audit["excluded_district_unresolved"] += 1
            continue
        vals[(code, d.isoformat())].add(v)
        srcids[(code, d.isoformat())].add(str(line.get("district_id")))
        audit["values_accepted"] += 1
    out = ["lgd_district_code,day,et_value,source_district_ids"]
    for (code, day), vs in sorted(vals.items()):
        if len(vs) > 1:
            audit["excluded_district_day_conflicting_values"] += 1
            continue
        out.append(",".join(_csv_field(x) for x in (code, day, repr(next(iter(vs))), ";".join(sorted(srcids[(code, day)])))))
    atomic_write_text(out_dir / f"et_day_{state}_{year}.csv", "\n".join(out) + "\n")
    audit["district_days"] = len(out) - 1
    write_json(out_dir / f"et_meta_{state}_{year}.json", {"unit_reported_by_source": dict(units_reported),
                                                          "unresolved_districts": dict(unresolved)})
    return dict(audit)


def load_district_days(et_dir: Path) -> tuple[dict, dict]:
    seen, conflicts = {}, set()
    for p in sorted(et_dir.glob("et_day_*.csv")):
        with p.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                k = (r["lgd_district_code"], r["day"])
                v = float(r["et_value"])
                if k in seen and seen[k] != v:
                    conflicts.add(k)
                seen.setdefault(k, v)
    series = defaultdict(dict)
    for (code, day), v in seen.items():
        if (code, day) not in conflicts:
            series[code][date.fromisoformat(day)] = v
    return dict(series), {"district_days": len(seen), "cross_partition_conflicts_excluded": len(conflicts)}


def et_features(days: dict | None, cutoff: date, cfg: dict, prefix: str = "ctx_district_et") -> dict:
    sem = et_semantics(cfg)
    src = date.fromisoformat(cfg["temporal"]["source_start_date"])
    frac = float(cfg["eligibility"]["et_min_day_fraction"])
    guard = TimeGuard(cutoff, src)
    d = {k: v for k, v in (days or {}).items() if guard.admit(k)}
    f: dict = {}
    a, b = window(cutoff, 365)
    a2 = max(a, src)
    n = (b - a2).days + 1
    have = [d[a2 + timedelta(i)] for i in range(n) if (a2 + timedelta(i)) in d]
    f[f"{prefix}_days_observed_365d"] = len(have)
    f[f"{prefix}_coverage_ratio"] = len(have) / 365.0
    f[f"{prefix}_semantics_status"] = sem["status"]
    f[f"{prefix}_refused_after_cutoff"] = guard.refused_after_cutoff
    if not sem["numeric_allowed"]:
        return f
    for w in cfg["temporal"]["windows_days"]:
        wa, wb = window(cutoff, w)
        if wa < src:
            f[f"{prefix}_{w}d_total"] = None
            continue
        vs = [d[wa + timedelta(i)] for i in range(w) if (wa + timedelta(i)) in d]
        # sum of observed days only (missing days are not estimated); only when coverage >= et_min_day_fraction
        f[f"{prefix}_{w}d_total"] = sum(vs) if vs and len(vs) / w >= frac else None
    f[f"{prefix}_mean_daily_365d"] = statistics.fmean(have) if have and a >= src and len(have) / 365 >= frac else None
    f[f"{prefix}_unit"] = sem["unit"]
    return f
