"""Input data contracts, schema-version checks and source-readiness gates (all read-only).

Contracts (from the collectors' own export code, not redesigned here):
- Groundwater (level1_groundwater/collect_nationwide.py export_partitions): CSV partitions
  ``partitions/state=<State_slug>/year=<YYYY>/observations.csv``; columns = request_state/district/agency + the
  observations.COLUMNS schema (parser gw-parser-2). Values verbatim as text (value_text) plus value_numeric;
  unit as received ('m'); data_time_original naive, tagged IST_ASSUMED; qc_flags describe, never remove; exact
  duplicate records dropped by the exporter within a partition; manual / telemetric in acquisition_mode.
- Rainfall (level2_rainfall/src/rainfall_coverage.py): gzip JSON Lines
  ``partitions/state=<S>/year=<Y>/rainfall_<S>_<Y>.jsonl.gz``; each line = request provenance + the verbatim
  source row under ``record`` (stationCode, latitude, longitude, datatypeCode, description, dataValue,
  dataTime, unit, dataAcquisitionMode, ...).
- ET (level3_evapotranspiration/src/et_coverage.py): gzip JSON Lines ``et_<S>_<Y>.jsonl.gz``; provenance +
  ``record`` {stateName, stateCode, districtName, date, dataValue}; district resolution; no unit served.

Readiness of a source: partitions exist, no build-in-progress folder, no live writer (lock-file PID alive or a
progress file saying RUNNING with a live PID), schema matches, every file stable. The collectors' checkpoints
are never opened.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from pathlib import Path

from .io_utils import iter_csv_rows, iter_jsonl_gz, partition_files, sha256_file

SOURCES = ("groundwater", "rainfall", "evapotranspiration")
PATTERN = {"groundwater": "observations.csv", "rainfall": "rainfall_*.jsonl.gz", "evapotranspiration": "et_*.jsonl.gz"}


def pid_alive(pid) -> bool:
    """Query only (OpenProcess + GetExitCodeProcess on Windows; /proc on POSIX). Never signals a process."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if sys.platform == "win32":
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259             # STILL_ACTIVE
    return Path(f"/proc/{pid}").exists()


def _read_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def writer_activity(root: Path, scfg: dict) -> list[str]:
    """Reasons to believe a collector may still write this source (empty list = none found)."""
    out = []
    for rel in scfg.get("building_dir_markers", []):
        if (root / rel).exists():
            out.append(f"export in progress: {rel} exists")
    for rel in scfg.get("lock_files", []):
        p = root / rel
        if p.exists():
            j = _read_json(p)
            pid = (j or {}).get("pid") if isinstance(j, dict) else None
            if pid is None:
                try:
                    pid = int(p.read_text(encoding="utf-8").split()[0])
                except (OSError, ValueError, IndexError):
                    pid = None
            if pid_alive(pid):
                out.append(f"writer lock {rel} held by live PID {pid}")
    for rel in scfg.get("progress_files", []):
        j = _read_json(root / rel)
        if not isinstance(j, dict):
            continue
        state = j.get("runner_state") or j.get("process_status")
        pid = j.get("runner_pid")
        if str(state).upper() in ("RUNNING", "STARTING", "ACTIVE") and pid_alive(pid):
            out.append(f"progress file {rel}: {state} with live PID {pid}")
    return out


def schema_check(source: str, path: Path, cfg: dict, sample: int = 50) -> list[str]:
    """Problems found in the first rows of one partition (empty list = schema as expected)."""
    sch = cfg["input_schemas"]
    probs = []
    try:
        if source == "groundwater":
            with path.open(encoding="utf-8", newline="") as fh:
                header = fh.readline().strip().split(",")
            if header != sch["groundwater_csv_columns"]:
                missing = [c for c in sch["groundwater_csv_columns"] if c not in header]
                extra = [c for c in header if c not in sch["groundwater_csv_columns"]]
                probs.append(f"column set changed (missing {missing}, extra {extra})")
            for i, r in enumerate(iter_csv_rows(path)):
                if i >= sample:
                    break
                if r.get("parser_version") not in sch["groundwater_parser_versions"]:
                    probs.append(f"parser_version {r.get('parser_version')!r} not in {sch['groundwater_parser_versions']}")
                    break
        else:
            keys = sch["rainfall_line_keys" if source == "rainfall" else "et_line_keys"]
            req = sch["rainfall_record_required" if source == "rainfall" else "et_record_required"]
            for i, line in enumerate(iter_jsonl_gz(path)):
                if i >= sample:
                    break
                if [k for k in keys if k not in line]:
                    probs.append(f"line keys missing: {[k for k in keys if k not in line]}")
                    break
                if [k for k in req if k not in (line.get("record") or {})]:
                    probs.append(f"record fields missing: {[k for k in req if k not in line['record']]}")
                    break
    except (OSError, ValueError, EOFError) as e:
        probs.append(f"unreadable: {e}")
    return probs


