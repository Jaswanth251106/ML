"""Daily station dataset for the files in Manual/, built from the existing NWDP normalized partitions.

Reads only. Manual files are matched to partitions by SHA-256. Writes data/processed/manual/.
No sign flip, unit conversion or gap filling. Rainfall is NOT summed: whether the published values are
hourly amounts or running totals is unverified. The exclusion limits below are screening assumptions,
not source-documented rules; excluded readings are counted per station-day.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "processed" / "manual"
GW_ABS_LIMIT_M = 200.0        # |level| above this is excluded
GW_SENTINEL = -999.999
RAIN_MAX_MM = 2000.0          # larger values are excluded; negatives are already quarantined upstream
RAIN_COUNTER_CEILING = 511.5  # 1023 x 0.5: assumed 10-bit counter ceiling, not rainfall

KEY = ["agency", "state_label", "district_label", "district_lgd", "station_id", "latitude", "longitude", "obs_date"]


def exclusion(kind: str, v: float) -> str | None:
    if kind == "groundwater":
        if abs(v - GW_SENTINEL) < 1e-6:
            return "sentinel_-999.999"
        return "abs_over_limit" if abs(v) > GW_ABS_LIMIT_M else None
    if v < 0:
        return "negative"
    if v == RAIN_COUNTER_CEILING:
        return "counter_ceiling_511.5"
    return "over_limit" if v > RAIN_MAX_MM else None


def build(kind: str, folder: str) -> dict:
    days: dict[tuple, list] = {}
    summary = {"files": [], "excluded": Counter(), "rows_read": 0}
    for src in sorted((ROOT / "Manual" / folder).glob("*.csv")):
        sha = hashlib.sha256(src.read_bytes()).hexdigest()
        parts = sorted((ROOT / "data/processed/nwdp" / kind / "partitions").glob(f"state=*/year=*/*__{sha[:12]}.csv.gz"))
        if not parts:
            raise SystemExit(f"no normalized partitions for {src.name}")
        rows = 0
        for part in parts:
            with gzip.open(part, "rt", encoding="utf-8", newline="") as fh:
                for r in csv.DictReader(fh):
                    rows += 1
                    entry = days.setdefault(tuple(r[k] for k in KEY), [[], 0, r["unit"]])
                    v = float(r["value"])
                    why = exclusion(kind, v)
                    if why:
                        entry[1] += 1
                        summary["excluded"][why] += 1
                    else:
                        entry[0].append((r["obs_time"], v))
        summary["files"].append({"file": src.name, "sha256": sha, "partitions": len(parts), "rows": rows})
        summary["rows_read"] += rows

    pattern = {}
    if kind == "rainfall":
        levels: dict[tuple, list] = {}
        for key, entry in days.items():
            levels.setdefault(key[:-1], []).extend(v for _, v in entry[0])
        for station, vals in levels.items():
            m = median(vals) if len(vals) >= 50 else None
            pattern[station] = ("too_few" if m is None else "low_values" if m <= 10
                                else "high_values_possible_running_total" if m > 100 else "unclear")
        summary["station_patterns"] = Counter(pattern.values())

    stats = ["n_used", "n_excluded", "min", "median", "max"]
    if kind == "rainfall":
        stats += ["first", "last", "station_value_pattern"]
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{kind}_station_daily.csv.gz"
    with gzip.open(path, "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(KEY + ["unit"] + stats)
        for key in sorted(days):
            readings, excluded, unit = days[key]
            readings.sort()
            vals = [v for _, v in readings]
            row = [len(vals), excluded] + ([min(vals), median(vals), max(vals)] if vals else ["", "", ""])
            if kind == "rainfall":
                row += ([vals[0], vals[-1]] if vals else ["", ""]) + [pattern[key[:-1]]]
            w.writerow(list(key) + [unit] + row)
    summary.update(output=path.relative_to(ROOT).as_posix(), station_days=len(days),
                   stations=len({k[:1] + k[4:7] for k in days}),
                   first_date=min(k[-1] for k in days), last_date=max(k[-1] for k in days))
    return summary


def main() -> None:
    result = {"groundwater": build("groundwater", "gw"), "rainfall": build("rainfall", "rf"),
              "limits": {"gw_abs_m": GW_ABS_LIMIT_M, "gw_sentinel": GW_SENTINEL, "rain_max_mm": RAIN_MAX_MM,
                         "rain_counter_ceiling_mm": RAIN_COUNTER_CEILING}}
    (OUT / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
