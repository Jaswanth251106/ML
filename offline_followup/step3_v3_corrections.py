"""Step 3 v3 corrective release: derived-MS4 restriction (H1), year-aware H12 seasonal gate (H2), and
source-qualified daily rainfall candidates (H3).

Defects removed (independent verification, docs/milestone_reports/AQUAVIZ_STEP2_STEP3_V2_INDEPENDENT_VERIFICATION.md):
  H1  MS4 ("GPRS Water Level - AMSL4") is MS4 = C - GGZ at every co-reporting station, i.e. derived from GGZ, not an
      independent observation. It is removed from the primary allowlist; raw MS4 values stay untouched in the
      reconciled export and are listed in a derived-MS4 exclusion manifest.
  H2  v2 tested pre-monsoon by MONTH only, so March of year T-1 (after the post-monsoon round) counted as
      "pre-monsoon". v3 uses exact, year-aware intervals inside the H12 window and requires pre < post.
  H3  MPS mixes daily totals and sub-daily interval amounts. v3 classifies every station rain-day (24 h ending 08:30
      IST) by reporting regime. A single morning reading is never substituted for a daily total of a sub-daily
      day; two reports of the same day are never summed; incomplete or ambiguous days are excluded (never zero).

Inputs are read only and are never overwritten:
  data/processed/groundwater/reconciled_five_state_v1_20261209_v1/partitions   (GWL)
  data/processed/rainfall/step3_mps_v2_20261210                                  (accepted MPS, v2)
No SQLite checkpoint is opened by this module; checkpoint files are only hashed (db + -wal) before and after.

Outputs (new, versioned):
  data/audit/step3_v3_corrections_20261210/
  data/processed/groundwater/step3_gwl_eligibility_v3_20261210/
  data/processed/rainfall/step3_mps_daily_v3_20261210/

Usage: python -B -m offline_followup.step3_v3_corrections {gwl|rain|all}
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import os
import shutil
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

RELEASE = "step3_v3_corrections_20261210"
GWL_PARTITIONS = "data/processed/groundwater/reconciled_five_state_v1_20261209_v1/partitions"
MPS_V2 = "data/processed/rainfall/step3_mps_v2_20261210"
AUDIT_DIR = f"data/audit/{RELEASE}"
GW_OUT = "data/processed/groundwater/step3_gwl_eligibility_v3_20261210"
RF_OUT = "data/processed/rainfall/step3_mps_daily_v3_20261210"
CHECKPOINTS = ("data/checkpoints/rainfall.sqlite", "data/checkpoints/groundwater.sqlite")
TARGET_YEARS = (2022, 2023, 2024, 2025)
PILOT_STATES = ("Madhya Pradesh", "Odisha", "Rajasthan")
SENTINELS = {-999.0, -999.999, 999.0, 999.999, -9999.0, 9999.0}

# ------------------------------------------------------------------ H1: datatype contract
DATATYPE_CONTRACT = {
    "GGZ": {"description": "GPRS-Water Level", "datum": "DEPTH_BELOW_GROUND (negative = below ground)",
            "primary_allowed": True, "status": "SIGN_CONVENTION_EMPIRICAL", "derived_from": None},
    "HGZ": {"description": "MANUAL-Water Level", "datum": "DEPTH_BELOW_GROUND (positive = below ground)",
            "primary_allowed": True, "status": "SIGN_CONVENTION_EMPIRICAL", "derived_from": None},
    "MS4": {"description": "GPRS Water Level - AMSL4", "datum": "LABELLED AMSL; MS4 = C - GGZ (derived)",
            "primary_allowed": False, "status": "DERIVED_FROM_GGZ_RESTRICTED", "derived_from": "GGZ"},
    "MSL": {"description": "Manual Water Level - AMSL", "datum": "LABELLED AMSL; 99.7% of values negative",
            "primary_allowed": False, "status": "DATUM_UNVERIFIED_RESTRICTED", "derived_from": None},
}
PRIMARY_GWL_ALLOWLIST = frozenset(k for k, v in DATATYPE_CONTRACT.items() if v["primary_allowed"])
DERIVATION_STD_TOL_M = 0.01


def check_feature_codes(codes) -> None:
    """Refuse any GWL datatype outside the primary allowlist, and any derived code next to its parent."""
    codes = set(codes)
    bad = sorted(c for c in codes if c not in PRIMARY_GWL_ALLOWLIST)
    for c in sorted(codes):
        parent = DATATYPE_CONTRACT.get(c, {}).get("derived_from")
        if parent and parent in codes:
            raise ValueError(f"{c} is derived from {parent}; they must not enter a model as independent information")
    if bad:
        raise ValueError(f"datatype(s) not in the primary GWL allowlist {sorted(PRIMARY_GWL_ALLOWLIST)}: {bad}")


def derivation_stats(pairs) -> tuple[int, float | None, float | None]:
    """pairs of (ms4, ggz) at identical station+timestamp -> (n, mean C, std C) with C = ms4 + ggz."""
    n, s, ss = 0, 0.0, 0.0
    for m, g in pairs:
        c = m + g
        n += 1; s += c; ss += c * c
    if n == 0:
        return 0, None, None
    mean = s / n
    return n, mean, math.sqrt(max(ss / n - mean * mean, 0.0))


def derivation_verdict(n: int, std: float | None, min_pairs: int = 10) -> str:
    if n == 0:
        return "NO_GGZ_PAIR_DERIVATION_UNVERIFIED"
    if n < min_pairs:
        return "TOO_FEW_PAIRS_INCONCLUSIVE"
    return "DERIVED_FROM_GGZ_CONFIRMED" if std <= DERIVATION_STD_TOL_M else "NOT_CONSTANT_REVIEW"


def depth_reading(val: float | None, code: str) -> tuple[str, float | None]:
    """Strict depth (m below ground) for GGZ/HGZ under the EMPIRICAL sign convention; never abs()."""
    if code not in PRIMARY_GWL_ALLOWLIST:
        return "NOT_A_PRIMARY_DEPTH_CODE", None
    if val is None or not math.isfinite(val) or val in SENTINELS:
        return "SIGN_INVALID", None
    if abs(val) > 500.0:
        return "DEPTH_EXTREME_GT_500M", None
    if val == 0.0:
        return "ZERO_DEPTH_REVIEW", None
    if code == "GGZ":
        return ("SIGN_CONVENTION_EMPIRICAL", -val) if val < 0 else ("SIGN_AMBIGUOUS", None)
    if code == "HGZ":
        return ("SIGN_CONVENTION_EMPIRICAL", val) if val > 0 else ("SIGN_AMBIGUOUS", None)
    return "NOT_A_PRIMARY_DEPTH_CODE", None


def classify_gwl_code(code: str) -> str:
    return DATATYPE_CONTRACT.get(code, {}).get("status", "UNKNOWN_DATATYPE_RESTRICTED")


# ------------------------------------------------------------------ H2: year-aware H12 seasons
def h12_window(target_year: int) -> tuple[date, date]:
    """ADR-0017: look-back 1 April T-2 .. 31 March T-1 (inclusive); cutoff C(T) = 31 March T-1."""
    return date(target_year - 2, 4, 1), date(target_year - 1, 3, 31)


def season_intervals(target_year: int) -> dict[str, tuple[date, date]]:
    y = target_year - 2
    iv = {
        "window": h12_window(target_year),
        "pre_monsoon_AM": (date(y, 4, 1), date(y, 5, 31)),            # recommended candidate (operator approval)
        "pre_monsoon_june_flag": (date(y, 6, 1), date(y, 6, 30)),     # sensitivity only
        "post_monsoon_OND": (date(y, 10, 1), date(y, 12, 31)),
        "late_window_march_recession": (date(y + 1, 3, 1), date(y + 1, 3, 31)),   # never a pair's pre-monsoon
    }
    ws, we = iv["window"]
    for k, (s, e) in iv.items():
        assert ws <= s <= e <= we, (target_year, k)
    assert iv["pre_monsoon_AM"][1] < iv["post_monsoon_OND"][0]
    return iv


def _mask(ws: date, s: date, e: date) -> int:
    a, b = (s - ws).days, (e - ws).days
    return ((1 << (b - a + 1)) - 1) << a


SEASON_MASKS = {}
for _t in TARGET_YEARS:
    _iv = season_intervals(_t)
    _ws = _iv["window"][0]
    SEASON_MASKS[_t] = {k: _mask(_ws, *v) for k, v in _iv.items()}


def day_index(target_year: int, d: date) -> int | None:
    ws, we = h12_window(target_year)
    return (d - ws).days if ws <= d <= we else None


def target_years_for(d: date) -> list[int]:
    return [t for t in TARGET_YEARS if h12_window(t)[0] <= d <= h12_window(t)[1]]


def _lowbit(x: int) -> int:
    return (x & -x).bit_length() - 1


def evaluate_station_window(target_year: int, n_readings: int, daymask: int, mode: str) -> dict:
    """Year-aware gate. Primary: >= 4 readings AND a reading in April-May T-2 AND one in Oct-Dec T-2, pre < post.
    The manual two-reading experiment is reported separately and never alters the primary flag."""
    m = SEASON_MASKS[target_year]
    pre, post = daymask & m["pre_monsoon_AM"], daymask & m["post_monsoon_OND"]
    has_pair = bool(pre) and bool(post) and _lowbit(pre) < (post.bit_length() - 1)
    june = bool(daymask & m["pre_monsoon_june_flag"])
    march = bool(daymask & m["late_window_march_recession"])
    old_mam = bool(daymask & (m["pre_monsoon_AM"] | m["late_window_march_recession"])) and bool(post)
    old_amj = bool(daymask & (m["pre_monsoon_AM"] | m["pre_monsoon_june_flag"])) and bool(post)
    return {
        "n_readings": n_readings, "n_days": bin(daymask).count("1"),
        "has_pre_AM": bool(pre), "has_post_OND": bool(post), "has_june_T2": june, "has_march_T1": march,
        "pre_before_post": has_pair,
        "primary_eligible_ge4_same_cycle": n_readings >= 4 and has_pair,
        "sensitivity_june_pre_ge4": n_readings >= 4 and bool(post) and (has_pair or june),
        "experimental_manual_ge2_same_cycle": (mode == "Manual" and n_readings >= 2 and has_pair) if mode == "Manual" else None,
        "v2_month_only_MAM_ge4": n_readings >= 4 and old_mam,
        "v2_month_only_AMJ_ge4": n_readings >= 4 and old_amj,
    }


# ------------------------------------------------------------------ H3: rainfall regimes
DAILY_TIMES = ("08:00", "08:30")
SYNOPTIC_PREV = ("11:30", "14:30", "17:30", "20:30", "23:30")
SYNOPTIC_CURR = ("02:30", "05:30", "08:30")


def rain_day(dtime: str) -> str:
    """24 h ending 08:30 IST: a reading at or before 08:30 belongs to its own date, later ones to the next date."""
    d, t = dtime[:10], dtime[11:16]
    return d if t <= "08:30" else (date.fromisoformat(d) + timedelta(days=1)).isoformat()


def _slots(readings, day: str):
    prev = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    out = []
    for r in readings:
        rd, rt = r[0][:10], r[0][11:16]
        out.append(("P" if rd == prev else "C" if rd == day else "?", rt))
    return out


def classify_rain_day(day: str, readings: list, neighbour_subdaily: bool) -> tuple[str, str, float | None]:
    """readings: list of (dtime, value, ...) inside (day-1 08:30, day 08:30].
    Returns (decision, regime, daily_mm). decision is ACCEPTED_TIER_A, CANDIDATE_TIER_B or EXCLUDED_<reason>."""
    vals = [r[1] for r in readings]
    if any(v is None or not isinstance(v, (int, float)) or not math.isfinite(v) for v in vals):
        return "EXCLUDED_NULL_OR_NONNUMERIC", "UNKNOWN", None
    if any(v < 0 for v in vals):
        return "EXCLUDED_NEGATIVE_VALUE", "UNKNOWN", None
    slots = _slots(readings, day)
    sset = set(slots)
    if len(slots) != len(sset):
        return "EXCLUDED_REPEATED_TIMESTAMP", "UNKNOWN", None
    if len(slots) == 1 and slots[0][0] == "C" and slots[0][1] in DAILY_TIMES:
        if neighbour_subdaily:
            return "EXCLUDED_AMBIGUOUS_ADJACENT_SUBDAILY", "SINGLE_MORNING_REPORT_NEXT_TO_SUBDAILY_DAYS", None
        return "ACCEPTED_TIER_A", "SINGLE_DAILY_REPORT", float(vals[0])
    if sset == {("C", "08:00"), ("C", "08:30")}:
        if neighbour_subdaily:
            return "EXCLUDED_AMBIGUOUS_ADJACENT_SUBDAILY", "DUAL_MORNING_REPORT_NEXT_TO_SUBDAILY_DAYS", None
        if vals[0] == vals[1]:
            return "ACCEPTED_TIER_A", "DUPLICATE_DAILY_REPORT_COLLAPSED", float(vals[0])
        return "EXCLUDED_CONFLICTING_DUAL_DAILY_REPORT", "DUAL_MORNING_REPORT", None
    syn = {("P", t) for t in SYNOPTIC_PREV} | {("C", t) for t in SYNOPTIC_CURR}
    if sset == syn:
        return "CANDIDATE_TIER_B", "EIGHT_THREE_HOUR_INTERVALS", round(sum(vals), 3)
    if sset < syn:
        return "EXCLUDED_INCOMPLETE_THREE_HOUR_INTERVALS", "PARTIAL_THREE_HOURLY", None
    if syn < sset:
        return "EXCLUDED_THREE_HOURLY_PLUS_EXTRA_REPORT", "MIXED_THREE_HOURLY_AND_DAILY", None
    if all(t.endswith(":00") for _, t in slots) and len(slots) >= 12:
        return "EXCLUDED_UNVERIFIED_HOURLY_REGIME", "HOURLY", None
    if len(slots) == 1:
        return "EXCLUDED_UNVERIFIED_REPORT_TIME", "SINGLE_REPORT_NONSTANDARD_TIME", None
    return "EXCLUDED_UNVERIFIED_SUBDAILY_COMBINATION", "OTHER_SUBDAILY", None


def is_subdaily_day(readings) -> bool:
    """True when a rain-day window holds any reading other than a morning daily report."""
    return any(not (r[0][11:16] in DAILY_TIMES) for r in readings) or len(readings) > 2


# ------------------------------------------------------------------ helpers
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def sqlite_file_set_digest(db: Path) -> dict:
    """Fingerprint of a SQLite checkpoint as stored on disk: the main file AND its -wal (committed pages may live
    only in the WAL). The -shm (wal-index) is volatile and recorded by size/mtime only. Never opens the database."""
    out = {}
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(db) + suffix)
        if not p.exists():
            out[suffix or "db"] = None
            continue
        st = p.stat()
        rec = {"size": st.st_size, "mtime_ns": st.st_mtime_ns}
        if suffix != "-shm":
            rec["sha256"] = sha256_file(p)
        out[suffix or "db"] = rec
    return out


def _write_csv_gz(path: Path, fields: list[str], rows) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    n = 0
    with gzip.open(tmp, "wt", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r); n += 1
    with gzip.open(tmp, "rb") as f:             # read to end: refuses a truncated stream
        while f.read(1 << 20):
            pass
    os.replace(tmp, path)
    return n, sha256_file(path)


def _write_csv(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields or (list(rows[0].keys()) if rows else ["empty"]))
        w.writeheader(); w.writerows(rows)
    os.replace(tmp, path)


def _fresh_dir(d: Path) -> Path:
    """Build into <d>.__building__, never touching an existing published version."""
    if d.exists() and any(d.iterdir()):
        raise RuntimeError(f"{d} already exists; v3 never overwrites a published release")
    b = d.with_name(d.name + ".__building__")
    if b.exists():
        shutil.rmtree(b)
    b.mkdir(parents=True)
    return b


def _publish(building: Path, final: Path) -> None:
    if final.exists():
        final.rmdir()                               # only an empty placeholder can be here (checked in _fresh_dir)
    os.replace(building, final)


# ------------------------------------------------------------------ GWL run
def run_gwl(root: Path) -> dict:
    pdir = root / GWL_PARTITIONS
    audit = root / AUDIT_DIR
    audit.mkdir(parents=True, exist_ok=True)
    files = sorted(pdir.rglob("*.csv.gz"))
    input_hashes = {str(p.relative_to(root)).replace("\\", "/"): sha256_file(p) for p in files}

    def rows():
        for gz in files:
            with gzip.open(gz, "rt", encoding="utf-8", newline="") as f:
                r = csv.reader(f); h = next(r); ix = {k: h.index(k) for k in h}
                for row in r:
                    yield gz, ix, row

    # pass 1: MS4 values per (state, agency, station, time), hashed keys (bounded memory)
    def hk(*parts):
        return int.from_bytes(hashlib.blake2b("|".join(parts).encode(), digest_size=8).digest(), "little")
    ms4 = {}
    ms4_station = {}
    for gz, ix, row in rows():
        if row[ix["datatype_code"]] != "MS4":
            continue
        st, ag, sc, md, dt = (row[ix[k]] for k in ("state", "agency", "station_code", "acquisition_mode", "data_time"))
        try:
            v = float(row[ix["data_value"]])
        except ValueError:
            v = None
        if v is not None and math.isfinite(v):
            ms4[hk(st, ag, sc, dt)] = v
        s = ms4_station.setdefault((st, ag, md, sc), {"rows": 0, "gt500": 0, "first": dt, "last": dt, "files": set()})
        s["rows"] += 1; s["gt500"] += v is not None and math.isfinite(v) and abs(v) > 500
        s["first"] = min(s["first"], dt); s["last"] = max(s["last"], dt)
        s["files"].add(gz.name)

    # pass 2: derivation join, sign evidence, station-window seasonal accumulators
    deriv = defaultdict(lambda: [0, 0.0, 0.0])           # (state, agency, station) -> n, sumC, sumC2
    sign = defaultdict(lambda: [0, 0])                    # (state, agency, mode, station) -> expected, opposite
    win = {}                                              # (state, T, mode, agency, station) -> [n, mask, codes, lat, lon]
    status = Counter()
    total = 0
    for gz, ix, row in rows():
        total += 1
        dc = row[ix["datatype_code"]]
        st, ag, sc, md, dt = (row[ix[k]] for k in ("state", "agency", "station_code", "acquisition_mode", "data_time"))
        try:
            v = float(row[ix["data_value"]])
        except ValueError:
            v = None
        if dc not in ("GGZ", "HGZ"):
            status[(dc, md, classify_gwl_code(dc))] += 1
            continue
        s, depth = depth_reading(v, dc)
        status[(dc, md, s)] += 1
        if s in ("SIGN_CONVENTION_EMPIRICAL", "SIGN_AMBIGUOUS"):
            sign[(st, ag, md, sc)][0 if s == "SIGN_CONVENTION_EMPIRICAL" else 1] += 1
        if dc == "GGZ" and v is not None and math.isfinite(v):
            m = ms4.get(hk(st, ag, sc, dt))
            if m is not None:
                a = deriv[(st, ag, sc)]; c = m + v; a[0] += 1; a[1] += c; a[2] += c * c
        if depth is None:
            continue
        try:
            d = date.fromisoformat(dt[:10])
        except ValueError:
            continue
        for t in target_years_for(d):
            k = (st, t, md, ag, sc)
            bit = 1 << day_index(t, d)
            w = win.get(k)
            if w is None:
                win[k] = [1, bit, {dc}, row[ix["latitude"]], row[ix["longitude"]]]
            else:
                w[0] += 1; w[1] |= bit; w[2].add(dc)

    # station sign classes (expected sign share over non-zero, finite, |v| <= 500 depth readings)
    def sign_class(e, o):
        n = e + o
        if n == 0:
            return "ZERO_ONLY"
        if o == 0:
            return "ALL_EXPECTED"
        if e == 0:
            return "ALL_REVERSED"
        return "MIXED_GE90" if e / n >= 0.9 else "MIXED_UNSTABLE"
    scls = {k: sign_class(*v) for k, v in sign.items()}

    # derived-MS4 manifest
    ms4_rows = []
    verdicts = Counter(); rows_by_verdict = Counter(); gt500_by_verdict = Counter()
    for (st, ag, md, sc), s in sorted(ms4_station.items()):
        n, sc_sum, sc_sq = deriv.get((st, ag, sc), [0, 0.0, 0.0])
        mean = sc_sum / n if n else None
        std = math.sqrt(max(sc_sq / n - mean * mean, 0.0)) if n else None
        verdict = derivation_verdict(n, std)
        verdicts[verdict] += 1; rows_by_verdict[verdict] += s["rows"]; gt500_by_verdict[verdict] += s["gt500"]
        ms4_rows.append({"state": st, "agency": ag, "acquisition_mode": md, "station_code": sc,
                         "ms4_rows": s["rows"], "ms4_rows_gt_500m": s["gt500"], "first_time": s["first"],
                         "last_time": s["last"], "ggz_pairs_same_timestamp": n,
                         "constant_C_mean_m": f"{mean:.3f}" if mean is not None else "",
                         "constant_C_std_m": f"{std:.6f}" if std is not None else "",
                         "derivation_verdict": verdict, "feature_status": "EXCLUDED_DERIVED_MS4_RESTRICTED",
                         "raw_values_preserved_in": "; ".join(sorted(s["files"]))})
    _write_csv(audit / "derived_ms4_exclusion_manifest.csv", ms4_rows)

    # station-window eligibility (published, versioned)
    gw_build = _fresh_dir(root / GW_OUT)
    fields = ["state", "target_year", "acquisition_mode", "agency", "station_code", "datatype_codes", "latitude",
              "longitude", "station_sign_class", "n_readings", "n_days", "has_pre_AM", "has_post_OND",
              "has_june_T2", "has_march_T1", "pre_before_post", "primary_eligible_ge4_same_cycle",
              "sensitivity_june_pre_ge4", "experimental_manual_ge2_same_cycle", "v2_month_only_MAM_ge4",
              "v2_month_only_AMJ_ge4", "sign_class_restricted_primary"]
    agg = Counter()

    def gen():
        for (st, t, md, ag, sc), (n, mask, codes, lat, lon) in sorted(win.items()):
            e = evaluate_station_window(t, n, mask, md)
            cls = scls.get((st, ag, md, sc), "ZERO_ONLY")
            restricted = e["primary_eligible_ge4_same_cycle"] and cls in ("ALL_EXPECTED", "MIXED_GE90")
            k = (st, t, md)
            agg[k + ("stations_with_strict_depth",)] += 1
            for col in ("primary_eligible_ge4_same_cycle", "sensitivity_june_pre_ge4", "v2_month_only_MAM_ge4",
                        "v2_month_only_AMJ_ge4"):
                agg[k + (col,)] += bool(e[col])
            agg[k + ("experimental_manual_ge2_same_cycle",)] += bool(e["experimental_manual_ge2_same_cycle"])
            agg[k + ("ge4_with_march_T1_but_no_AM_pre",)] += (n >= 4 and e["has_march_T1"] and not e["has_pre_AM"]
                                                             and e["has_post_OND"])
            agg[k + ("sign_class_restricted_primary",)] += restricted
            yield {"state": st, "target_year": t, "acquisition_mode": md, "agency": ag, "station_code": sc,
                   "datatype_codes": "+".join(sorted(codes)), "latitude": lat, "longitude": lon,
                   "station_sign_class": cls, **{c: e[c] for c in fields if c in e},
                   "sign_class_restricted_primary": restricted}
    n_rows, sha = _write_csv_gz(gw_build / "gwl_station_window_eligibility_v3.csv.gz", fields, gen())
    cov_rows = []
    for st, t, md in sorted({k[:3] for k in agg}):
        k = (st, t, md)
        cov_rows.append({"state": st, "target_year": t, "acquisition_mode": md,
                         "window": "%s..%s" % h12_window(t),
                         "stations_with_strict_depth": agg[k + ("stations_with_strict_depth",)],
                         "v2_month_only_MAM_ge4": agg[k + ("v2_month_only_MAM_ge4",)],
                         "v2_month_only_AMJ_ge4": agg[k + ("v2_month_only_AMJ_ge4",)],
                         "v3_primary_ge4_same_cycle_AM": agg[k + ("primary_eligible_ge4_same_cycle",)],
                         "v3_primary_and_sign_class_restricted": agg[k + ("sign_class_restricted_primary",)],
                         "v3_sensitivity_june_pre_ge4": agg[k + ("sensitivity_june_pre_ge4",)],
                         "v3_experimental_manual_ge2_same_cycle": (agg[k + ("experimental_manual_ge2_same_cycle",)]
                                                                   if md == "Manual" else ""),
                         "v2_inflation_march_T1_only": agg[k + ("ge4_with_march_T1_but_no_AM_pre",)]})
    _write_csv(audit / "gwl_h12_seasonal_eligibility_v3.csv", cov_rows)
    _write_csv(audit / "h12_season_intervals.csv",
               [{"target_year": t, **{k: "%s..%s" % v for k, v in season_intervals(t).items()},
                 "window_days": (h12_window(t)[1] - h12_window(t)[0]).days + 1, "cutoff": h12_window(t)[1]}
                for t in TARGET_YEARS])
    contract = {"schema": "aquaviz.step3.v3.gwl_feature_contract", "release": RELEASE,
                "primary_gwl_allowlist": sorted(PRIMARY_GWL_ALLOWLIST), "datatypes": DATATYPE_CONTRACT,
                "derivation_rule": f"MS4 + GGZ constant (std <= {DERIVATION_STD_TOL_M} m) at identical station and "
                                   "timestamp => MS4 derived from GGZ",
                "seasonal_gate": {"primary": ">= 4 strict depth readings in the H12 window AND >= 1 reading in "
                                             "1 Apr-31 May T-2 AND >= 1 reading in 1 Oct-31 Dec T-2 (pre < post)",
                                  "status": "April-May is the RECOMMENDED CANDIDATE pending operator approval",
                                  "march_T1": "recorded as late-window recession reading; never a pre-monsoon value",
                                  "june_T2": "sensitivity flag only",
                                  "manual_two_reading": "experimental column; never changes the primary flag"},
                "sign_policy_pending_operator": "GGZ<0 / HGZ>0 as depth is EMPIRICAL; "
                                                "sign_class_restricted_primary limits to ALL_EXPECTED or MIXED_GE90",
                "modes": "Manual and Telemetric are separate variants; the 627 RJ conflicts stay outside the "
                         "partitions (quarantined_conflicts.csv.gz)"}
    (gw_build / "gwl_feature_contract_v3.json").write_text(json.dumps(contract, indent=1, default=str), encoding="utf-8")
    manifest = {"schema": "aquaviz.step3.v3.gwl_eligibility", "release": RELEASE, "generated_utc": _now(),
                "status": "BUILT_PENDING_INDEPENDENT_VERIFICATION", "input_partitions_sha256": input_hashes,
                "files": {"gwl_station_window_eligibility_v3.csv.gz": {"rows": n_rows, "sha256": sha}},
                "total_input_rows": total}
    (gw_build / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    _publish(gw_build, root / GW_OUT)
    after = {k: sha256_file(root / k) for k in input_hashes}
    summary = {"schema": "aquaviz.step3.v3.gwl_summary", "release": RELEASE, "generated_utc": _now(),
               "total_input_rows": total,
               "status_by_code_mode": {"|".join(k): v for k, v in sorted(status.items())},
               "ms4_stations": len(ms4_station), "ms4_rows": sum(s["rows"] for s in ms4_station.values()),
               "ms4_derivation_verdict_stations": dict(verdicts),
               "ms4_rows_by_verdict": dict(rows_by_verdict),
               "ms4_rows_gt_500m_by_verdict": dict(gt500_by_verdict),
               "ms4_rows_gt_500m_total": sum(gt500_by_verdict.values()),
               "station_sign_classes": dict(Counter(scls.values())),
               "station_window_rows": n_rows,
               "inputs_unchanged": after == input_hashes}
    (audit / "gwl_v3_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    if not summary["inputs_unchanged"]:
        raise RuntimeError("GWL input partitions changed during the run")
    return summary


# ------------------------------------------------------------------ rainfall run
def _read_mps_state(state_dir: Path):
    manual = defaultdict(list)
    tele = Counter()
    pool = {}
    for p in sorted(state_dir.rglob("*.jsonl.gz")):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for line in f:
                o = json.loads(line)
                if o["acquisition_mode"] != "Manual":
                    tele[(o["agency"], o["acquisition_mode"], o["station_code"])] += 1
                    continue
                ref = pool.setdefault(o["raw_file"], o["raw_file"])
                manual[(pool.setdefault(o["agency"], o["agency"]), o["station_code"])].append(
                    (o["data_time"], o["data_value"], ref, o["page_row"], o.get("identical_copies", 1),
                     o.get("latitude"), o.get("longitude")))
    return manual, tele


def build_daily_for_station(obs: list) -> list[tuple]:
    """obs sorted by time -> list of (rain_day, decision, regime, value, readings)."""
    by_day = defaultdict(list)
    for r in obs:
        by_day[rain_day(r[0])].append(r)
    sub = {d: is_subdaily_day(rs) for d, rs in by_day.items()}
    out = []
    for d in sorted(by_day):
        dd = date.fromisoformat(d)
        nb = sub.get((dd - timedelta(days=1)).isoformat(), False) or sub.get((dd + timedelta(days=1)).isoformat(), False)
        dec, reg, val = classify_rain_day(d, sorted(by_day[d]), nb)
        out.append((d, dec, reg, val, by_day[d]))
    return out


def coverage_threshold_days(expected: int, fraction: float) -> int:
    return math.ceil(round(fraction * expected, 9))


def run_rain(root: Path) -> dict:
    src = root / MPS_V2
    audit = root / AUDIT_DIR
    audit.mkdir(parents=True, exist_ok=True)
    v2_manifest = json.loads((src / "export_manifest.json").read_text(encoding="utf-8"))
    in_files = sorted(src.rglob("*.jsonl.gz")) + [src / "mps_conflict_quarantine.csv.gz", src / "export_manifest.json"]
    input_hashes = {str(p.relative_to(root)).replace("\\", "/"): sha256_file(p) for p in in_files}
    for f in v2_manifest["partitions"]:
        if input_hashes.get(f"{MPS_V2}/{f['path']}") != f["sha256"]:
            raise RuntimeError(f"v2 MPS partition {f['path']} does not match its manifest; refusing to build")
    ck_before = {c: sqlite_file_set_digest(root / c) for c in CHECKPOINTS}

    build = _fresh_dir(root / RF_OUT)
    shutil.copy2(src / "mps_conflict_quarantine.csv.gz", build / "mps_conflict_quarantine_v2_preserved.csv.gz")
    day_fields = ["state", "agency", "acquisition_mode", "station_code", "rain_day", "period_start_exclusive",
                  "period_end_inclusive", "daily_mm", "aggregation_tier", "primary_eligible", "regime",
                  "verified_zero", "n_readings", "reading_times", "identical_copies_total", "latitude", "longitude",
                  "source_refs"]
    exc_fields = ["state", "agency", "station_code", "rain_day", "decision", "regime", "n_readings",
                  "reading_times", "values", "source_refs"]
    windows = {t: h12_window(t) for t in TARGET_YEARS}
    decisions = Counter(); regimes = Counter(); per_agency = Counter()
    cov = Counter(); missing_rows = []
    part_writers = {}
    tele_rows = []
    exc_path = build / "rainfall_daily_exclusion_manifest.csv.gz.part"
    exc_fh = gzip.open(exc_path, "wt", encoding="utf-8", newline="")
    exc_w = csv.DictWriter(exc_fh, fieldnames=exc_fields); exc_w.writeheader()
    n_exc = 0

    def writer(st, yr):
        k = (st, yr)
        if k not in part_writers:
            p = build / f"state={st.replace(' ', '_')}" / f"year={yr}" / f"mps_daily_{st.replace(' ', '_')}_{yr}.csv.gz.part"
            p.parent.mkdir(parents=True, exist_ok=True)
            fh = gzip.open(p, "wt", encoding="utf-8", newline="")
            w = csv.DictWriter(fh, fieldnames=day_fields); w.writeheader()
            part_writers[k] = [p, fh, w, 0]
        return part_writers[k]

    for sdir in sorted(src.glob("state=*")):
        st = sdir.name.split("=", 1)[1].replace("_", " ")
        manual, tele = _read_mps_state(sdir)
        for (ag, md, sc), n in sorted(tele.items()):
            tele_rows.append({"state": st, "agency": ag, "acquisition_mode": md, "station_code": sc,
                              "rows": n, "decision": "EXCLUDED_TELEMETRIC_MODE_NOT_IN_MANUAL_DAILY_SCOPE"})
            decisions["EXCLUDED_TELEMETRIC_ROWS"] += n
        for (ag, sc), obs in sorted(manual.items()):
            obs.sort()
            days = build_daily_for_station(obs)
            acc_a = defaultdict(int); acc_ab = defaultdict(int); exc_by_t = defaultdict(Counter); any_by_t = defaultdict(int)
            for d, dec, reg, val, rs in days:
                decisions[dec] += 1; regimes[(st, ag, reg)] += 1; per_agency[(st, ag, dec)] += 1
                refs = ";".join(f"{r[2]}#{r[3]}" for r in rs)
                times = ";".join(r[0] for r in rs)
                dd = date.fromisoformat(d)
                ts = [t for t, (s, e) in windows.items() if s <= dd <= e]
                for t in ts:
                    any_by_t[t] += 1
                if dec in ("ACCEPTED_TIER_A", "CANDIDATE_TIER_B"):
                    tier = "A" if dec == "ACCEPTED_TIER_A" else "B"
                    pw = writer(st, d[:4])
                    pw[2].writerow({"state": st, "agency": ag, "acquisition_mode": "Manual", "station_code": sc,
                                    "rain_day": d, "period_start_exclusive": f"{(dd - timedelta(days=1)).isoformat()}T08:30:00",
                                    "period_end_inclusive": f"{d}T08:30:00", "daily_mm": val,
                                    "aggregation_tier": tier, "primary_eligible": tier == "A", "regime": reg,
                                    "verified_zero": tier == "A" and val == 0.0, "n_readings": len(rs),
                                    "reading_times": times, "identical_copies_total": sum(r[4] or 1 for r in rs),
                                    "latitude": rs[0][5], "longitude": rs[0][6], "source_refs": refs})
                    pw[3] += 1
                    for t in ts:
                        acc_ab[t] += 1
                        if tier == "A":
                            acc_a[t] += 1
                else:
                    exc_w.writerow({"state": st, "agency": ag, "station_code": sc, "rain_day": d, "decision": dec,
                                    "regime": reg, "n_readings": len(rs), "reading_times": times,
                                    "values": ";".join("null" if r[1] is None else str(r[1]) for r in rs),
                                    "source_refs": refs})
                    n_exc += 1
                    for t in ts:
                        exc_by_t[t][dec] += 1
            for t, (s, e) in windows.items():
                if not any_by_t[t]:
                    continue
                exp_days = (e - s).days + 1
                cov[(st, t, "stations_any_reading")] += 1
                if acc_a[t]:
                    cov[(st, t, "stations_any_tierA")] += 1
                for fr in (0.80, 0.90, 0.95):
                    need = coverage_threshold_days(exp_days, fr)
                    cov[(st, t, f"A_ge{int(fr * 100)}")] += acc_a[t] >= need
                    cov[(st, t, f"AB_ge{int(fr * 100)}")] += acc_ab[t] >= need
                missing_rows.append({"state": st, "agency": ag, "station_code": sc, "target_year": t,
                                     "window": f"{s}..{e}", "expected_days": exp_days,
                                     "days_with_any_reading": any_by_t[t], "accepted_tier_A_days": acc_a[t],
                                     "accepted_tier_A_or_B_days": acc_ab[t],
                                     "missing_days_no_reading": exp_days - any_by_t[t],
                                     "excluded_days": sum(exc_by_t[t].values()),
                                     "excluded_by_reason": json.dumps(dict(exc_by_t[t]), sort_keys=True),
                                     "tier_A_completeness": f"{acc_a[t] / exp_days:.4f}"})
        del manual
    exc_fh.close()
    files = {}
    for (st, yr), (p, fh, w, n) in sorted(part_writers.items()):
        fh.close()
        with gzip.open(p, "rb") as f:
            while f.read(1 << 20):
                pass
        final = p.with_name(p.name[:-5]); os.replace(p, final)
        files[str(final.relative_to(build)).replace("\\", "/")] = {"rows": n, "sha256": sha256_file(final)}
    final_exc = exc_path.with_name(exc_path.name[:-5]); os.replace(exc_path, final_exc)
    _write_csv(build / "telemetric_mps_excluded_by_station.csv", tele_rows)
    _write_csv(build / "rainfall_station_window_missing_day_manifest.csv", missing_rows)
    sens = []
    for st in PILOT_STATES:
        for t in TARGET_YEARS:
            s, e = windows[t]
            exp_days = (e - s).days + 1
            sens.append({"state": st, "target_year": t, "window": f"{s}..{e}", "expected_days": exp_days,
                         "min_days_80": coverage_threshold_days(exp_days, .8),
                         "min_days_90": coverage_threshold_days(exp_days, .9),
                         "min_days_95": coverage_threshold_days(exp_days, .95),
                         "manual_stations_any_reading": cov[(st, t, "stations_any_reading")],
                         "stations_any_tierA_day": cov[(st, t, "stations_any_tierA")],
                         "tierA_ge80": cov[(st, t, "A_ge80")], "tierA_ge90": cov[(st, t, "A_ge90")],
                         "tierA_ge95": cov[(st, t, "A_ge95")],
                         "tierA_or_B_ge80": cov[(st, t, "AB_ge80")], "tierA_or_B_ge90": cov[(st, t, "AB_ge90")],
                         "tierA_or_B_ge95": cov[(st, t, "AB_ge95")]})
    _write_csv(audit / "mps_daily_h12_coverage_sensitivity_v3.csv", sens)
    _write_csv(audit / "mps_daily_decisions_by_agency.csv",
               [{"state": k[0], "agency": k[1], "decision": k[2], "station_days": v} for k, v in sorted(per_agency.items())])
    _write_csv(audit / "mps_daily_regimes_by_agency.csv",
               [{"state": k[0], "agency": k[1], "regime": k[2], "station_days": v} for k, v in sorted(regimes.items())])
    q_ok = sha256_file(build / "mps_conflict_quarantine_v2_preserved.csv.gz") == v2_manifest["quarantine_file"]["sha256"]
    manifest = {"schema": "aquaviz.step3.v3.mps_daily", "release": RELEASE, "generated_utc": _now(),
                "status": "BUILT_PENDING_INDEPENDENT_VERIFICATION", "source": MPS_V2,
                "rain_day": "24 h period (D-1 08:30, D 08:30] IST, labelled D (IMD convention)",
                "tiers": {"A": "single morning daily report, or an identical 08:00+08:30 pair collapsed to one value; "
                               "24 h-total semantics PROVISIONAL (standard SRG practice, not stated by the source)",
                          "B": "sum of exactly eight 3-hour synoptic interval amounts tiling the rain-day; interval "
                               "semantics EMPIRICAL (not documented); primary_eligible=false pending operator approval"},
                "never": ["zero-fill a missing day", "sum two reports of the same day",
                          "use one morning reading as the total of a sub-daily day", "average conflicting values"],
                "files": files, "exclusion_manifest_rows": n_exc,
                "decisions_station_days": dict(decisions),
                "quarantine_v2_preserved_sha256_match": q_ok, "input_sha256": input_hashes}
    (build / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    _publish(build, root / RF_OUT)
    after = {k: sha256_file(root / k) for k in input_hashes}
    ck_after = {c: sqlite_file_set_digest(root / c) for c in CHECKPOINTS}

    def strip_shm(d):
        return {c: {k: v for k, v in x.items() if k != "-shm"} for c, x in d.items()}
    summary = {"schema": "aquaviz.step3.v3.rain_summary", "release": RELEASE, "generated_utc": _now(),
               "decisions_station_days": dict(decisions), "exclusion_manifest_rows": n_exc,
               "daily_rows_written": sum(f["rows"] for f in files.values()),
               "quarantine_v2_preserved_sha256_match": q_ok,
               "inputs_unchanged": after == input_hashes,
               "checkpoint_db_and_wal_unchanged": strip_shm(ck_before) == strip_shm(ck_after),
               "checkpoints_before": ck_before, "checkpoints_after": ck_after}
    (audit / "rain_v3_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    if not (summary["inputs_unchanged"] and summary["checkpoint_db_and_wal_unchanged"] and q_ok):
        raise RuntimeError("source immutability check failed; see rain_v3_summary.json")
    return summary


def main(argv: list[str]) -> int:
    root = Path(".")
    what = argv[0] if argv else "all"
    if what in ("gwl", "all"):
        print(json.dumps({k: v for k, v in run_gwl(root).items() if k != "status_by_code_mode"}, indent=1))
    if what in ("rain", "all"):
        print(json.dumps({k: v for k, v in run_rain(root).items() if not k.startswith("checkpoints_")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