def source_status(root: Path, cfg: dict, source: str, partitions_dir: Path | None = None,
                  check_schema: bool = True, stable_seconds: int = 120) -> dict:
    scfg = cfg["paths"][source]
    pdir = partitions_dir or (root / scfg["partitions_dir"])
    files = partition_files(pdir, PATTERN[source])
    st = {"source": source, "partitions_dir": str(pdir), "partition_files": len(files),
          "states": sorted({s for s, _, _ in files}), "years": sorted({y for _, y, _ in files}),
          "writer_activity": writer_activity(root, scfg) if partitions_dir is None else [],
          "schema_problems": {}, "unstable_files": []}
    now = time.time()
    for s, y, p in files:
        if check_schema:
            pr = schema_check(source, p, cfg)
            if pr:
                st["schema_problems"][f"{s}/{y}"] = pr
        if now - p.stat().st_mtime < stable_seconds:
            st["unstable_files"].append(str(p))
    blockers = []
    if not files:
        blockers.append(f"no finalized {source} partitions at {pdir}")
    blockers += st["writer_activity"]
    if st["schema_problems"]:
        blockers.append(f"schema problems in {len(st['schema_problems'])} partition(s)")
    if st["unstable_files"]:
        blockers.append(f"{len(st['unstable_files'])} partition file(s) modified in the last {stable_seconds}s")
    st["blockers"] = blockers
    st["ready"] = not blockers
    return st


def verify_snapshot(snapshot_dir: Path) -> tuple[bool, list[str]]:
    """A documented read-only snapshot: SNAPSHOT_MANIFEST.json {files: {relpath: sha256}} must match exactly."""
    man = _read_json(snapshot_dir / "SNAPSHOT_MANIFEST.json")
    if not isinstance(man, dict) or "files" not in man:
        return False, ["SNAPSHOT_MANIFEST.json missing or invalid"]
    probs = []
    listed = set(man["files"])
    present = {p.relative_to(snapshot_dir).as_posix() for p in snapshot_dir.rglob("*") if p.is_file()
               and p.name != "SNAPSHOT_MANIFEST.json"}
    for rel in sorted(listed - present):
        probs.append(f"missing {rel}")
    for rel in sorted(present - listed):
        probs.append(f"not in manifest {rel}")
    for rel in sorted(listed & present):
        if sha256_file(snapshot_dir / rel) != man["files"][rel]:
            probs.append(f"hash mismatch {rel}")
    return not probs, probs


def input_manifest(root: Path, cfg: dict, sources: dict[str, Path], hash_files: bool = True) -> dict:
    """Every input file with size, mtime and (optionally) sha256, for reproducibility."""
    out = {"sources": {}, "references": {}}
    for src, pdir in sources.items():
        files = []
        for s, y, p in partition_files(pdir, PATTERN[src]):
            files.append({"state": s, "year": y, "path": os.path.relpath(p, root), "bytes": p.stat().st_size,
                          "sha256": sha256_file(p) if hash_files else None})
        out["sources"][src] = files
    for key in ("labels_corrected", "label_review_results", "mapping_readiness", "mapping_confidence",
                "historical_geometry_review", "unit_references", "unit_series_links", "india_wris_crosswalk",
                "lgd_districts", "block_polygons", "block_polygons_repaired", "district_polygons", "state_polygons"):
        p = root / cfg["paths"][key]
        out["references"][key] = {"path": cfg["paths"][key], "exists": p.is_file(),
                                  "sha256": sha256_file(p) if (hash_files and p.is_file()) else None}
    return out
