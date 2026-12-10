"""Progress, status, the partitioned rainfall dataset and coverage reports (all derived from the checkpoint).

Counting rules (never mixed up):
- *requests*: HTTP attempts in the ledger (each retry counts);
- *downloaded observations*: rows on every saved data page, including pages of windows later split;
- *saved observations*: rows on the pages of COMPLETE windows: the rows exported to the dataset.

Export streams one archived page at a time into gzip JSON Lines partitions
``partitions/state=<State>/year=<YYYY>/rainfall_<State>_<YYYY>.jsonl.gz``. Each line holds the request
provenance plus the source row **verbatim** under ``record`` (values, nulls, units and dataTime strings are
not converted). The partitions are rebuilt into a temporary folder and swapped in only when complete.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
import re
import shutil
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import rainfall_checkpoint as ck
from . import rainfall_contract as rc

YEAR_RE = re.compile(r"^(\d{4})-(\d{2})")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    _write_atomic(path, buf.getvalue())


def _units(cp: ck.Checkpoint) -> list:
    return cp.conn.execute("SELECT * FROM units ORDER BY state, district_name, agency_name").fetchall()


def snapshot(cp: ck.Checkpoint, queue, max_attempts: int) -> dict:
    """Actual counters from the checkpoint (no network)."""
    states = list(queue.states)
    tasks = {r["task_id"]: r for r in cp.conn.execute("SELECT * FROM discovery")}
    dists = cp.conn.execute("SELECT * FROM districts").fetchall()
    units = _units(cp)
    unit_by_alias: dict[tuple[str, str], list[str]] = defaultdict(list)
    for u in units:
        for did in json.loads(u["alias_ids"]):
            unit_by_alias[(u["state"], did)].append(u["unit_id"])
    wstat = defaultdict(Counter)                      # unit -> status counts
    wfail_open = Counter()
    for r in cp.conn.execute("SELECT unit_id, status, attempts FROM windows"):
        wstat[r["unit_id"]][r["status"]] += 1
        if r["status"] == ck.FAILED and r["attempts"] < max_attempts:
            wfail_open[r["unit_id"]] += 1
    saved_by_unit = Counter()
    for r in cp.conn.execute("SELECT w.unit_id, SUM(p.records) FROM pages p JOIN windows w ON w.window_id=p.window_id "
                             "WHERE w.status='COMPLETE' GROUP BY w.unit_id"):
        saved_by_unit[r[0]] = r[1] or 0
    code = cp.get_meta("dataset_code")
    by_state = {}
    for s in states:
        sd = [d for d in dists if d["state"] == s]
        processed = with_agency = 0
        for d in sd:
            t = tasks.get(f"agencies:{code}:{d['district_id']}")
            if t is None or t["status"] not in (ck.T_DONE, ck.T_EMPTY):
                continue
            uids = unit_by_alias.get((s, d["district_id"]), [])
            with_agency += bool(uids)
            open_w = sum(wstat[u][ck.PENDING] + wstat[u][ck.PARTIAL] + wfail_open[u] for u in uids)
            processed += open_w == 0
        su = [u for u in units if u["state"] == s]
        c = Counter()
        for u in su:
            c.update(wstat[u["unit_id"]])
        by_state[s] = {
            "districts_available": len(sd), "districts_with_rainfall_agency": with_agency,
            "districts_processed": processed, "request_units": len(su),
            "windows": dict(c), "observations_saved": sum(saved_by_unit[u["unit_id"]] for u in su),
            "unresolved_windows": c[ck.REVIEW_REQUIRED] + c[ck.FAILED],
        }
    counts = cp.window_counts()
    return {
        "dataset_code": code,
        "source_districts": len(dists),
        "districts_processed": sum(v["districts_processed"] for v in by_state.values()),
        "request_units": len(units),
        "windows_by_status": counts,
        "completed_windows": counts[ck.COMPLETE],
        "pending_windows": counts[ck.PENDING] + counts[ck.PARTIAL],
        "confirmed_empty_windows": counts[ck.CONFIRMED_EMPTY],
        "failed_windows": counts[ck.FAILED],
        "review_required_windows": counts[ck.REVIEW_REQUIRED],
        "split_windows": counts[ck.SPLIT],
        "observations_downloaded": cp.scalar("SELECT SUM(records) FROM pages"),
        "observations_saved": cp.scalar("SELECT SUM(p.records) FROM pages p JOIN windows w ON w.window_id=p.window_id "
                                        "WHERE w.status='COMPLETE'"),
        "api_requests_transmitted": cp.scalar("SELECT COUNT(*) FROM requests"),
        "last_successful_request_utc": cp.conn.execute(
            "SELECT MAX(requested_utc) FROM requests WHERE outcome IN ('OK','EMPTY')").fetchone()[0],
        "discovery_tasks": dict(Counter(t["status"] for t in tasks.values())),
        "states_not_in_source": json.loads(cp.get_meta("states_not_in_source") or "[]"),
        "by_state": by_state,
    }


def write_progress(path: Path, cp: ck.Checkpoint, queue, max_attempts: int, *, process_status: str,
                   current: dict | None, run_id: int | None, requests_this_run: int | None) -> dict:
    doc = {
        "title": "AQUAVIZ - LEVEL 2 RAINFALL COLLECTION: " + ", ".join(queue.states),
        "updated_utc": _now(), "process_status": process_status, "runner_pid": os.getpid(), "run_id": run_id,
        "period": {"start": queue.start.isoformat(), "end": queue.end.isoformat(), "end_setting": queue.end_setting},
        "current": {"state": None, "district": None, "agency": None, "date": None, **(current or {})},
        "requests_this_run": requests_this_run,
        **snapshot(cp, queue, max_attempts),
    }
    _write_atomic(path, json.dumps(doc, indent=1, ensure_ascii=False))
    return doc


def format_status(doc: dict) -> str:
    lines = [doc.get("title", "rainfall"), f"updated {doc.get('updated_utc')}  status {doc.get('process_status')}  "
             f"datasetcode {doc.get('dataset_code')}  period {doc['period']['start']}..{doc['period']['end']}"]
    cur = doc.get("current") or {}
    lines.append(f"current: {cur.get('state')} / {cur.get('district')} / {cur.get('agency')} / {cur.get('date')}")
    lines.append(f"districts {doc['districts_processed']}/{doc['source_districts']} processed; units "
                 f"{doc['request_units']}; windows {doc['windows_by_status']}")
    lines.append(f"observations downloaded {doc['observations_downloaded']:,}  saved {doc['observations_saved']:,}  "
                 f"requests {doc['api_requests_transmitted']:,}  last success {doc['last_successful_request_utc']}")
    lines.append(f"{'state':<16}{'districts':>10}{'w/agency':>10}{'processed':>10}{'units':>7}{'saved obs':>13}"
                 f"{'unresolved':>11}")
    for s, v in doc["by_state"].items():
        lines.append(f"{s:<16}{v['districts_available']:>10}{v['districts_with_rainfall_agency']:>10}"
                     f"{v['districts_processed']:>10}{v['request_units']:>7}{v['observations_saved']:>13,}"
                     f"{v['unresolved_windows']:>11}")
    if doc.get("states_not_in_source"):
        lines.append(f"states not in the rainfall state list: {doc['states_not_in_source']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------- export
def verify_gzip_file(path: Path) -> bool:
    """Stream-decompress a .gz file to EOF to prove its gzip trailer is intact."""
    with gzip.open(path, "rb") as f:
        while f.read(65536):
            pass
    return True


class _Partitions:
    def __init__(self, root: Path) -> None:
        self.root, self.open, self.state = root, {}, None
        self.paths: dict[tuple[str, str], tuple[Path, Path]] = {}
        self.files = Counter()
        self.finished: list[Path] = []

    def write(self, state: str, year: str, line: str) -> None:
        if state != self.state:
            self.close()
            self.state = state
        key = (state, year)
        fh = self.open.get(key)
        if fh is None:
            s = re.sub(r"[^A-Za-z0-9]+", "_", state).strip("_")
            final_p = self.root / f"state={s}" / f"year={year}" / f"rainfall_{s}_{year}.jsonl.gz"
            part_p = final_p.with_name(final_p.name + ".part")
            final_p.parent.mkdir(parents=True, exist_ok=True)
            fh = self.open[key] = gzip.open(part_p, "wt", encoding="utf-8", compresslevel=6)
            self.paths[key] = (part_p, final_p)
        fh.write(line)
        self.files[key] += 1

    def close(self) -> None:
        for key, fh in list(self.open.items()):
            fh.flush()
            fh.close()
            part_p, final_p = self.paths[key]
            verify_gzip_file(part_p)
            os.replace(part_p, final_p)
            self.finished.append(final_p)
        self.open = {}
        self.paths = {}

    def manifest(self) -> dict:
        """Per-file rows, bytes, SHA-256 and a fresh gzip-to-EOF check of every finished partition."""
        files = []
        for (state, year), rows in sorted(self.files.items()):
            s = re.sub(r"[^A-Za-z0-9]+", "_", state).strip("_")
            fp = self.root / f"state={s}" / f"year={year}" / f"rainfall_{s}_{year}.jsonl.gz"
            h = hashlib.sha256()
            with fp.open("rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            files.append({"path": fp.relative_to(self.root).as_posix(), "state": state, "year": year,
                          "rows": rows, "bytes": fp.stat().st_size, "sha256": h.hexdigest(),
                          "gzip_verified": verify_gzip_file(fp)})
        return {"files": files, "rows": sum(f["rows"] for f in files)}


def export(cp: ck.Checkpoint, cfg, queue, max_attempts: int) -> dict:
    """Rebuild partitions, coverage CSVs and the summary from the checkpoint and the raw archive (offline)."""
    raw_root, part_dir, cov_dir = cfg.path("raw_dir"), cfg.path("partitions_dir"), cfg.path("coverage_dir")
    code = cp.get_meta("dataset_code")
    building = part_dir.with_name(part_dir.name + ".__building__")
    if building.exists():
        shutil.rmtree(building)
    parts = _Partitions(building)
    unit_stats = defaultdict(lambda: {"obs": 0, "stations": set(), "first": None, "last": None,
                                      "outside_window": 0, "datatypes": Counter()})
    monthly = Counter()
    products = Counter()
    state_stations = defaultdict(set)
    order = {s: i for i, s in enumerate(queue.states)}
    rows = cp.conn.execute(
        "SELECT w.*, u.state, u.statecode, u.district_id, u.district_name, u.agency_id, u.agency_name, u.alias_ids "
        "FROM windows w JOIN units u ON u.unit_id=w.unit_id WHERE w.status='COMPLETE'").fetchall()
    rows.sort(key=lambda r: (order.get(r["state"], 999), r["state"], r["district_name"], r["agency_name"],
                             r["start_date"]))
    try:
        for w in rows:
            st = unit_stats[w["unit_id"]]
            for p in cp.pages(w["window_id"]):
                body = gzip.decompress((raw_root / p["raw_path"]).read_bytes())
                for i, rec in enumerate(rc.decode_strict(body)["data"]):
                    dt = rec.get("dataTime")
                    m = YEAR_RE.match(dt) if isinstance(dt, str) else None
                    year = m.group(1) if m else "unknown"
                    has_xy = rec.get("latitude") is not None and rec.get("longitude") is not None
                    line = {"state_requested": w["state"], "statecode": w["statecode"],
                            "district_requested": w["district_name"], "district_id": w["district_id"],
                            "district_alias_ids": json.loads(w["alias_ids"]), "agency_requested": w["agency_name"],
                            "agency_id": w["agency_id"], "dataset_code": code,
                            "endpoint": cfg.source["data_endpoint"], "window_id": w["window_id"],
                            "window_start": w["start_date"], "window_end": w["end_date"], "page": p["page"], "row": i,
                            "raw_file": p["raw_path"],
                            "spatial_resolution": "station_point" if has_xy else "station_no_coordinates",
                            "record": rec}
                    parts.write(w["state"], year, json.dumps(line, ensure_ascii=False) + "\n")
                    st["obs"] += 1
                    sc = rec.get("stationCode")
                    if sc is not None:
                        st["stations"].add(sc)
                        state_stations[w["state"]].add(sc)
                    if isinstance(dt, str):
                        st["first"] = dt if st["first"] is None or dt < st["first"] else st["first"]
                        st["last"] = dt if st["last"] is None or dt > st["last"] else st["last"]
                        if not (w["start_date"] <= dt[:10] <= w["end_date"]):
                            st["outside_window"] += 1
                    dtc = rec.get("datatypeCode")
                    st["datatypes"][dtc] += 1
                    monthly[(w["state"], w["district_name"], w["district_id"], w["agency_name"],
                             dt[:7] if m else "unknown", dtc, rec.get("unit"))] += 1
                    products[(dtc, rec.get("description"), rec.get("unit"), rec.get("dataAcquisitionMode"),
                              rec.get("stationType"))] += 1
    finally:
        parts.close()
    # Publish only a complete, verified export: rows written must equal the saved rows of COMPLETE windows.
    expected = cp.conn.execute(
        "SELECT COALESCE(SUM(p.records), 0) FROM pages p JOIN windows w ON w.window_id = p.window_id "
        "WHERE w.status = 'COMPLETE'").fetchone()[0]
    man = parts.manifest() if building.exists() else {"files": [], "rows": 0}
    if man["rows"] != expected:
        raise RuntimeError(f"export incomplete: wrote {man['rows']} rows, checkpoint has {expected}; "
                           f"not published, left in {building}")
    man.update({"schema": "aquaviz.rainfall.export_manifest.v1", "generated_utc": _now(),
                "expected_rows_from_checkpoint": expected, "dataset_code": code})
    if building.exists():
        _write_atomic(building / "export_manifest.json", json.dumps(man, indent=1, ensure_ascii=False))
    part_dir.parent.mkdir(parents=True, exist_ok=True)
    if part_dir.exists():                       # keep the previously published export; never delete it here
        os.replace(part_dir, part_dir.with_name(
            f"{part_dir.name}.__previous_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}__"))
    if building.exists():
        os.replace(building, part_dir)
    else:
        part_dir.mkdir(parents=True, exist_ok=True)

    snap = snapshot(cp, queue, max_attempts)
    # ---- unit / district coverage
    units = _units(cp)
    wcount = defaultdict(Counter)
    for r in cp.conn.execute("SELECT unit_id, status FROM windows"):
        wcount[r[0]][r[1]] += 1
    dist_rows = []
    for u in units:
        st, c = unit_stats.get(u["unit_id"]), wcount[u["unit_id"]]
        dist_rows.append([u["state"], u["statecode"], u["district_id"], u["district_name"],
                          ";".join(json.loads(u["alias_ids"])), u["agency_id"], u["agency_name"],
                          sum(c.values()), c[ck.COMPLETE], c[ck.CONFIRMED_EMPTY], c[ck.PENDING] + c[ck.PARTIAL],
                          c[ck.FAILED], c[ck.REVIEW_REQUIRED], c[ck.SPLIT],
                          st["obs"] if st else 0, len(st["stations"]) if st else 0,
                          st["first"] if st else "", st["last"] if st else "",
                          json.dumps(dict(st["datatypes"]), sort_keys=True) if st else "{}",
                          st["outside_window"] if st else 0])
    tasks = {r["task_id"]: r for r in cp.conn.execute("SELECT * FROM discovery")}
    covered = {(u["state"], did) for u in units for did in json.loads(u["alias_ids"])}
    for d in cp.conn.execute("SELECT * FROM districts ORDER BY state, district_name"):
        if (d["state"], d["district_id"]) not in covered:
            t = tasks.get(f"agencies:{code}:{d['district_id']}")
            status = t["status"] if t else "NOT_CHECKED"
            note = {"CONFIRMED_EMPTY": "NO_RAINFALL_AGENCY_IN_SOURCE"}.get(status, f"AGENCY_DISCOVERY_{status}")
            dist_rows.append([d["state"], d["statecode"], d["district_id"], d["district_name"], d["district_id"], "",
                              note, 0, 0, 0, 0, 0, 0, 0, 0, 0, "", "", "{}", 0])
    _write_csv(cov_dir / "rainfall_district_coverage.csv",
               ["state", "statecode", "district_id", "district_name", "district_alias_ids", "agency_id", "agency_name",
                "windows", "complete", "confirmed_empty", "pending", "failed", "review_required", "split",
                "observations_saved", "stations", "earliest_datatime", "latest_datatime", "rows_by_datatypecode",
                "rows_outside_requested_window"], dist_rows)
    _write_csv(cov_dir / "rainfall_monthly_coverage.csv",
               ["state", "district_name", "district_id", "agency_name", "year_month", "datatypecode", "unit",
                "observations"], [[*k, v] for k, v in sorted(monthly.items(), key=lambda kv: tuple(map(str, kv[0])))])
    # ---- unresolved
    unresolved = []
    for r in cp.conn.execute(
            "SELECT w.*, u.state, u.district_name, u.district_id, u.agency_name FROM windows w "
            "JOIN units u ON u.unit_id=w.unit_id WHERE w.status IN ('FAILED','REVIEW_REQUIRED','PENDING','PARTIAL') "
            "ORDER BY u.state, u.district_name, w.start_date"):
        unresolved.append(["window", r["status"], r["state"], r["district_name"], r["district_id"], r["agency_name"],
                           r["start_date"], r["end_date"], r["window_id"], r["attempts"], r["pages_done"],
                           r["last_error"] or ""])
    for t in tasks.values():
        if t["status"] not in (ck.T_DONE, ck.T_EMPTY):
            unresolved.append(["discovery:" + t["kind"], t["status"], t["state"] or "", t["district_name"] or "",
                               t["district_id"] or "", "", "", "", t["task_id"], t["attempts"], "", t["last_error"] or ""])
    for item in json.loads(cp.get_meta("unrepresentable_units") or "[]"):
        unresolved.append(["unit", "UNREPRESENTABLE_NAME", item["state"], item["district"], item["district_id"],
                           item["agency"], "", "", "", "", "", item["reason"]])
    for item in snap["states_not_in_source"]:
        unresolved.append(["state", "NOT_IN_SOURCE", item["state"], "", "", "", "", "", "", "", "", item["reason"]])
    _write_csv(cov_dir / "rainfall_unresolved.csv",
               ["item", "status", "state", "district_name", "district_id", "agency_name", "start_date", "end_date",
                "id", "attempts", "pages_saved", "last_error"], unresolved)
    # ---- state coverage
    state_rows, table = [], []
    for s in queue.states:
        v = snap["by_state"][s]
        su = [u for u in units if u["state"] == s]
        firsts = [unit_stats[u["unit_id"]]["first"] for u in su if unit_stats.get(u["unit_id"])
                  and unit_stats[u["unit_id"]]["first"]]
        lasts = [unit_stats[u["unit_id"]]["last"] for u in su if unit_stats.get(u["unit_id"])
                 and unit_stats[u["unit_id"]]["last"]]
        obs = sum(unit_stats[u["unit_id"]]["obs"] for u in su if u["unit_id"] in unit_stats)
        with_obs = len({u["district_id"] for u in su if unit_stats.get(u["unit_id"]) and unit_stats[u["unit_id"]]["obs"]})
        row = {"state": s, "districts_available": v["districts_available"],
               "districts_with_rainfall_agency": v["districts_with_rainfall_agency"],
               "districts_processed": v["districts_processed"], "districts_with_observations": with_obs,
               "request_units": v["request_units"], "rainfall_observations": obs,
               "stations": len(state_stations[s]), "earliest_datatime": min(firsts) if firsts else None,
               "latest_datatime": max(lasts) if lasts else None, "unresolved_windows": v["unresolved_windows"],
               "windows": v["windows"]}
        table.append(row)
        state_rows.append([row[k] for k in ("state", "districts_available", "districts_with_rainfall_agency",
                                            "districts_processed", "districts_with_observations", "request_units",
                                            "rainfall_observations", "stations", "earliest_datatime",
                                            "latest_datatime", "unresolved_windows")]
                          + [json.dumps(v["windows"], sort_keys=True)])
    _write_csv(cov_dir / "rainfall_four_state_coverage.csv",
               ["state", "districts_available", "districts_with_rainfall_agency", "districts_processed",
                "districts_with_observations", "request_units", "rainfall_observations", "stations",
                "earliest_datatime", "latest_datatime", "unresolved_windows", "windows_by_status"], state_rows)
    remaining = snap["pending_windows"] + cp.scalar(
        "SELECT COUNT(*) FROM windows WHERE status='FAILED' AND attempts < ?", (max_attempts,))
    summary = {
        "title": "AquaViz Level 2 rainfall collection summary", "generated_utc": _now(),
        "source": {"provider": "India-WRIS", "endpoint": "POST " + cfg.source["data_endpoint"],
                   "dataset_code": code, "catalogue_row": json.loads(cp.get_meta("dataset_catalogue_row") or "null")},
        "period": {"start": queue.start.isoformat(), "end": queue.end.isoformat()},
        "spatial_resolution": "station-level rows (stationCode, latitude, longitude) requested per source district "
                              "and agency; no district-level or gridded values are produced or implied",
        "units_and_time": "dataValue and unit verbatim; dataTime naive strings verbatim (not converted)",
        "products": [{"datatypeCode": k[0], "description": k[1], "unit": k[2], "dataAcquisitionMode": k[3],
                      "stationType": k[4], "observations": n} for k, n in products.most_common()],
        "states": table, "counters": {k: snap[k] for k in (
            "source_districts", "districts_processed", "request_units", "windows_by_status", "observations_downloaded",
            "observations_saved", "api_requests_transmitted", "last_successful_request_utc", "discovery_tasks")},
        "partitions": {"dir": part_dir.relative_to(cfg.root).as_posix(),
                       "files": len(parts.files), "rows_written": sum(parts.files.values())},
        "complete": remaining == 0 and snap["discovery_tasks"].get(ck.T_PENDING, 0) == 0
                    and snap["discovery_tasks"].get(ck.T_FAILED, 0) == 0 and code is not None,
        "unattempted_or_retryable_windows": remaining,
        "unresolved_items": len(unresolved),
        "coverage_files": [p.relative_to(cfg.root).as_posix() for p in sorted(cov_dir.glob("rainfall_*.csv"))],
    }
    _write_atomic(queue.summary_file, json.dumps(summary, indent=1, ensure_ascii=False))
    return summary
