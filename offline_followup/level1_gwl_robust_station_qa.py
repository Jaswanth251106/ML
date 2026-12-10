"""Level 1 defect 1 — per-station robust outlier checks for groundwater levels (audit flags, never deletion).

    .venv\\Scripts\\python.exe -B -m offline_followup.level1_gwl_robust_station_qa [--out DIR]

Background. Step 3 v1 (offline_followup/step3_env_qa.py, kept unchanged as provenance) treated every value with
|v| > 500 m as an outlier for all datatypes. For elevation (MS4/MSL, metres above mean sea level) that is wrong:
plateau stations legitimately sit above 500 m. Step 3 v2/v3 already stopped applying it to elevation (they use the
physical range [-10, 6000] m). This module adds what was still missing: a per-station robust check that adapts to
each station's own level instead of one national cutoff.

Rule (per series = state, agency, acquisition mode, datatype code, station code; CONFLICT_FLAGGED and other
quality-flagged rows are left out, as everywhere else):
- Values failing the physical plausibility rules (sentinels, non-finite; elevation outside [-10, 6000] m via
  step3_env_qa_v2.validate_elevation_value; depth sentinel / |v| > 500 m / 0 via depth_physical_status) are counted
  as PHYSICALLY_INVALID and kept out of the robust statistics.
- With n >= MIN_N plausible readings: median m and robust scale s = max(1.4826 * MAD, FLOOR_M). A reading is a
  ROBUST_OUTLIER_HIGH / _LOW when |v - m| > K * s. Counts are also reported for K in SENSITIVITY_K.
- With fewer readings: INSUFFICIENT_HISTORY; nothing is flagged.

Flags are audit evidence only. They do not change the pinned GWL export, Step 3 v3 outputs or the Step 4 primary
features (operator-approved S4-D3 feature dictionary v1). Using them as exclusions is a separate operator decision
(proposed as L1-D1 in docs/handoffs/LEVEL1_SECURE_AND_UNBLOCK.md). The depth ceiling of 500 m below ground is a
physical-plausibility limit on depth, not the elevation cutoff, and stays.

Bounded memory: one state at a time; values are held in array('d') per series.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import sys
from array import array
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from offline_followup import step3_env_qa_v2 as v2

ROOT = Path(__file__).resolve().parents[1]
GWL_EXPORT = ROOT / "data" / "processed" / "groundwater" / "reconciled_five_state_v1_20261209_v1"
OUT_DEFAULT = ROOT / "data" / "audit" / "level1_gwl_robust_station_qa_20261210"
CODES = ("GGZ", "HGZ", "MS4", "MSL")
DEPTH_CODES = ("GGZ", "HGZ")
K = 6.0
SENSITIVITY_K = (4.0, 6.0, 10.0)
MIN_N = 10
FLOOR_M = 0.5
MAD_TO_SIGMA = 1.4826
OLD_V1_CUTOFF_M = 500.0


def depth_physical_status(val: float) -> str:
    """Physical plausibility for depth codes (sign handled later by the v3 sign contract)."""
    if not math.isfinite(val) or val in v2.SENTINELS:
        return "PHYSICALLY_INVALID_SENTINEL_OR_NONFINITE"
    if abs(val) > 500.0:
        return "PHYSICALLY_INVALID_DEPTH_GT_500M"
    if val == 0.0:
        return "PHYSICALLY_INVALID_ZERO_DEPTH"
    return "OK"


def physical_status(val: float, code: str) -> str:
    if code in DEPTH_CODES:
        return depth_physical_status(val)
    _, kept, reason = v2.validate_elevation_value(val, code)
    return "OK" if kept is not None else f"PHYSICALLY_INVALID_{reason}"


def median(sorted_vals: list[float]) -> float:
    n = len(sorted_vals)
    mid = n // 2
    return sorted_vals[mid] if n % 2 else (sorted_vals[mid - 1] + sorted_vals[mid]) / 2.0


def robust_summary(values, k: float = K, min_n: int = MIN_N, floor_m: float = FLOOR_M,
                   sensitivity_k: tuple[float, ...] = SENSITIVITY_K) -> dict:
    """Robust statistics and flag counts for one station series of physically plausible values."""
    vals = sorted(values)
    n = len(vals)
    out = {"n": n, "status": "INSUFFICIENT_HISTORY", "median": None, "mad_scaled": None, "scale_used": None,
           "flag_high": 0, "flag_low": 0, "min": vals[0] if vals else None, "max": vals[-1] if vals else None}
    for kk in sensitivity_k:
        out[f"flagged_k{kk:g}"] = 0
    if n < min_n:
        return out
    m = median(vals)
    mad = median(sorted(abs(v - m) for v in vals)) * MAD_TO_SIGMA
    s = max(mad, floor_m)
    out.update(status="ASSESSED", median=m, mad_scaled=mad, scale_used=s,
               flag_high=sum(1 for v in vals if v - m > k * s), flag_low=sum(1 for v in vals if m - v > k * s))
    for kk in sensitivity_k:
        out[f"flagged_k{kk:g}"] = sum(1 for v in vals if abs(v - m) > kk * s)
    return out


def flag_reading(v: float, summary: dict, k: float = K) -> str:
    """Flag for one reading given its station summary (for downstream use; the audit only counts)."""
    if summary["status"] != "ASSESSED":
        return summary["status"]
    d = v - summary["median"]
    if d > k * summary["scale_used"]:
        return "ROBUST_OUTLIER_HIGH"
    if -d > k * summary["scale_used"]:
        return "ROBUST_OUTLIER_LOW"
    return "OK"


def stream_state(files: list[Path]) -> tuple[dict, Counter]:
    series: dict[tuple, array] = {}
    phys: Counter = Counter()
    for p in files:
        with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                code = r["datatype_code"]
                if code not in CODES:
                    continue
                key = (r["state"], r["agency"], r["acquisition_mode"], code, r["station_code"])
                if r["quality_flags"]:
                    phys[key + ("EXCLUDED_QUALITY_FLAGGED",)] += 1
                    continue
                try:
                    v = float(r["data_value"])
                except ValueError:
                    phys[key + ("PHYSICALLY_INVALID_NONNUMERIC",)] += 1
                    continue
                st = physical_status(v, code)
                if st != "OK":
                    phys[key + (st,)] += 1
                    continue
                a = series.get(key)
                if a is None:
                    a = series[key] = array("d")
                a.append(v)
    return series, phys


def _write_csv_gz(path: Path, fields: list[str], rows) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    n = 0
    with open(tmp, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz, \
            io.TextIOWrapper(gz, encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)
            n += 1
    with gzip.open(tmp, "rb") as chk:
        while chk.read(1 << 20):
            pass
    tmp.replace(path)
    return n, hashlib.sha256(path.read_bytes()).hexdigest()


def _fmt(x):
    return "" if x is None else (f"{x:.4f}" if isinstance(x, float) else x)


def run(export: Path = GWL_EXPORT, out: Path = OUT_DEFAULT) -> dict:
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} exists and is not empty; outputs are versioned, never overwritten")
    pdir = export / "partitions"
    fields = ["state", "agency", "acquisition_mode", "datatype_code", "station_code", "status", "n_plausible",
              "median", "mad_scaled", "scale_used", "flag_high", "flag_low"] + \
             [f"flagged_k{kk:g}" for kk in SENSITIVITY_K] + \
             ["min", "max", "n_physically_invalid", "n_quality_flagged", "n_gt_500m", "n_gt_500m_robust_flagged"]
    rows, totals = [], Counter()
    for sdir in sorted(d for d in pdir.iterdir() if d.is_dir()):
        files = sorted(sdir.glob("*.csv.gz"))
        print(f"{sdir.name}: {len(files)} partition files", flush=True)
        series, phys = stream_state(files)
        invalid_by_series: Counter = Counter()
        for k5, c in phys.items():
            invalid_by_series[(k5[:5], "flag" if k5[5] == "EXCLUDED_QUALITY_FLAGGED" else "invalid")] += c
            totals[(k5[0], k5[3], k5[2], k5[5])] += c
        keys = sorted(set(series) | {k5[:5] for k5 in phys})
        for key in keys:
            vals = series.get(key, array("d"))
            s = robust_summary(vals)
            gt500 = [v for v in vals if v > OLD_V1_CUTOFF_M or v < -OLD_V1_CUTOFF_M]
            gt500_flagged = sum(1 for v in gt500 if flag_reading(v, s) in ("ROBUST_OUTLIER_HIGH", "ROBUST_OUTLIER_LOW"))
            st, ag, md, code, sc = key
            rows.append({"state": st, "agency": ag, "acquisition_mode": md, "datatype_code": code,
                         "station_code": sc, "status": s["status"], "n_plausible": s["n"],
                         "median": _fmt(s["median"]), "mad_scaled": _fmt(s["mad_scaled"]),
                         "scale_used": _fmt(s["scale_used"]), "flag_high": s["flag_high"], "flag_low": s["flag_low"],
                         **{f"flagged_k{kk:g}": s[f"flagged_k{kk:g}"] for kk in SENSITIVITY_K},
                         "min": _fmt(s["min"]), "max": _fmt(s["max"]),
                         "n_physically_invalid": invalid_by_series[(key, "invalid")],
                         "n_quality_flagged": invalid_by_series[(key, "flag")],
                         "n_gt_500m": len(gt500), "n_gt_500m_robust_flagged": gt500_flagged})
            g = (st, code, md)
            totals[g + ("series",)] += 1
            totals[g + (s["status"],)] += 1
            totals[g + ("readings_plausible",)] += s["n"]
            totals[g + ("readings_flagged_k6",)] += s["flag_high"] + s["flag_low"]
            totals[g + ("readings_gt_500m_plausible",)] += len(gt500)
            totals[g + ("readings_gt_500m_robust_flagged",)] += gt500_flagged
        del series, phys
    out.mkdir(parents=True, exist_ok=True)
    n, sha = _write_csv_gz(out / "gwl_station_robust_qa.csv.gz", fields, rows)
    summary = {
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "module": "offline_followup/level1_gwl_robust_station_qa.py",
        "module_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "input_export": str(export.relative_to(ROOT)) if export.is_relative_to(ROOT) else str(export),
        "input_manifest_sha256": hashlib.sha256((export / "export_manifest.json").read_bytes()).hexdigest(),
        "parameters": {"k": K, "sensitivity_k": list(SENSITIVITY_K), "min_n": MIN_N, "floor_m": FLOOR_M,
                       "mad_to_sigma": MAD_TO_SIGMA, "elevation_physical_range_m": [-10.0, 6000.0],
                       "depth_physical_ceiling_m": 500.0},
        "use": "AUDIT_FLAGS_ONLY_NOT_APPLIED_TO_FEATURES",
        "station_series": n,
        "station_file_sha256": sha,
        "totals_by_state_code_mode": {"|".join(map(str, k)): v for k, v in sorted(totals.items())},
    }
    (out / "gwl_robust_qa_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT_DEFAULT)
    ap.add_argument("--export", type=Path, default=GWL_EXPORT)
    a = ap.parse_args(argv)
    s = run(a.export, a.out)
    print(f"station series: {s['station_series']}; file sha256 {s['station_file_sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
