"""Memory-bounded, sharded, versioned five-state groundwater export.

Streams VERIFIED_COMPLETE windows from MAIN (groundwater.sqlite), R01, and R02
strictly read-only, shards by (state, hash(stationCode) % N_SHARDS) on disk to keep
RAM bounded (< 200 MiB), deduplicates at the observation level, quarantines conflicts
and ambiguous records, and writes gzipped CSV partitions + lineage manifest.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

FIVE_STATES = ("Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu", "Kerala")
N_SHARDS = 16
SCHEMA_VERSION = "aquaviz.m3.reconciled_five_state_export.v1"

EXPORT_COLUMNS = [
    "state",
    "district_source",
    "district_canonical",
    "agency",
    "station_code",
    "station_name",
    "latitude",
    "longitude",
    "data_time",
    "data_value",
    "unit",
    "datatype_code",
    "description",
    "acquisition_mode",
    "source_dataset",
    "source_checkpoint",
    "source_window_id",
    "verification_status",
    "reconciliation_status",
    "quality_flags",
]


def _ro(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", str(text)).strip("_").lower() or "unknown"


def normalize_district(name: str) -> str:
    return " ".join(str(name or "").split()).casefold()


def _values_agree(v1: str, v2: str) -> bool:
    if v1 == v2:
        return True
    try:
        return abs(float(v1) - float(v2)) < 1e-9
    except (TypeError, ValueError):
        return False


def _shard_id(station_code: str) -> int:
    if not station_code:
        return 0
    return int(hashlib.md5(station_code.encode("utf-8")).hexdigest()[:8], 16) % N_SHARDS


def export_reconciled_five_state(
    root: Path,
    out_dir: Path | None = None,
    *,
    run_tag: str | None = None,
) -> dict:
    """Execute bounded-memory sharded export for the five target states."""
    tag = run_tag or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target_dir = out_dir or (root / "data/processed/groundwater" / f"reconciled_five_state_v1_{tag}")
    if target_dir.exists() and any(target_dir.iterdir()):
        raise FileExistsError(f"refusing to overwrite existing export directory: {target_dir}")
    target_dir.mkdir(parents=True, exist_ok=True)
    part_dir = target_dir / "partitions"
    part_dir.mkdir(parents=True, exist_ok=True)

    sources = [
        ("MAIN", root / "data/checkpoints/groundwater.sqlite", root / "data/raw/groundwater/collection"),
        ("R01", root / "data/checkpoints/groundwater_revisit_R01.sqlite", root / "data/raw/groundwater/revisit/R01"),
        ("R02", root / "data/checkpoints/groundwater_revisit_R02.sqlite", root / "data/raw/groundwater/revisit/R02"),
    ]
    hashes_before = {name: _sha256_file(cp) for name, cp, _raw in sources if cp.exists()}

    ph5 = ",".join("?" * len(FIVE_STATES))
    input_counts: Counter = Counter()
    window_counts: Counter = Counter()
    unresolved_preserved: dict[str, dict] = {}

    tmp_root = Path(tempfile.mkdtemp(prefix="aquaviz_gw_export_"))
    try:
        # Phase 1: stream all VERIFIED_COMPLETE pages into per-(state, shard) gzipped JSONL files
        shard_fhs: dict[tuple[str, int], gzip.GzipFile] = {}
        try:
            for st in FIVE_STATES:
                for s in range(N_SHARDS):
                    sp = tmp_root / f"{_slug(st)}_s{s:02d}.jsonl.gz"
                    shard_fhs[(st, s)] = gzip.open(sp, "wt", encoding="utf-8", compresslevel=1)

            for src_name, cp_path, raw_dir in sources:
                if not cp_path.exists():
                    continue
                con = _ro(cp_path)
                try:
                    if src_name == "MAIN":
                        for r in con.execute(
                            f"SELECT state_name, status, COUNT(*) FROM windows "
                            f"WHERE status IN ('REVIEW_REQUIRED','FAILED','PARTIAL','IN_PROGRESS') "
                            f"AND state_name IN ({ph5}) GROUP BY state_name, status",
                            FIVE_STATES,
                        ):
                            unresolved_preserved.setdefault(r["state_name"], {})[r["status"]] = r[2]

                    wins = con.execute(
                        f"SELECT window_id, state_name, district_name, agency_name, dataset_code, start_date, end_exclusive "
                        f"FROM windows WHERE status='VERIFIED_COMPLETE' AND state_name IN ({ph5}) "
                        f"ORDER BY state_name, window_id",
                        FIVE_STATES,
                    ).fetchall()
                    window_counts[src_name] = len(wins)

                    for w in wins:
                        st = w["state_name"]
                        wid = w["window_id"]
                        for pg in con.execute("SELECT body_rel FROM pages WHERE window_id=? ORDER BY page", (wid,)):
                            bp = raw_dir / pg["body_rel"]
                            if not bp.exists():
                                continue
                            data = json.loads(bp.read_text(encoding="utf-8")).get("data") or []
                            for row in data:
                                if not isinstance(row, dict):
                                    continue
                                input_counts[src_name] += 1
                                scode = str(row.get("stationCode") or "").strip()
                                sid = _shard_id(scode)
                                rec = {
                                    "src": src_name,
                                    "wid": wid,
                                    "ds": w["dataset_code"],
                                    "st": st,
                                    "dist": str(row.get("district") or w["district_name"] or "").strip(),
                                    "ag": str(row.get("agencyName") or w["agency_name"] or "").strip(),
                                    "sc": scode,
                                    "sn": str(row.get("stationName") or "").strip(),
                                    "lat": "" if row.get("latitude") is None else str(row.get("latitude")),
                                    "lon": "" if row.get("longitude") is None else str(row.get("longitude")),
                                    "dt": str(row.get("dataTime") or "").strip(),
                                    "dv": "" if row.get("dataValue") is None else str(row.get("dataValue")),
                                    "unit": str(row.get("unit") or "").strip(),
                                    "dtc": str(row.get("datatypeCode") or "").strip(),
                                    "desc": str(row.get("description") or "").strip(),
                                    "mode": str(row.get("dataAcquisitionMode") or "").strip(),
                                }
                                shard_fhs[(st, sid)].write(json.dumps(rec, ensure_ascii=False) + "\n")
                finally:
                    con.close()
        finally:
            for fh in shard_fhs.values():
                fh.close()

        # Phase 2: deduplicate each (state, shard) in bounded memory and write year-partitioned CSV.GZ
        main_internal_dups = 0
        cross_cp_dups = 0
        revisit_internal_dups = 0
        conflicts_count = 0
        ambiguous_count = 0
        accepted_total = 0
        state_stats: dict[str, dict] = {}
        output_files: list[dict] = []

        conflict_path = target_dir / "quarantined_conflicts.csv.gz"
        ambig_path = target_dir / "quarantined_ambiguous.csv.gz"
        conflict_cols = EXPORT_COLUMNS + ["conflicting_with_source", "conflicting_with_window", "conflicting_value"]

        with gzip.open(conflict_path, "wt", encoding="utf-8", newline="") as cf, \
             gzip.open(ambig_path, "wt", encoding="utf-8", newline="") as af:
            cw = csv.DictWriter(cf, fieldnames=conflict_cols)
            cw.writeheader()
            aw = csv.DictWriter(af, fieldnames=EXPORT_COLUMNS)
            aw.writeheader()

            for st in FIVE_STATES:
                st_accepted = 0
                st_main_dups = 0
                st_cross_dups = 0
                st_conflicts = 0
                st_ambig = 0
                st_stations: set[str] = set()
                st_districts: set[str] = set()
                st_units: Counter = Counter()
                st_min_dt: str | None = None
                st_max_dt: str | None = None

                year_writers: dict[str, tuple[Path, gzip.GzipFile, csv.DictWriter, list[int]]] = {}
                try:
                    for s in range(N_SHARDS):
                        sp = tmp_root / f"{_slug(st)}_s{s:02d}.jsonl.gz"
                        seen: dict[tuple, dict] = {}
                        with gzip.open(sp, "rt", encoding="utf-8") as sf:
                            for line in sf:
                                r = json.loads(line)
                                if not r["sc"] or not r["dt"]:
                                    ambiguous_count += 1
                                    st_ambig += 1
                                    aw.writerow(_to_export_row(r, "QUARANTINED_AMBIGUOUS", "MISSING_STATION_OR_TIME"))
                                    continue

                                obs_key = (r["st"], r["ag"], r["sc"], r["dt"], r["dtc"], r["mode"], r["unit"])
                                prev = seen.get(obs_key)
                                if prev is None:
                                    r["_flags"] = []
                                    r["_dup_sources"] = []
                                    seen[obs_key] = r
                                elif _values_agree(prev["dv"], r["dv"]):
                                    if prev["src"] == "MAIN" and r["src"] == "MAIN":
                                        main_internal_dups += 1
                                        st_main_dups += 1
                                    elif "MAIN" in (prev["src"], r["src"]):
                                        cross_cp_dups += 1
                                        st_cross_dups += 1
                                    else:
                                        revisit_internal_dups += 1
                                    prev["_dup_sources"].append(f"{r['src']}:{r['wid']}")
                                else:
                                    conflicts_count += 1
                                    st_conflicts += 1
                                    if "CONFLICT_FLAGGED" not in prev["_flags"]:
                                        prev["_flags"].append("CONFLICT_FLAGGED")
                                    crow = _to_export_row(r, "QUARANTINED_CONFLICT", "VALUE_DISAGREEMENT")
                                    crow["conflicting_with_source"] = prev["src"]
                                    crow["conflicting_with_window"] = prev["wid"]
                                    crow["conflicting_value"] = prev["dv"]
                                    cw.writerow(crow)

                        # Flush deduplicated shard rows to year partitions
                        for r in seen.values():
                            yr = r["dt"][:4] if len(r["dt"]) >= 4 and r["dt"][:4].isdigit() else "unknown"
                            if yr not in year_writers:
                                yp = part_dir / _slug(st) / f"{_slug(st)}_{yr}.csv.gz"
                                yp.parent.mkdir(parents=True, exist_ok=True)
                                yfh = gzip.open(yp, "wt", encoding="utf-8", newline="")
                                yw = csv.DictWriter(yfh, fieldnames=EXPORT_COLUMNS)
                                yw.writeheader()
                                year_writers[yr] = (yp, yfh, yw, [0])
                            yp, yfh, yw, cnt_box = year_writers[yr]
                            rec_status = "MAIN_VERIFIED" if r["src"] == "MAIN" else f"RECONCILED_FROM_{r['src']}"
                            if r["_dup_sources"]:
                                rec_status += "_WITH_DUP_EVIDENCE"
                            yw.writerow(_to_export_row(r, rec_status, ";".join(r["_flags"])))
                            cnt_box[0] += 1
                            st_accepted += 1
                            accepted_total += 1
                            st_stations.add(r["sc"])
                            if r["dist"]:
                                st_districts.add(normalize_district(r["dist"]))
                            st_units[r["unit"] or "MISSING"] += 1
                            if st_min_dt is None or r["dt"] < st_min_dt:
                                st_min_dt = r["dt"]
                            if st_max_dt is None or r["dt"] > st_max_dt:
                                st_max_dt = r["dt"]
                        seen.clear()
                finally:
                    for yp, yfh, _yw, cnt_box in sorted(year_writers.values()):
                        yfh.close()
                        output_files.append({
                            "path": yp.relative_to(root).as_posix(),
                            "rows": cnt_box[0],
                            "size_bytes": yp.stat().st_size,
                            "sha256": _sha256_file(yp),
                        })

                state_stats[st] = {
                    "accepted_observations": st_accepted,
                    "main_internal_duplicates": st_main_dups,
                    "cross_checkpoint_duplicates": st_cross_dups,
                    "conflicting_observations": st_conflicts,
                    "ambiguous_observations": st_ambig,
                    "unique_stations": len(st_stations),
                    "unique_canonical_districts": len(st_districts),
                    "units": dict(st_units),
                    "earliest_timestamp": st_min_dt,
                    "latest_timestamp": st_max_dt,
                }
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)

    hashes_after = {name: _sha256_file(cp) for name, cp, _raw in sources if cp.exists()}
    checkpoints_unmodified = (hashes_before == hashes_after)

    manifest = {
        "schema": SCHEMA_VERSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "export_dir": target_dir.relative_to(root).as_posix(),
        "scope_states": list(FIVE_STATES),
        "excluded_states": ["Gujarat", "all other non-five-state jurisdictions"],
        "source_checkpoints": {
            name: {"path": cp.relative_to(root).as_posix(), "sha256_before": hashes_before.get(name),
                   "sha256_after": hashes_after.get(name), "verified_complete_windows": window_counts[name]}
            for name, cp, _raw in sources if cp.exists()
        },
        "checkpoints_unmodified": checkpoints_unmodified,
        "totals": {
            "main_input_readings": input_counts["MAIN"],
            "r01_input_readings": input_counts["R01"],
            "r02_input_readings": input_counts["R02"],
            "total_input_readings": sum(input_counts.values()),
            "main_internal_duplicates": main_internal_dups,
            "cross_checkpoint_duplicates": cross_cp_dups,
            "revisit_internal_duplicates": revisit_internal_dups,
            "conflicting_observations": conflicts_count,
            "ambiguous_observations": ambiguous_count,
            "final_accepted_observations": accepted_total,
            "accounting_check_passed": (
                sum(input_counts.values())
                == accepted_total + main_internal_dups + cross_cp_dups + revisit_internal_dups
                + conflicts_count + ambiguous_count
            ),
        },
        "states": state_stats,
        "unresolved_preserved": unresolved_preserved,
        "quarantine_files": {
            "conflicts": {"path": conflict_path.relative_to(root).as_posix(), "rows": conflicts_count,
                          "size_bytes": conflict_path.stat().st_size, "sha256": _sha256_file(conflict_path)},
            "ambiguous": {"path": ambig_path.relative_to(root).as_posix(), "rows": ambiguous_count,
                          "size_bytes": ambig_path.stat().st_size, "sha256": _sha256_file(ambig_path)},
        },
        "partition_files": output_files,
        "total_output_bytes": sum(f["size_bytes"] for f in output_files) + conflict_path.stat().st_size + ambig_path.stat().st_size,
    }
    manifest_path = target_dir / "export_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def _to_export_row(r: dict, reconciliation_status: str, quality_flags: str) -> dict:
    return {
        "state": r["st"],
        "district_source": r["dist"],
        "district_canonical": normalize_district(r["dist"]),
        "agency": r["ag"],
        "station_code": r["sc"],
        "station_name": r["sn"],
        "latitude": r["lat"],
        "longitude": r["lon"],
        "data_time": r["dt"],
        "data_value": r["dv"],
        "unit": r["unit"],
        "datatype_code": r["dtc"],
        "description": r["desc"],
        "acquisition_mode": r["mode"],
        "source_dataset": r["ds"],
        "source_checkpoint": r["src"],
        "source_window_id": r["wid"],
        "verification_status": "VERIFIED_COMPLETE",
        "reconciliation_status": reconciliation_status,
        "quality_flags": quality_flags,
    }
