"""Step 3 v2 corrective environmental QA (offline, read-only on every source).

Fixes the four Step 3 verifier defects:
  1. Elevation (MS4, MSL, metres above mean sea level) no longer uses the depth `abs > 500` rule; it has its
     own physical range [-10, 6000] m. Depth (GGZ, HGZ, metres below ground) keeps the 500 m and sentinel rules.
  2. Depth sign: no blind abs(). The negative-GGZ / positive-HGZ convention is EMPIRICAL (dominant per source
     family, not yet confirmed by an official India-WRIS field definition). Opposite-sign values are flagged
     SIGN_AMBIGUOUS and kept out of the strict primary series. Per (state, agency, code, mode) evidence is written.
  3. Rainfall MPS: duplicates resolved on a source-qualified identity using an on-disk SQLite work file (bounded
     RAM). Exact duplicates collapse to one row with provenance; differing-value groups are quarantined with every
     value and source location; nothing is averaged or chosen. Missing days are never zero.
  4. Export integrity: partitions are written .part -> gzip-verified -> atomic rename, with a SHA-256 manifest and
     row accounting; an incomplete export is never published.

Outputs (versioned, nothing earlier overwritten):
  data/audit/step3_v2_corrections_20261210/          QA summaries, evidence CSVs, sensitivity tables
  data/processed/rainfall/step3_mps_v2_20261210/     accepted MPS rows (pilot states), manifest, quarantine
  data/interim/step3_v2_corrections_20261210/        disposable SQLite work file

Run:  .venv\\Scripts\\python.exe -B -m offline_followup.step3_env_qa_v2 gwl
      .venv\\Scripts\\python.exe -B -m offline_followup.step3_env_qa_v2 mps
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
import os
import shutil
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from level2_rainfall.src.rainfall_coverage import _Partitions, verify_gzip_file

RELEASE = "step3_v2_corrections_20261210"
H12_WINDOWS = [
    ("2022", "2020-04-01", "2021-03-31"),
    ("2023", "2021-04-01", "2022-03-31"),
    ("2024", "2022-04-01", "2023-03-31"),
    ("2025", "2023-04-01", "2024-03-31"),
]
PILOT_STATES = ("Madhya Pradesh", "Odisha", "Rajasthan")
DEPTH_CODES = {"GGZ", "HGZ"}
ELEV_CODES = {"MS4", "MSL"}
SENTINELS = {-999.0, -999.999, 999.0, 999.999, -9999.0, 9999.0}
GWL_PARTITIONS = "data/processed/groundwater/reconciled_five_state_v1_20261209_v1/partitions"
RF_CHECKPOINT = "data/checkpoints/rainfall.sqlite"
RF_RAW = "data/raw/rainfall/collection"

# Season definitions kept side by side; neither is silently chosen (see handoff, seasonal-definition issue).
PRE_MAM, PRE_AMJ, POST_OND = (3, 4, 5), (4, 5, 6), (10, 11, 12)
BIT_PRE_MAM, BIT_POST_OND, BIT_PRE_AMJ = 1, 2, 4

EMPIRICAL = "SIGN_CONVENTION_EMPIRICAL"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def expected_h12_days(start_iso: str, end_iso: str) -> int:
    """Inclusive calendar day count (2023-04-01..2024-03-31 includes 2024-02-29 -> 366)."""
    return (date.fromisoformat(end_iso) - date.fromisoformat(start_iso)).days + 1


def h12_year(dt_str: str) -> str | None:
    d = dt_str[:10]
    for yr, s, e in H12_WINDOWS:
        if s <= d <= e:
            return yr
    return None


def season_bits(dt_str: str) -> int:
    try:
        m = int(dt_str[5:7])
    except ValueError:
        return 0
    bits = 0
    if m in PRE_MAM:
        bits |= BIT_PRE_MAM
    if m in PRE_AMJ:
        bits |= BIT_PRE_AMJ
    if m in POST_OND:
        bits |= BIT_POST_OND
    return bits


def pre_post_ok(mask: int, definition: str) -> bool:
    pre = BIT_PRE_MAM if definition == "MAM" else BIT_PRE_AMJ
    return bool(mask & pre) and bool(mask & BIT_POST_OND)


def coverage_threshold_days(expected_days: int, fraction: float) -> int:
    return math.ceil(round(fraction * expected_days, 9))


# ------------------------------------------------------------------ groundwater value rules
def validate_depth_value(val: float | None, datatype_code: str) -> tuple[str, float | None, str]:
    """Depth below ground (GGZ, HGZ). Returns (sign_status, depth_bgl_m or None, exclusion_reason)."""
    if val is None or not math.isfinite(val) or val in SENTINELS:
        return "SIGN_INVALID", None, "DEPTH_SENTINEL_OR_NONFINITE"
    if abs(val) > 500.0:
        return "SIGN_INVALID", None, "DEPTH_EXTREME_GT_500M"
    if val == 0.0:
        return "ZERO_DEPTH_REVIEW", None, "ZERO_DEPTH_REVIEW"
    if datatype_code == "GGZ":
        if val < 0.0:
            return EMPIRICAL, -val, ""
        return "SIGN_AMBIGUOUS", None, "GGZ_POSITIVE_ANOMALY"
    if datatype_code == "HGZ":
        if val > 0.0:
            return EMPIRICAL, val, ""
        return "SIGN_AMBIGUOUS", None, "HGZ_NEGATIVE_ANOMALY"
    return "SIGN_INVALID", None, "UNKNOWN_DEPTH_CODE"


def validate_elevation_value(val: float | None, datatype_code: str) -> tuple[str, float | None, str]:
    """Elevation above mean sea level (MS4, MSL), physical range [-10, 6000] m. Never uses the depth rule."""
    if val is None or not math.isfinite(val) or val in SENTINELS:
        return "SIGN_INVALID", None, "ELEVATION_SENTINEL_OR_NONFINITE"
    if val < -10.0:
        return "SIGN_AMBIGUOUS", None, "ELEVATION_NEGATIVE_REVIEW"
    if val > 6000.0:
        return "SIGN_INVALID", None, "ELEVATION_EXTREME_GT_6000M"
    return "NORMALIZATION_NOT_REQUIRED", val, ""


def run_gwl_qa(root: Path, out: Path) -> dict:
    pdir = root / GWL_PARTITIONS
    status_counts = Counter()           # (code, mode, status)
    reason_counts = Counter()           # (code, reason)
    family = Counter()                  # (state, agency, code, mode, sign) sign in neg/pos/zero/invalid
    elev_gt500 = Counter()              # (code, mode, new_status) for values > 500 m that v1 excluded
    stn = {}                            # (state, h12, mode, agency|station) -> [count, mask]  strict depth only
    total = 0
    for gz in sorted(pdir.rglob("*.csv.gz")):
        with gzip.open(gz, "rt", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            h = next(r)
            i = {k: h.index(k) for k in ("state", "agency", "station_code", "data_time", "data_value",
                                         "datatype_code", "acquisition_mode")}
            for row in r:
                total += 1
                st, ag, sc = row[i["state"]], row[i["agency"]], row[i["station_code"]]
                dt, dc, md = row[i["data_time"]], row[i["datatype_code"]], row[i["acquisition_mode"]]
                try:
                    val = float(row[i["data_value"]])
                except ValueError:
                    val = None
                if dc in DEPTH_CODES:
                    status, depth, why = validate_depth_value(val, dc)
                elif dc in ELEV_CODES:
                    status, depth, why = validate_elevation_value(val, dc)
                    if val is not None and math.isfinite(val) and abs(val) > 500.0:
                        elev_gt500[(dc, md, status)] += 1
                else:
                    status, depth, why = "SIGN_INVALID", None, "UNKNOWN_DATATYPE"
                status_counts[(dc, md, status)] += 1
                if why:
                    reason_counts[(dc, why)] += 1
                sign = ("invalid" if val is None or not math.isfinite(val) or val in SENTINELS
                        else "neg" if val < 0 else "pos" if val > 0 else "zero")
                family[(st, ag, dc, md, sign)] += 1
                if dc in DEPTH_CODES and status == EMPIRICAL:
                    hy = h12_year(dt)
                    if hy is not None:
                        k = (st, hy, md, f"{ag}|{sc}")
                        rec = stn.get(k)
                        if rec is None:
                            stn[k] = [1, season_bits(dt)]
                        else:
                            rec[0] += 1
                            rec[1] |= season_bits(dt)

    # family sign evidence
    fam_rows = []
    keys = sorted({k[:4] for k in family})
    for st, ag, dc, md in keys:
        c = {s: family[(st, ag, dc, md, s)] for s in ("neg", "pos", "zero", "invalid")}
        n = sum(c.values())
        expected = "neg" if dc == "GGZ" else "pos" if dc == "HGZ" else None
        share = (c[expected] / n) if expected and n else None
        verdict = ("ELEVATION_NO_SIGN_NORMALIZATION" if expected is None
                   else "CONSISTENT_EMPIRICAL" if share >= 0.99
                   else "MOSTLY_CONSISTENT_REVIEW" if share >= 0.90
                   else "INCONSISTENT_FAMILY_EXCLUDE_PENDING_REVIEW")
        fam_rows.append({"state": st, "agency": ag, "datatype_code": dc, "acquisition_mode": md, "rows": n,
                         "negative": c["neg"], "positive": c["pos"], "zero": c["zero"], "invalid": c["invalid"],
                         "expected_sign": expected or "", "expected_sign_share": f"{share:.5f}" if share is not None else "",
                         "family_verdict": verdict})
    _write_csv(out / "gwl_sign_family_evidence.csv", fam_rows)

    # H12 seasonal sensitivity (strict depth, both pre-monsoon definitions; manual 2-reading sensitivity separate)
    agg = Counter()
    for (st, hy, md, _q), (cnt, mask) in stn.items():
        agg[(st, hy, md, "any")] += 1
        if cnt >= 4:
            agg[(st, hy, md, "ge4")] += 1
            if pre_post_ok(mask, "MAM"):
                agg[(st, hy, md, "ge4_MAM")] += 1
            if pre_post_ok(mask, "AMJ"):
                agg[(st, hy, md, "ge4_AMJ")] += 1
        if md == "Manual" and cnt >= 2 and pre_post_ok(mask, "MAM"):
            agg[(st, hy, md, "ge2_MAM_experimental")] += 1
    h12_rows = [{"state": st, "target_year": hy, "acquisition_mode": md,
                 "stations_any": agg[(st, hy, md, "any")], "stations_ge4": agg[(st, hy, md, "ge4")],
                 "stations_ge4_pre_MAM_post_OND": agg[(st, hy, md, "ge4_MAM")],
                 "stations_ge4_pre_AMJ_post_OND": agg[(st, hy, md, "ge4_AMJ")],
                 "manual_ge2_pre_MAM_post_OND_EXPERIMENTAL": agg[(st, hy, md, "ge2_MAM_experimental")]
                 if md == "Manual" else ""}
                for st, hy, md in sorted({k[:3] for k in agg})]
    _write_csv(out / "gwl_h12_station_coverage_by_season_definition.csv", h12_rows)

    summary = {
        "schema": "aquaviz.step3.gwl_qa.v2", "release": RELEASE, "generated_utc": _now(),
        "source": GWL_PARTITIONS, "total_input_rows": total,
        "rajasthan_conflicts": "627 CONFLICT_FLAGGED rows are already outside the partitions "
                               "(quarantined_conflicts.csv.gz) and stay excluded",
        "status_by_code_mode": {"|".join(k): v for k, v in sorted(status_counts.items())},
        "exclusions_by_code_reason": {"|".join(k): v for k, v in sorted(reason_counts.items())},
        "elevation_values_gt_500m_under_v2": {"|".join(k): v for k, v in sorted(elev_gt500.items())},
        "sign_family_verdicts": dict(Counter(r["family_verdict"] for r in fam_rows)),
        "sign_policy": "GGZ<0 and HGZ>0 normalised to positive depth below ground (EMPIRICAL convention, "
                       "official field definition not yet found); opposite sign = SIGN_AMBIGUOUS, excluded from "
                       "the strict primary series; zero depth = review, excluded; no abs()",
    }
    (out / "gwl_qa_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


# ------------------------------------------------------------------ rainfall MPS
def mps_identity(state: str, rec: dict) -> tuple[str, str, str, str, str]:
    """Source-qualified identity of one MPS observation."""
    return (state, str(rec.get("agencyName") or ""), str(rec.get("dataAcquisitionMode") or ""),
            str(rec.get("stationCode") or ""), str(rec.get("dataTime") or ""))


def classify_groups(values_by_key: dict) -> dict:
    """Pure helper used by tests: key -> list of value texts -> UNIQUE / EXACT_DUPLICATE / CONFLICT."""
    out = {}
    for k, vals in values_by_key.items():
        out[k] = "UNIQUE" if len(vals) == 1 else "EXACT_DUPLICATE" if len(set(vals)) == 1 else "CONFLICT"
    return out


def _value_text(v) -> str:
    return "null" if v is None else json.dumps(v)


def run_mps(root: Path, out: Path, work: Path, export_dir: Path) -> dict:
    work.mkdir(parents=True, exist_ok=True)
    db_path = work / "mps_work.sqlite"
    if db_path.exists():
        db_path.unlink()                                    # disposable work file of this script only
    src = sqlite3.connect(f"file:{(root / RF_CHECKPOINT).as_posix()}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    db = sqlite3.connect(db_path)
    db.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-131072; "
                     "PRAGMA temp_store=FILE;")
    db.execute("CREATE TABLE obs(state TEXT, agency TEXT, mode TEXT, station TEXT, dtime TEXT, vtext TEXT, "
               "value REAL, unit TEXT, raw_file TEXT, page_row INTEGER, lat REAL, lon REAL)")
    raw_root = root / RF_RAW
    pages = src.execute(
        "SELECT u.state, p.raw_path FROM windows w JOIN units u ON u.unit_id=w.unit_id "
        "JOIN pages p ON p.window_id=w.window_id WHERE w.status='COMPLETE' AND u.state IN (?,?,?) "
        "ORDER BY u.state, p.raw_path", PILOT_STATES).fetchall()
    other_types = Counter()
    n_pages = 0
    for pg in pages:
        n_pages += 1
        body = gzip.decompress((raw_root / pg["raw_path"]).read_bytes())
        batch = []
        for idx, rec in enumerate(json.loads(body).get("data") or []):
            dtc = rec.get("datatypeCode")
            if dtc != "MPS":
                other_types[(pg["state"], dtc)] += 1
                continue
            st, ag, md, sc, dt = mps_identity(pg["state"], rec)
            v = rec.get("dataValue")
            batch.append((st, ag, md, sc, dt, _value_text(v), v if isinstance(v, (int, float)) else None,
                           rec.get("unit"), pg["raw_path"], idx, rec.get("latitude"), rec.get("longitude")))
        db.executemany("INSERT INTO obs VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", batch)
        if n_pages % 2000 == 0:
            db.commit()
    db.commit()
    src.close()
    db.execute("CREATE INDEX ix_q ON obs(state, agency, mode, station, dtime)")
    db.execute("CREATE TABLE grp AS SELECT state, agency, mode, station, dtime, COUNT(*) AS n, "
               "COUNT(DISTINCT vtext) AS nv, MIN(rowid) AS keep FROM obs "
               "GROUP BY state, agency, mode, station, dtime")
    db.commit()

    def q(sql, *a):
        return db.execute(sql, a).fetchall()

    per_state = {}
    for st in PILOT_STATES:
        raw = q("SELECT COUNT(*) FROM obs WHERE state=?", st)[0][0]
        uniq, extra_same, conf_groups, conf_rows = q(
            "SELECT SUM(nv=1), SUM(CASE WHEN nv=1 THEN n-1 ELSE 0 END), SUM(nv>1), SUM(CASE WHEN nv>1 THEN n END) "
            "FROM grp WHERE state=?", st)[0]
        units = dict(q("SELECT COALESCE(unit,'null'), COUNT(*) FROM obs WHERE state=? GROUP BY 1", st))
        modes = dict(q("SELECT mode, COUNT(*) FROM obs WHERE state=? GROUP BY 1", st))
        nulls = q("SELECT COUNT(*) FROM obs WHERE state=? AND vtext='null'", st)[0][0]
        per_state[st] = {"raw_mps_rows": raw, "accepted_identities": uniq or 0,
                         "exact_duplicate_rows_collapsed": extra_same or 0,
                         "conflict_groups_quarantined": conf_groups or 0, "conflict_rows_quarantined": conf_rows or 0,
                         "units": units, "acquisition_modes": modes, "null_values": nulls}

    # identity investigation: how many groups conflict under weaker keys (MP 2022 is the verifier's sample)
    ident = []
    for label, cols in (("station+date", "station, substr(dtime,1,10)"), ("station+dataTime", "station, dtime"),
                        ("state+agency+mode+station+dataTime", "agency, mode, station, dtime")):
        r = q(f"SELECT COUNT(*), SUM(n>1 AND nv=1), SUM(CASE WHEN nv=1 THEN n-1 ELSE 0 END), SUM(nv>1), "
              f"SUM(CASE WHEN nv>1 THEN n ELSE 0 END) FROM (SELECT COUNT(*) n, COUNT(DISTINCT vtext) nv FROM obs "
              f"WHERE state='Madhya Pradesh' AND dtime LIKE '2022-%' GROUP BY {cols})")[0]
        ident.append({"scope": "Madhya Pradesh 2022", "identity": label, "groups": r[0],
                      "exact_duplicate_groups": r[1] or 0, "exact_duplicate_extra_rows": r[2] or 0,
                      "conflict_groups": r[3] or 0, "conflict_rows": r[4] or 0})
    # sub-daily check: accepted Manual identities sharing a calendar date at one station
    subdaily = dict(q("SELECT state, SUM(c>1) FROM (SELECT state, COUNT(*) c FROM grp WHERE nv=1 AND mode='Manual' "
                      "GROUP BY state, agency, station, substr(dtime,1,10)) GROUP BY state"))
    times = q("SELECT substr(dtime,12), COUNT(*) FROM grp WHERE nv=1 AND mode='Manual' GROUP BY 1 "
              "ORDER BY 2 DESC LIMIT 8")
    _write_csv(out / "mps_identity_investigation.csv", ident)

    # quarantine: every row of every conflict group, with source location
    qpath = export_dir.parent / (export_dir.name + ".__building__")
    if qpath.exists():
        shutil.rmtree(qpath)
    qpath.mkdir(parents=True)
    qfile = qpath / "mps_conflict_quarantine.csv.gz.part"
    nq = 0
    with gzip.open(qfile, "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["state", "agency", "acquisition_mode", "station_code", "data_time", "data_value_raw", "unit",
                    "raw_file", "page_row", "group_size", "distinct_values"])
        for row in db.execute("SELECT o.state,o.agency,o.mode,o.station,o.dtime,o.vtext,o.unit,o.raw_file,o.page_row,"
                              "g.n,g.nv FROM grp g JOIN obs o ON o.state=g.state AND o.agency=g.agency AND "
                              "o.mode=g.mode AND o.station=g.station AND o.dtime=g.dtime WHERE g.nv>1 "
                              "ORDER BY 1,2,3,4,5"):
            w.writerow(row)
            nq += 1
    verify_gzip_file(qfile)
    os.replace(qfile, qpath / "mps_conflict_quarantine.csv.gz")

    # accepted rows: one per non-conflicting identity, duplicate provenance kept as a count + first source
    parts = _Partitions(qpath)
    written = Counter()
    for r in db.execute("SELECT o.state,o.agency,o.mode,o.station,o.dtime,o.vtext,o.unit,o.raw_file,o.page_row,"
                        "o.lat,o.lon,g.n FROM grp g JOIN obs o ON o.rowid=g.keep WHERE g.nv=1 "
                        "ORDER BY o.state, o.dtime, o.station"):
        st = r[0]
        line = {"state": st, "agency": r[1], "acquisition_mode": r[2], "station_code": r[3], "data_time": r[4],
                "datatype_code": "MPS", "data_value": json.loads(r[5]), "unit": r[6], "latitude": r[9],
                "longitude": r[10], "raw_file": r[7], "page_row": r[8], "identical_copies": r[11]}
        parts.write(st, r[4][:4] or "unknown", json.dumps(line, ensure_ascii=False) + "\n")
        written[st] += 1
    parts.close()
    man = parts.manifest()
    expected = sum(v["accepted_identities"] for v in per_state.values())
    if man["rows"] != expected:
        raise RuntimeError(f"MPS export incomplete: {man['rows']} written vs {expected}; not published ({qpath})")
    qsha = hashlib.sha256((qpath / "mps_conflict_quarantine.csv.gz").read_bytes()).hexdigest()

    # coverage sensitivity on Manual MPS, accepted non-null values, per station and H12 window
    win_days = {yr: expected_h12_days(s, e) for yr, s, e in H12_WINDOWS}
    sens = Counter()
    for yr, s, e in H12_WINDOWS:
        for st, n_days in db.execute(
                "SELECT o.state, COUNT(DISTINCT substr(o.dtime,1,10)) FROM grp g JOIN obs o ON o.rowid=g.keep "
                "WHERE g.nv=1 AND o.mode='Manual' AND o.vtext!='null' AND substr(o.dtime,1,10) BETWEEN ? AND ? "
                "GROUP BY o.state, o.agency, o.station", (s, e)):
            sens[(st, yr, "stations")] += 1
            for frac in (0.80, 0.90, 0.95):
                if n_days >= coverage_threshold_days(win_days[yr], frac):
                    sens[(st, yr, frac)] += 1
    sens_rows = [{"state": st, "target_year": yr, "window": f"{s}..{e}", "expected_days": win_days[yr],
                  "min_days_80": coverage_threshold_days(win_days[yr], .80),
                  "min_days_90": coverage_threshold_days(win_days[yr], .90),
                  "min_days_95": coverage_threshold_days(win_days[yr], .95),
                  "manual_mps_stations_with_any_day": sens[(st, yr, "stations")],
                  "stations_ge80": sens[(st, yr, .80)], "stations_ge90": sens[(st, yr, .90)],
                  "stations_ge95": sens[(st, yr, .95)]}
                 for st in PILOT_STATES for yr, s, e in H12_WINDOWS]
    _write_csv(out / "mps_h12_coverage_sensitivity_80_90_95.csv", sens_rows)

    manifest = {
        "schema": "aquaviz.step3.mps_rainfall_export.v2", "release": RELEASE, "generated_utc": _now(),
        "status": "BUILT_PENDING_INDEPENDENT_VERIFICATION", "scope_states": list(PILOT_STATES),
        "source_checkpoint": RF_CHECKPOINT, "source_opened_read_only": True,
        "identity": ["state", "agencyName", "dataAcquisitionMode", "stationCode", "dataTime"],
        "rules": {"exact_duplicates": "collapsed to the first stored row; identical_copies records the count",
                  "differing_values": "whole group quarantined with every value and raw_file/page_row; "
                                      "not averaged, not chosen",
                  "missing_days": "absent; never zero-filled", "zero": "dataValue 0.0 kept as an observed dry day",
                  "null_values": "kept as null in accepted rows; not counted as an observed day in coverage"},
        "pages_scanned": n_pages, "other_datatypes_not_exported": {f"{k[0]}|{k[1]}": v for k, v in
                                                                   sorted(other_types.items())},
        "per_state": per_state, "accepted_rows_written": dict(written), "partitions": man["files"],
        "rows_total": man["rows"],
        "quarantine_file": {"path": "mps_conflict_quarantine.csv.gz", "rows": nq, "sha256": qsha},
        "manual_station_dates_with_more_than_one_reading": subdaily,
        "manual_time_of_day_top": [list(t) for t in times],
        "h12_window_expected_days": win_days,
    }
    (qpath / "export_manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    if export_dir.exists():
        if any(export_dir.iterdir()):
            os.replace(export_dir, export_dir.with_name(export_dir.name + f".__previous_{_now()[:19].replace(':','')}__"))
        else:
            export_dir.rmdir()                          # empty placeholder from the earlier unfinished run
    os.replace(qpath, export_dir)
    (out / "mps_summary.json").write_text(json.dumps({k: v for k, v in manifest.items() if k != "partitions"},
                                                     indent=1), encoding="utf-8")
    db.close()
    db_path.unlink()
    return manifest


def _write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    os.replace(tmp, path)


def main(argv: list[str]) -> int:
    root = Path(".").resolve()
    out = root / "data/audit" / RELEASE
    out.mkdir(parents=True, exist_ok=True)
    what = argv[0] if argv else "all"
    if what in ("gwl", "all"):
        s = run_gwl_qa(root, out)
        print(json.dumps({k: s[k] for k in ("total_input_rows", "exclusions_by_code_reason",
                                            "elevation_values_gt_500m_under_v2", "sign_family_verdicts")}, indent=1))
    if what in ("mps", "all"):
        m = run_mps(root, out, root / "data/interim" / RELEASE, root / "data/processed/rainfall/step3_mps_v2_20261210")
        print(json.dumps({"per_state": m["per_state"], "rows_total": m["rows_total"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
