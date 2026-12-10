"""ET progress, status, partitioned dataset, coverage and missing-data reports (derived from the checkpoint).

Counting rules:
- *requests*: HTTP attempts in the ledger (retries and calibration included);
- *rows downloaded*: every row on every saved data page, including end+1 rows and pages of split windows;
- *observations saved*: rows inside the requested window on pages of COMPLETE windows: the exported rows.
  Rows outside the window (the source's end+1 row, which is also the next window's first day) stay in the
  raw archive and are counted, never exported twice.

Export streams one archived page at a time into
``partitions/state=<State>/year=<YYYY>/et_<State>_<YYYY>.jsonl.gz``: provenance plus the source row
**verbatim** under ``record`` (dataValue, date, district spelling as sent; no unit is invented).
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import os
import re
import shutil
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import et_checkpoint as ck
from . import et_contract as ec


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
    tasks = {r["task_id"]: r for r in cp.conn.execute("SELECT * FROM discovery")}
    dists = cp.conn.execute("SELECT * FROM districts").fetchall()
    units = _units(cp)
    unit_by_alias: dict[tuple[str, str], list[str]] = defaultdict(list)
    for u in units:
        for did in json.loads(u["alias_ids"]):
            unit_by_alias[(u["state"], did)].append(u["unit_id"])
    wstat, wfail_open = defaultdict(Counter), Counter()
    for r in cp.conn.execute("SELECT unit_id, status, attempts FROM windows"):
        wstat[r["unit_id"]][r["status"]] += 1
        if r["status"] == ck.FAILED and r["attempts"] < max_attempts:
            wfail_open[r["unit_id"]] += 1
    saved_by_unit = Counter()
    for r in cp.conn.execute("SELECT unit_id, SUM(records_saved) FROM windows WHERE status='COMPLETE' GROUP BY unit_id"):
        saved_by_unit[r[0]] = r[1] or 0
    code = cp.get_meta("dataset_code")
    by_state = {}
    for s in queue.states:
        sd = [d for d in dists if d["state"] == s]
        processed = with_product = 0
        for d in sd:
            t = tasks.get(f"agencies:{code}:{d['district_id']}")
            if t is None or t["status"] not in (ck.T_DONE, ck.T_EMPTY):
                continue
            uids = unit_by_alias.get((s, d["district_id"]), [])
            with_product += bool(uids)
            processed += sum(wstat[u][ck.PENDING] + wstat[u][ck.PARTIAL] + wfail_open[u] for u in uids) == 0 and \
                (not uids or all(sum(wstat[u].values()) for u in uids))
        su = [u for u in units if u["state"] == s]
        c = Counter()
        for u in su:
            c.update(wstat[u["unit_id"]])
        by_state[s] = {"districts_available": len(sd), "districts_with_et_product": with_product,
                       "districts_processed": processed, "request_units": len(su), "windows": dict(c),
                       "observations_saved": sum(saved_by_unit[u["unit_id"]] for u in su),
                       "unresolved_windows": c[ck.REVIEW_REQUIRED] + c[ck.FAILED]}
    counts = cp.window_counts()
    return {
        "dataset_code": code,
        "window_policy": cp.get_meta("window_policy"),
        "source_districts": len(dists),
        "districts_processed": sum(v["districts_processed"] for v in by_state.values()),
        "request_units": len(units),
        "windows_by_status": counts,
        "completed_windows": counts[ck.COMPLETE],
        "pending_windows": counts[ck.PENDING] + counts[ck.PARTIAL],
        "confirmed_empty_windows": counts[ck.CONFIRMED_EMPTY],
        "failed_windows": counts[ck.FAILED],
        "review_required_windows": counts[ck.REVIEW_REQUIRED],
        "unresolved_windows": counts[ck.FAILED] + counts[ck.REVIEW_REQUIRED],
        "split_windows": counts[ck.SPLIT],
        "rows_downloaded": cp.scalar("SELECT SUM(records) FROM pages"),
        "observations_saved": cp.scalar("SELECT SUM(records_saved) FROM windows WHERE status='COMPLETE'"),
        "api_requests_transmitted": cp.scalar("SELECT COUNT(*) FROM requests"),
        "last_successful_request_utc": cp.conn.execute(
            "SELECT MAX(requested_utc) FROM requests WHERE outcome IN ('OK','EMPTY','NO_DATA_ET')").fetchone()[0],
        "discovery_tasks": dict(Counter(t["status"] for t in tasks.values())),
        "states_not_in_source": json.loads(cp.get_meta("states_not_in_source") or "[]"),
        "checkpoint": str(cp.path),
        "by_state": by_state,
    }


def write_progress(path: Path, cp: ck.Checkpoint, queue, max_attempts: int, *, process_status: str,
                   current: dict | None, run_id: int | None, requests_this_run: int | None) -> dict:
    doc = {"title": "AQUAVIZ - LEVEL 3 EVAPOTRANSPIRATION COLLECTION: " + ", ".join(queue.states),
           "updated_utc": _now(), "process_status": process_status, "runner_pid": os.getpid(), "run_id": run_id,
           "period": {"start": queue.start.isoformat(), "end": queue.end.isoformat(), "end_setting": queue.end_setting},
           "current": {"state": None, "district": None, "product": None, "date": None, **(current or {})},
           "requests_this_run": requests_this_run, **snapshot(cp, queue, max_attempts)}
    _write_atomic(path, json.dumps(doc, indent=1, ensure_ascii=False))
    return doc


def format_status(doc: dict) -> str:
    cur = doc.get("current") or {}
    lines = [doc.get("title", "ET"),
             f"updated {doc.get('updated_utc')}  status {doc.get('process_status')}  datasetcode "
             f"{doc.get('dataset_code')}  window policy {doc.get('window_policy')}  period "
             f"{doc['period']['start']}..{doc['period']['end']}",
             f"current: {cur.get('state')} / {cur.get('district')} / {cur.get('product')} / {cur.get('date')}",
             f"districts {doc['districts_processed']}/{doc['source_districts']} processed; units {doc['request_units']}",
             f"windows: complete {doc['completed_windows']}, pending {doc['pending_windows']}, confirmed empty "
             f"{doc['confirmed_empty_windows']}, unresolved {doc['unresolved_windows']} (failed "
             f"{doc['failed_windows']}, review {doc['review_required_windows']}), split {doc['split_windows']}",
             f"ET observations saved {doc['observations_saved']:,} (rows downloaded {doc['rows_downloaded']:,}); "
             f"HTTP requests {doc['api_requests_transmitted']:,}; last success {doc['last_successful_request_utc']}",
             f"checkpoint {doc.get('checkpoint')}",
             f"{'state':<16}{'districts':>10}{'w/product':>10}{'processed':>10}{'units':>7}{'saved obs':>12}"
             f"{'unresolved':>11}"]
    for s, v in doc["by_state"].items():
        lines.append(f"{s:<16}{v['districts_available']:>10}{v['districts_with_et_product']:>10}"
                     f"{v['districts_processed']:>10}{v['request_units']:>7}{v['observations_saved']:>12,}"
                     f"{v['unresolved_windows']:>11}")
    if doc.get("states_not_in_source"):
        lines.append(f"states not in the ET state list: {doc['states_not_in_source']}")
    return "\n".join(lines)


def _ranges(days: list[date]) -> list[tuple[date, date]]:
    out = []
    for d in sorted(days):
        if out and d == out[-1][1] + timedelta(days=1):
            out[-1] = (out[-1][0], d)
        else:
            out.append((d, d))
    return out


class _Partitions:
    def __init__(self, root: Path) -> None:
        self.root, self.open, self.state, self.files = root, {}, None, Counter()

    def write(self, state: str, year: str, line: str) -> None:
        if state != self.state:
            self.close()
            self.state = state
        fh = self.open.get(year)
        if fh is None:
            s = re.sub(r"[^A-Za-z0-9]+", "_", state).strip("_")
            p = self.root / f"state={s}" / f"year={year}" / f"et_{s}_{year}.jsonl.gz"
            p.parent.mkdir(parents=True, exist_ok=True)
            fh = self.open[year] = gzip.open(p, "at", encoding="utf-8", compresslevel=6)
        fh.write(line)
        self.files[(state, year)] += 1

    def close(self) -> None:
        for fh in self.open.values():
            fh.close()
        self.open = {}


def export(cp: ck.Checkpoint, cfg, queue, max_attempts: int) -> dict:
    raw_root, part_dir, cov_dir = cfg.path("raw_dir"), cfg.path("partitions_dir"), cfg.path("coverage_dir")
    code = cp.get_meta("dataset_code")
    building = part_dir.with_name(part_dir.name + ".__building__")
    if building.exists():
        shutil.rmtree(building)
    parts = _Partitions(building)
    order = {s: i for i, s in enumerate(queue.states)}
    units = sorted(_units(cp), key=lambda u: (order.get(u["state"], 999), u["state"], u["district_name"], u["agency_name"]))
    windows_by_unit = defaultdict(list)
    for w in cp.conn.execute("SELECT * FROM windows ORDER BY start_date"):
        windows_by_unit[w["unit_id"]].append(w)
    unit_rows, monthly, yearly, products, missing = [], Counter(), Counter(), Counter(), []
    state_stats = defaultdict(lambda: {"obs": 0, "first": None, "last": None, "districts_with_obs": set()})
    q_start, q_end = queue.start, queue.end
    try:
        for u in units:
            dates, values_null, dup_dates, plus1, other, returned_names = set(), 0, 0, 0, 0, Counter()
            obs = 0
            for w in windows_by_unit[u["unit_id"]]:
                if w["status"] != ck.COMPLETE:
                    continue
                for p in cp.pages(w["window_id"]):
                    meta = json.loads(p["metadata"] or "{}")
                    plus1 += meta.get("end_plus_1", 0)
                    other += meta.get("other_outside", 0)
                    body = gzip.decompress((raw_root / p["raw_path"]).read_bytes())
                    for i, rec in enumerate(ec.decode_strict(body)["data"]):
                        d = ec.row_date(rec)
                        if d is None or not (w["start_date"] <= d <= w["end_date"]):
                            continue                          # counted above; kept only in the raw archive
                        if d in dates:
                            dup_dates += 1
                        dates.add(d)
                        obs += 1
                        values_null += rec.get("dataValue") is None
                        returned_names[str(rec.get("districtName"))] += 1
                        line = {"state_requested": u["state"], "statecode": u["statecode"],
                                "district_requested": u["district_name"], "district_id": u["district_id"],
                                "district_alias_ids": json.loads(u["alias_ids"]), "agency_or_product": u["agency_name"],
                                "agency_id": u["agency_id"], "dataset_code": code,
                                "endpoint": cfg.source["data_endpoint"], "window_id": w["window_id"],
                                "window_start": w["start_date"], "window_end": w["end_date"], "page": p["page"],
                                "row": i, "raw_file": p["raw_path"], "spatial_resolution": "district (source unit)",
                                "unit_reported_by_source": rec.get("unit"), "record": rec}
                        parts.write(u["state"], d[:4], json.dumps(line, ensure_ascii=False) + "\n")
                        monthly[(u["state"], u["district_name"], u["district_id"], u["agency_name"], d[:7])] += 1
                        yearly[(u["state"], u["district_name"], u["district_id"], u["agency_name"], d[:4])] += 1
            products[(u["state"], u["agency_name"])] += obs
            first, last = (min(dates), max(dates)) if dates else (None, None)
            ss = state_stats[u["state"]]
            ss["obs"] += obs
            if dates:
                ss["districts_with_obs"].add(u["district_id"])
                ss["first"] = first if ss["first"] is None or first < ss["first"] else ss["first"]
                ss["last"] = last if ss["last"] is None or last > ss["last"] else ss["last"]
            # missing dates in the requested period, with the reason the checkpoint gives for each window
            status_by_day = {}
            for w in windows_by_unit[u["unit_id"]]:
                if w["status"] == ck.SPLIT:
                    continue
                reason = {ck.COMPLETE: "SOURCE_RETURNED_NO_ROW_FOR_DATE", ck.CONFIRMED_EMPTY: "CONFIRMED_EMPTY_WINDOW",
                          ck.FAILED: "UNRESOLVED_FAILED", ck.REVIEW_REQUIRED: "UNRESOLVED_REVIEW",
                          ck.PENDING: "NOT_YET_COLLECTED", ck.PARTIAL: "NOT_YET_COLLECTED"}[w["status"]]
                d0, d1 = date.fromisoformat(w["start_date"]), date.fromisoformat(w["end_date"])
                status_by_day.update({(d0 + timedelta(days=k)).isoformat(): reason for k in range((d1 - d0).days + 1)})
            by_reason = defaultdict(list)
            day = q_start
            while day <= q_end:
                iso = day.isoformat()
                if iso not in dates:
                    by_reason[status_by_day.get(iso, "NOT_PLANNED")].append(day)
                day += timedelta(days=1)
            n_missing = 0
            for reason, days in by_reason.items():
                for a, b in _ranges(days):
                    n = (b - a).days + 1
                    n_missing += n
                    missing.append([u["state"], u["district_name"], u["district_id"], u["agency_name"],
                                    a.isoformat(), b.isoformat(), n, reason])
            c = Counter(w["status"] for w in windows_by_unit[u["unit_id"]])
            unit_rows.append([u["state"], u["statecode"], u["district_id"], u["district_name"],
                              ";".join(json.loads(u["alias_ids"])), u["agency_id"], u["agency_name"],
                              sum(c.values()), c[ck.COMPLETE], c[ck.CONFIRMED_EMPTY], c[ck.PENDING] + c[ck.PARTIAL],
                              c[ck.FAILED], c[ck.REVIEW_REQUIRED], c[ck.SPLIT], obs, first or "", last or "",
                              n_missing, dup_dates, values_null, plus1, other,
                              json.dumps(dict(returned_names), ensure_ascii=False, sort_keys=True)])
    finally:
        parts.close()
    old = part_dir.with_name(part_dir.name + ".__previous__")
    if part_dir.exists():
        if old.exists():
            shutil.rmtree(old)
        os.replace(part_dir, old)
    part_dir.parent.mkdir(parents=True, exist_ok=True)
    if building.exists():
        os.replace(building, part_dir)
    else:
        part_dir.mkdir(parents=True, exist_ok=True)
    if old.exists():
        shutil.rmtree(old)                           # derived data only; the raw archive is never removed

    snap = snapshot(cp, queue, max_attempts)
    tasks = {r["task_id"]: r for r in cp.conn.execute("SELECT * FROM discovery")}
    covered = {(u["state"], did) for u in units for did in json.loads(u["alias_ids"])}
    for d in cp.conn.execute("SELECT * FROM districts ORDER BY state, district_name"):
        if (d["state"], d["district_id"]) not in covered:
            t = tasks.get(f"agencies:{code}:{d['district_id']}")
            st = t["status"] if t else "NOT_CHECKED"
            unit_rows.append([d["state"], d["statecode"], d["district_id"], d["district_name"], d["district_id"], "",
                              "NO_ET_PRODUCT_IN_SOURCE" if st == ck.T_EMPTY else f"PRODUCT_DISCOVERY_{st}",
                              0, 0, 0, 0, 0, 0, 0, 0, "", "", "", 0, 0, 0, 0, "{}"])
    _write_csv(cov_dir / "et_district_coverage.csv",
               ["state", "statecode", "district_id", "district_name", "district_alias_ids", "agency_id",
                "agency_or_product", "windows", "complete", "confirmed_empty", "pending", "failed", "review_required",
                "split", "observations_saved", "earliest_date", "latest_date", "missing_days_in_period",
                "repeated_dates", "null_values", "end_plus_1_rows_not_exported", "other_out_of_window_rows",
                "district_names_returned"], unit_rows)
    _write_csv(cov_dir / "et_monthly_coverage.csv",
               ["state", "district_name", "district_id", "agency_or_product", "year_month", "observations"],
               [[*k, v] for k, v in sorted(monthly.items())])
    _write_csv(cov_dir / "et_yearly_coverage.csv",
               ["state", "district_name", "district_id", "agency_or_product", "year", "observations"],
               [[*k, v] for k, v in sorted(yearly.items())])
    _write_csv(cov_dir / "et_product_coverage.csv", ["state", "agency_or_product", "observations"],
               [[*k, v] for k, v in sorted(products.items())])
    _write_csv(cov_dir / "et_missing_data.csv",
               ["state", "district_name", "district_id", "agency_or_product", "from_date", "to_date", "days", "reason"],
               missing)
    unresolved = []
    for r in cp.conn.execute(
            "SELECT w.*, u.state, u.district_name, u.district_id, u.agency_name FROM windows w JOIN units u "
            "ON u.unit_id=w.unit_id WHERE w.status IN ('FAILED','REVIEW_REQUIRED','PENDING','PARTIAL') "
            "ORDER BY u.state, u.district_name, w.start_date"):
        unresolved.append(["window", r["status"], r["state"], r["district_name"], r["district_id"], r["agency_name"],
                           r["start_date"], r["end_date"], r["window_id"], r["attempts"], r["last_error"] or ""])
    for t in tasks.values():
        if t["status"] not in (ck.T_DONE, ck.T_EMPTY):
            unresolved.append(["discovery:" + t["kind"], t["status"], t["state"] or "", t["district_name"] or "",
                               t["district_id"] or "", "", "", "", t["task_id"], t["attempts"], t["last_error"] or ""])
    for item in json.loads(cp.get_meta("unrepresentable_units") or "[]"):
        unresolved.append(["unit", "UNREPRESENTABLE_NAME", item["state"], item["district"], item["district_id"],
                           item["agency"], "", "", "", "", item["reason"]])
    for item in snap["states_not_in_source"]:
        unresolved.append(["state", "NOT_IN_SOURCE", item["state"], "", "", "", "", "", "", "", item["reason"]])
    _write_csv(cov_dir / "et_unresolved.csv", ["item", "status", "state", "district_name", "district_id",
                                               "agency_or_product", "start_date", "end_date", "id", "attempts",
                                               "last_error"], unresolved)
    table, rows = [], []
    for s in queue.states:
        v, ss = snap["by_state"][s], state_stats[s]
        row = {"state": s, "districts_available": v["districts_available"],
               "districts_with_et_product": v["districts_with_et_product"],
               "districts_processed": v["districts_processed"],
               "districts_with_observations": len(ss["districts_with_obs"]), "request_units": v["request_units"],
               "et_observations": ss["obs"], "earliest_date": ss["first"], "latest_date": ss["last"],
               "unresolved_windows": v["unresolved_windows"], "windows": v["windows"]}
        table.append(row)
        rows.append([row[k] for k in ("state", "districts_available", "districts_with_et_product", "districts_processed",
                                      "districts_with_observations", "request_units", "et_observations",
                                      "earliest_date", "latest_date", "unresolved_windows")]
                    + [json.dumps(v["windows"], sort_keys=True)])
    _write_csv(cov_dir / "et_four_state_coverage.csv",
               ["state", "districts_available", "districts_with_et_product", "districts_processed",
                "districts_with_observations", "request_units", "et_observations", "earliest_date", "latest_date",
                "unresolved_windows", "windows_by_status"], rows)
    remaining = snap["pending_windows"] + cp.scalar(
        "SELECT COUNT(*) FROM windows WHERE status='FAILED' AND attempts < ?", (max_attempts,))
    cat_status = (json.loads(cp.get_meta("catalogue_status") or "null") or {}).get("status")
    disc_mode = cp.get_meta("discovery_mode")
    has_source_identity = (code is not None) or (cat_status == "NOT_LISTED" and disc_mode == "VERIFIED_SOURCE_REGISTRY")
    summary = {
        "title": "AquaViz Level 3 evapotranspiration collection summary", "generated_utc": _now(),
        "source": {"provider": "India-WRIS", "endpoint": "POST " + cfg.source["data_endpoint"], "dataset_code": code,
                   "catalogue_status": cat_status,
                   "discovery_mode": disc_mode,
                   "catalogue_row": json.loads(cp.get_meta("dataset_catalogue_row") or "null"),
                   "other_et_catalogue_rows_not_collected": json.loads(cp.get_meta("other_et_catalogue_rows") or "[]"),
                   "window_policy": cp.get_meta("window_policy"),
                   "window_policy_evidence": cp.get_meta("window_policy_evidence")},
        "period": {"start": q_start.isoformat(), "end": q_end.isoformat()},
        "spatial_resolution": "district: one value per district, product and date as served by the source; no "
                              "station, grid or coordinate fields are supplied",
        "temporal_resolution": "dated rows (YYYY-MM-DD) exactly as served; frequency is reported from observed dates, "
                               "not assumed",
        "measurement": "dataValue verbatim; the source sends no unit (unit UNVERIFIED; actual vs reference ET "
                       "UNVERIFIED, see M1 audit); missing values are not zero-filled",
        "products": [{"state": k[0], "agency_or_product": k[1], "observations": n} for k, n in sorted(products.items())],
        "states": table,
        "counters": {k: snap[k] for k in ("source_districts", "districts_processed", "request_units", "windows_by_status",
                                          "rows_downloaded", "observations_saved", "api_requests_transmitted",
                                          "last_successful_request_utc", "discovery_tasks")},
        "partitions": {"dir": part_dir.relative_to(cfg.root).as_posix(), "files": len(parts.files),
                       "rows_written": sum(parts.files.values())},
        "missing_date_ranges": len(missing),
        "complete": remaining == 0 and has_source_identity and snap["discovery_tasks"].get(ck.T_PENDING, 0) == 0
                    and snap["discovery_tasks"].get(ck.T_FAILED, 0) == 0 and not unresolved,
        "complete_note": "complete=true only when every planned window and discovery task is resolved and nothing is "
                         "unresolved; confirmed-empty periods are listed in et_missing_data.csv",
        "unattempted_or_retryable_windows": remaining,
        "unresolved_items": len(unresolved),
        "coverage_files": [p.relative_to(cfg.root).as_posix() for p in sorted(cov_dir.glob("et_*.csv"))],
    }
    _write_atomic(queue.summary_file, json.dumps(summary, indent=1, ensure_ascii=False))
    return summary
