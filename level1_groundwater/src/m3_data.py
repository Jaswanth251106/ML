"""M3 data phases C and D: scopes, window registration, availability, run reports, coverage audit.

Nothing here sends a request or builds a transport. Live requests are made only by the M2 collector
(``collector.cmd_collect`` -> ``WindowExecutor`` -> ``WrisClient``) with an allowed ``m3_gate`` decision that
``level1_groundwater/m3_collect.py`` attaches; every M2 Revision 7 evidence rule (shared validator,
final gate, ledger/archive reconciliation, review states) applies unchanged to every M3 window.

Scopes (the unit an authorization covers, ``scope_id`` = ``m3_gate.scope_hash`` of its window IDs):

- ``REGISTRY``     windows of the M3 manifest (``m3_planning.build_manifest``) built from the
                   **verified** geographic registry of the checkpoint: state/district/agency exactly
                   as the source lists them, half-open monthly windows from 2020-01-01 through the
                   last complete month in IST (``m3_time``; a later end or earlier start is refused,
                   never clamped). Optional narrowing by exact source state names or district IDs.
                   Phase C narrows further to deterministic **probe windows** (``probe_rows``).
- ``WINDOW_LIST``  an explicit list of window keys: revisit rounds (``m3_revisit``) and recollection
                   after an operator recovery decision (``m3_recovery``), each in its own round
                   checkpoint, never in the original one.

A scope is recomputed from its specification at run time and must hash to the authorized
``scope_id``; a changed registry (new agencies, another end date) therefore needs a new authorization.

Phase C availability (``availability``) is derived only from archived India-WRIS evidence of probe
windows: VERIFIED_COMPLETE windows with records prove data exists for that month; a month is
"no data" only when the window is VERIFIED_EMPTY, which the M2 contract grants only after
``empty_confirm_attempts`` independent no-data envelopes; source errors (FAILED, REVIEW_REQUIRED,
BLOCKED) are kept apart and never read as "no data"; planned windows prove nothing.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from . import CODE_VERSION
from . import api_contract as ac
from . import geography as geo
from . import m3_discovery as md
from . import m3_gate as gate
from . import m3_paths
from . import m3_phase_report as rep
from . import m3_planning as mp
from . import m3_time as mt
from .checkpoint import RECOVERED_PREFIX, Checkpoint
from .request_planner import PlanError, make_window

DATA_VERSION = "level1_groundwater m3-data 0.1.0"
REGISTRY, WINDOW_LIST = "REGISTRY", "WINDOW_LIST"
DATA_PHASES = ("C", "D")
DEFAULT_PROBE_MONTHS = (1,)              # January of every year, plus the last month of the range

# window-level availability classes (Phase C)
W_DATA, W_EMPTY, W_ERROR, W_PENDING, W_UNREGISTERED = ("DATA_PRESENT", "CONFIRMED_NO_DATA", "SOURCE_ERROR_UNRESOLVED",
                                                       "NOT_YET_DETERMINED", "NOT_REGISTERED")
# triple-level availability classes
A_AVAILABLE = "AVAILABLE"
A_NONE_IN_PROBES = "NO_DATA_IN_PROBED_WINDOWS"        # never "no data at all": only the probed months
A_UNRESOLVED = "UNRESOLVED_SOURCE_ERRORS"
A_UNDETERMINED = "NOT_YET_DETERMINED"

FAILED_STATES = ("FAILED", "REVIEW_REQUIRED", "BLOCKED")
PENDING_STATES = ("PENDING", "RETRY_PENDING", "PARTIAL", "IN_PROGRESS")
NO_NATIONWIDE_CLAIM = mp.NO_CLAIM


class ScopeError(ValueError):
    """A data scope specification is invalid or cannot be reproduced (fail closed)."""


# ----------------------------------------------------------------------------- scopes
def _str_list(v, label: str) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        raise ScopeError(f"{label} must be a list of non-empty strings")
    return list(v)


def normalise_spec(spec: dict, now: datetime) -> dict:
    """Validate a scope specification and resolve its dates (explicit, reproducible; never clamped)."""
    if not isinstance(spec, dict):
        raise ScopeError("scope specification must be an object")
    src = spec.get("source")
    if src == REGISTRY:
        try:
            seg = mt.collection_segments(now, date.fromisoformat(spec["start"]) if spec.get("start") else None,
                                         date.fromisoformat(spec["end"]) if spec.get("end") else None)
        except (mt.DatePolicyError, ValueError) as exc:
            raise ScopeError(f"date range refused: {exc}") from exc
        bulk = seg["segments"][0]
        months = spec.get("probe_months")
        if months is not None and not (isinstance(months, list) and months
                                       and all(isinstance(m, int) and not isinstance(m, bool) and 1 <= m <= 12
                                               for m in months)):
            raise ScopeError("probe_months must be a non-empty list of month numbers 1..12")
        rr = spec.get("revisit_round", "R00")
        if rr != "R00":
            raise ScopeError("a REGISTRY scope belongs to the base round R00 (revisits use WINDOW_LIST scopes)")
        out = {"source": REGISTRY, "start": bulk["start"], "end": bulk["end_inclusive"],
               "states": sorted(_str_list(spec.get("states"), "states")),
               "district_ids": sorted(_str_list(spec.get("district_ids"), "district_ids")),
               "probe_months": sorted(set(months)) if months else None, "revisit_round": "R00"}
        # Optional agency exclusion (exact source agency names), e.g. a quarantined feed. Present only when
        # non-empty, so every earlier specification normalises exactly as before (same scope_id).
        excl = sorted(set(_str_list(spec.get("exclude_agencies"), "exclude_agencies")))
        if excl:
            out["exclude_agencies"] = excl
        return out
    if src == WINDOW_LIST:
        wins = spec.get("windows")
        if not (isinstance(wins, list) and wins):
            raise ScopeError("a WINDOW_LIST scope needs a non-empty 'windows' list")
        keys = []
        for k in wins:
            if not (isinstance(k, list) and len(k) == 5 and all(isinstance(x, str) and x for x in k)):
                raise ScopeError("each window is [state, district, agency, start_date, end_exclusive]")
            try:
                s, e = date.fromisoformat(k[3]), date.fromisoformat(k[4])
            except ValueError as exc:
                raise ScopeError(f"bad window dates {k[3:]}: {exc}") from exc
            if s < mt.COLLECTION_START or e <= s or e > mt.local_today(now):
                raise ScopeError(f"window {k} is outside 2020-01-01..yesterday (IST) or empty")
            keys.append(list(k))
        origin = spec.get("origin")
        if origin not in ("REVISIT", "RECOVERY"):
            raise ScopeError("a WINDOW_LIST scope's origin is REVISIT or RECOVERY")
        rr = spec.get("revisit_round")
        try:
            from . import m3_revisit as rv
            if rv.round_number(rr) < 1:
                raise ScopeError("revisit and recovery scopes run in rounds R01..R99, never in the base round")
        except rv.RevisitError as exc:
            raise ScopeError(str(exc)) from exc
        ev = spec.get("evidence_sha256")
        if not (isinstance(ev, str) and len(ev) == 64):
            raise ScopeError("a WINDOW_LIST scope cites the sha256 of its round spec or recovery decision")
        return {"source": WINDOW_LIST, "windows": sorted(keys), "origin": origin, "revisit_round": rr,
                "evidence_sha256": ev}
    raise ScopeError(f"unknown scope source {src!r} (REGISTRY or WINDOW_LIST)")


def probe_rows(rows: list[dict], months: Iterable[int]) -> list[dict]:
    """Deterministic probe windows per (state, district, agency): every window starting in one of
    ``months`` plus the triple's last window. Probes are ordinary manifest windows (same identity),
    so a probe's evidence also counts for Phase D and is never requested twice."""
    months = set(months)
    by: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        by[(r["state"], r["district"], r["agency"])].append(r)
    out = []
    for k in sorted(by):
        rs = sorted(by[k], key=lambda r: (r["start_date"], r["end_exclusive"]))
        pick = [r for r in rs if date.fromisoformat(r["start_date"]).month in months]
        if rs[-1] not in pick:
            pick.append(rs[-1])
        out += pick
    return out


def _window_row(w, origin: str) -> dict:
    return {"manifest_id": w.window_id, "origin": origin, "state": w.state_name, "district": w.district_name,
            "agency": w.agency_name, "start_date": w.start_date, "end_exclusive": w.end_exclusive,
            "api_startdate": w.api_startdate, "api_enddate": w.api_enddate, "page_size": w.page_size,
            "open_ended": w.open_ended, "source_district_ids": []}


def build_scope(spec: dict, cfg, checkpoint: Path, raw_dir: Path | None, now: datetime) -> dict:
    """The data scope a specification describes now: rows, window IDs and ``scope_id``. Read-only."""
    s = normalise_spec(spec, now)
    today = mt.local_today(now)
    out: dict = {"spec": s, "data_version": DATA_VERSION}
    if s["source"] == REGISTRY:
        if not Path(checkpoint).is_file():
            raise ScopeError(f"no checkpoint at {checkpoint}: run discovery (phases A and B) first")
        with mp.ReadOnlyRegistry(Path(checkpoint)) as reg:
            man = mp.build_manifest(reg, cfg, today, date.fromisoformat(s["start"]), date.fromisoformat(s["end"]),
                                    raw_dir=raw_dir)
        rows = man["rows"]
        if s["states"]:
            rows = [r for r in rows if r["state"] in set(s["states"])]
        if s["district_ids"]:
            rows = [r for r in rows if set(r["source_district_ids"]) & set(s["district_ids"])]
        if s.get("exclude_agencies"):
            rows = [r for r in rows if r["agency"] not in set(s["exclude_agencies"])]
        if s["probe_months"]:
            rows = probe_rows(rows, s["probe_months"])
        out.update(manifest_scope_id=man["scope_id"], manifest_windows=man["windows"],
                   excluded_unknown_geography=man["excluded_unknown_geography"],
                   unavailable_geography=man["unavailable_geography"],
                   excluded_unresolved_spellings=man["excluded_unresolved_spellings"],
                   unverified_variant_groups_kept=man["unverified_variant_groups_kept"])
    else:
        rows = []
        ps = int(cfg.collection["page_size"])
        for st, di, ag, sd, ee in s["windows"]:
            try:
                w = make_window(cfg.dataset_code, st, di, ag, date.fromisoformat(sd), date.fromisoformat(ee), ps, today)
            except PlanError as exc:
                raise ScopeError(f"window {st}|{di}|{ag} {sd}..{ee}: {exc}") from exc
            rows.append(_window_row(w, s["origin"]))
    if not rows:
        raise ScopeError("the scope selects no window (nothing verified to collect for this specification)")
    ids = sorted({r["manifest_id"] for r in rows})
    if len(ids) != len(rows):
        raise ScopeError("the scope lists a window twice")
    rows.sort(key=lambda r: (r["state"], r["district"], r["agency"], r["start_date"], r["end_exclusive"]))
    out.update(rows=rows, window_ids=ids, scope_id=gate.scope_hash(ids), windows=len(ids),
               triples=len({(r["state"], r["district"], r["agency"]) for r in rows}),
               states=sorted({r["state"] for r in rows}),
               date_range=[min(r["start_date"] for r in rows),
                           (date.fromisoformat(max(r["end_exclusive"] for r in rows)) - timedelta(days=1)).isoformat()])
    return out


def unregistered(scope: dict, checkpoint: Path) -> list[str]:
    """Scope windows not yet registered in the checkpoint (they must be registered before collection)."""
    if not Path(checkpoint).is_file():
        return list(scope["window_ids"])
    with mp.ReadOnlyRegistry(Path(checkpoint)) as reg:
        have = {r[0] for r in reg.con.execute("SELECT window_id FROM windows")}
    return [i for i in scope["window_ids"] if i not in have]


def register_scope(scope: dict, cfg, profile, today: date, label: str) -> dict:
    """Register the scope's windows (local checkpoint write, no request). Each window is rebuilt with
    ``make_window`` and must reproduce its manifest identity exactly; existing windows are untouched."""
    wins = []
    for r in scope["rows"]:
        w = make_window(cfg.dataset_code, r["state"], r["district"], r["agency"], date.fromisoformat(r["start_date"]),
                        date.fromisoformat(r["end_exclusive"]), int(r["page_size"]), today)
        if w.window_id != r["manifest_id"]:
            raise ScopeError(f"window {r['manifest_id']} does not reproduce its planned identity ({w.window_id})")
        wins.append(w)
    Path(profile.checkpoint_path).parent.mkdir(parents=True, exist_ok=True)
    with Checkpoint(profile.checkpoint_path, profile=profile.name) as cp:
        run_id = cp.start_run(label, profile.name, cfg.config_version, cfg.sha256, CODE_VERSION,
                              {"scope_id": scope["scope_id"], "spec": scope["spec"], "data_version": DATA_VERSION})
        new = cp.register_windows(wins, run_id)
        cp.end_run(run_id, "COMPLETED", f"{new} new of {len(wins)} scope windows registered; no request sent")
    return {"run_id": run_id, "windows_in_scope": len(wins), "windows_new": new, "already_present": len(wins) - new}


# ----------------------------------------------------------------------------- evidence reading
def _descendants(con, wid: str) -> list[str]:
    rows = con.execute("WITH RECURSIVE d(id) AS (SELECT ? UNION SELECT w.window_id FROM windows w JOIN d "
                       "ON w.parent_window_id=d.id) SELECT id FROM d", (wid,)).fetchall()
    return sorted(r[0] for r in rows)


def _leaf_statuses(con, wid: str) -> list[dict]:
    out = []
    for i in _descendants(con, wid):
        r = con.execute("SELECT window_id, status, record_count, last_error_category, last_error_detail, status_reason "
                        "FROM windows WHERE window_id=?", (i,)).fetchone()
        if r is not None and r["status"] != "SPLIT":
            out.append(dict(r))
    return out


def _window_tree(con) -> tuple[dict[str, dict], dict[str, list[str]]]:
    """All windows and their children, read in one pass. ``windows.parent_window_id`` has no index, so walking
    each scope window with ``_leaf_statuses`` scans the whole table once per node (quadratic in the queue)."""
    rows: dict[str, dict] = {}
    kids: dict[str, list[str]] = defaultdict(list)
    for r in con.execute("SELECT window_id, parent_window_id, status, record_count, last_error_category, "
                         "last_error_detail, status_reason FROM windows"):
        d = dict(r)
        parent = d.pop("parent_window_id")
        rows[d["window_id"]] = d
        if parent is not None:
            kids[parent].append(d["window_id"])
    return rows, kids


def _tree_leaves(tree: tuple[dict, dict], wid: str) -> list[dict]:
    """Same result as ``_leaf_statuses`` from a ``_window_tree``."""
    rows, kids = tree
    seen, todo = {wid}, [wid]
    while todo:
        for k in kids.get(todo.pop(), ()):
            if k not in seen:
                seen.add(k)
                todo.append(k)
    return [dict(rows[i]) for i in sorted(seen) if i in rows and rows[i]["status"] != "SPLIT"]


def window_class(leaves: list[dict]) -> str:
    """Availability class of one planned window from its (split) leaves' M2 statuses."""
    if not leaves:
        return W_UNREGISTERED
    st = [x["status"] for x in leaves]
    if any(x["status"] == "VERIFIED_COMPLETE" and (x["record_count"] or 0) > 0 for x in leaves):
        return W_DATA
    if all(s in ("VERIFIED_EMPTY", "VERIFIED_COMPLETE") for s in st):
        return W_EMPTY
    if any(s in FAILED_STATES for s in st):
        return W_ERROR
    return W_PENDING


def _records_of_valid_pages(con, raw_dir: Path, window_ids: list[str]) -> tuple[list[dict], int]:
    """Records of checksum-verified VALID pages (read-only). Returns (records, unreadable page count)."""
    recs, bad = [], 0
    if not window_ids:
        return recs, bad
    q = ("SELECT body_rel, body_sha256 FROM pages WHERE validation_status='VALID' AND body_rel IS NOT NULL AND "
         f"window_id IN ({','.join('?' for _ in window_ids)}) ORDER BY window_id, page")
    for p in con.execute(q, window_ids):
        try:
            data = (Path(raw_dir) / p["body_rel"]).read_bytes()
        except OSError:
            bad += 1
            continue
        if hashlib.sha256(data).hexdigest() != p["body_sha256"]:
            bad += 1
            continue
        recs += [r for r in (ac.classify(200, data).records or []) if isinstance(r, dict)]
    return recs, bad


def _record_profile(recs: list[dict]) -> dict:
    """Observed time span, months, acquisition modes, units and stations, exactly as the source wrote them."""
    times = sorted(str(r.get("dataTime")) for r in recs if r.get("dataTime") not in (None, ""))
    modes, units = Counter(), Counter()
    stations: dict[str, set] = defaultdict(set)
    for r in recs:
        m = r.get("dataAcquisitionMode")
        m = "NOT_SUPPLIED" if m in (None, "") else str(m)
        modes[m] += 1
        units["NOT_SUPPLIED" if r.get("unit") in (None, "") else str(r.get("unit"))] += 1
        if r.get("stationCode") not in (None, ""):
            stations[m].add(str(r["stationCode"]))
    return {"records": len(recs), "first_data_time": times[0] if times else None,
            "last_data_time": times[-1] if times else None,
            "months_with_records": sorted({t[:7] for t in times if len(t) >= 7}),
            "acquisition_modes": dict(sorted(modes.items())), "units": dict(sorted(units.items())),
            "stations_by_mode": {k: len(v) for k, v in sorted(stations.items())}}


def availability(checkpoint: Path, raw_dir: Path, scope: dict) -> dict:
    """Phase C result per (state, district, agency) from archived evidence of the scope's windows. Read-only."""
    triples: dict[tuple, dict] = {}
    with mp.ReadOnlyRegistry(Path(checkpoint)) as reg:
        for r in scope["rows"]:
            k = (r["state"], r["district"], r["agency"])
            t = triples.setdefault(k, {"state": k[0], "district": k[1], "agency": k[2],
                                       "source_district_ids": r.get("source_district_ids", []), "probes": [],
                                       "_leaf_ids": []})
            leaves = _leaf_statuses(reg.con, r["manifest_id"])
            cls = window_class(leaves)
            t["probes"].append({"window_id": r["manifest_id"], "month": r["start_date"][:7], "class": cls,
                                "statuses": sorted({x["status"] for x in leaves}),
                                "records": sum((x["record_count"] or 0) for x in leaves
                                               if x["status"] == "VERIFIED_COMPLETE"),
                                "errors": sorted({x["last_error_category"] for x in leaves
                                                  if x["status"] in FAILED_STATES and x["last_error_category"]})})
            t["_leaf_ids"] += [x["window_id"] for x in leaves if x["status"] == "VERIFIED_COMPLETE"]
        errors = Counter()
        for t in triples.values():
            ids = [p["window_id"] for p in t["probes"]]
            allids = sorted({i for w in ids for i in _descendants(reg.con, w)})
            if allids:
                for row in reg.con.execute(f"SELECT category, COUNT(*) FROM errors WHERE window_id IN "
                                           f"({','.join('?' for _ in allids)}) GROUP BY category", allids):
                    t.setdefault("source_error_events", {})[row[0]] = row[1]
                    errors[row[0]] += row[1]
            recs, bad = _records_of_valid_pages(reg.con, raw_dir, sorted(set(t.pop("_leaf_ids"))))
            t["observed"] = _record_profile(recs)
            t["observed"]["unreadable_valid_pages"] = bad
            classes = Counter(p["class"] for p in t["probes"])
            t["probe_classes"] = dict(sorted(classes.items()))
            if classes.get(W_DATA):
                t["availability"] = A_AVAILABLE
            elif classes and set(classes) == {W_EMPTY}:
                t["availability"] = A_NONE_IN_PROBES
            elif classes.get(W_ERROR):
                t["availability"] = A_UNRESOLVED
            else:
                t["availability"] = A_UNDETERMINED
            first = next((p["month"] for p in sorted(t["probes"], key=lambda p: p["month"]) if p["class"] == W_DATA), None)
            t["earliest_probed_month_with_data"] = first
            t["probed_2020_01"] = next((p["class"] for p in t["probes"] if p["month"] == "2020-01"), "NOT_PROBED")
            t["unresolved_probes"] = [p["window_id"] for p in t["probes"] if p["class"] in (W_ERROR, W_PENDING,
                                                                                            W_UNREGISTERED)]
    rows = [triples[k] for k in sorted(triples)]
    counts = Counter(t["availability"] for t in rows)
    return {"data_version": DATA_VERSION, "scope_id": scope["scope_id"], "triples": rows,
            "summary": {"triples": len(rows), "by_availability": dict(sorted(counts.items())),
                        "source_error_events": dict(sorted(errors.items())),
                        "modes_observed": dict(sorted(sum((Counter(t["observed"]["acquisition_modes"]) for t in rows),
                                                          Counter()).items()))},
            "basis": ("archived India-WRIS evidence of probe windows only: AVAILABLE = a verified window with records; "
                      "NO_DATA_IN_PROBED_WINDOWS = every probe window VERIFIED_EMPTY (independently confirmed), "
                      "which says nothing about unprobed months; source errors are never read as no data")}


# ----------------------------------------------------------------------------- sizes and storage
def measured_sizes(checkpoint: Path, raw_dir: Path, kind: str = "data", minimum: int = 20) -> dict | None:
    """Observed archive sizes per request from the ledger (bodies) and the archive (sidecars).

    ``None`` until at least ``minimum`` archived responses of ``kind`` exist; then per-request bytes are
    ``max(p95, 1.5 x mean)`` so the preflight can use MEASURED instead of ASSUMED sizes.
    """
    if not Path(checkpoint).is_file():
        return None
    with mp.ReadOnlyRegistry(Path(checkpoint)) as reg:
        rows = reg.con.execute("SELECT body_bytes, meta_rel FROM attempts WHERE kind=? AND body_bytes IS NOT NULL",
                               (kind,)).fetchall()
    if len(rows) < minimum:
        return None
    bodies = sorted(int(r[0]) for r in rows)
    metas = []
    for r in rows:
        try:
            metas.append((Path(raw_dir) / r[1]).stat().st_size)
        except OSError:
            pass
    def per(vals):
        vals = sorted(vals)
        p95 = vals[min(len(vals) - 1, int(0.95 * len(vals)))]
        return float(max(p95, 1.5 * sum(vals) / len(vals)))
    return {"responses": len(rows), "bytes_per_response": per(bodies),
            "sidecar_bytes": per(metas) if metas else None, "mean_body_bytes": sum(bodies) / len(bodies),
            "max_body_bytes": bodies[-1]}


def storage_usage(profile) -> dict:
    total, files = 0, 0
    raw = Path(profile.raw_dir)
    if raw.is_dir():
        for dp, _dn, fn in os.walk(raw):
            for n in fn:
                try:
                    total += (Path(dp) / n).stat().st_size
                    files += 1
                except OSError:
                    pass
    cp = Path(profile.checkpoint_path)
    return {"raw_archive_bytes": total, "raw_archive_files": files,
            "checkpoint_bytes": cp.stat().st_size if cp.is_file() else 0}


# ----------------------------------------------------------------------------- run reports
RUN_CLASS = {"COMPLETED": rep.DONE, "PENDING_WORK_REMAINS": rep.PAUSE, "BUDGET_EXHAUSTED": rep.PAUSE,
             "DEFERRED_RETRY_AFTER": rep.PAUSE, "CIRCUIT_OPEN": rep.PAUSE, "INTERRUPTED": rep.PAUSE}


def _scope_status(con, ids: list[str]) -> tuple[dict, list[dict], int]:
    counts, problems, verified = Counter(), [], 0
    tree = _window_tree(con)
    for wid in ids:
        for x in _tree_leaves(tree, wid):
            counts[x["status"]] += 1
            if x["status"] in FAILED_STATES:
                problems.append({"window_id": x["window_id"], "planned_window_id": wid, "status": x["status"],
                                 "category": x["last_error_category"],
                                 "detail": (x["last_error_detail"] or x["status_reason"] or "")[:300]})
            if x["status"] == "VERIFIED_COMPLETE":
                verified += x["record_count"] or 0
    return dict(sorted(counts.items())), problems, verified


def build_run_report(checkpoint: Path, profile, cfg, *, phase: str, record: dict | None, run_id: int | None,
                     run_out: dict | None, scope: dict, usage_before: dict | None, now: datetime,
                     preflight: dict | None = None) -> dict:
    """The report of one data-phase invocation, reconciled with the durable ledger (read-only)."""
    cp = Path(checkpoint)
    run_out = run_out or {}
    with mp.ReadOnlyRegistry(cp) as reg:
        run = reg.con.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone() if run_id else None
        att = [dict(a) for a in reg.con.execute(
            "SELECT attempt_uid, kind, window_id, page, classification, record_count, http_status, body_bytes "
            "FROM attempts WHERE run_id=? ORDER BY attempt_id", (run_id,))] if run_id else []
        errs = dict(reg.con.execute("SELECT category, COUNT(*) FROM errors WHERE run_id=? GROUP BY category",
                                    (run_id,)).fetchall()) if run_id else {}
        counts, problems, verified = _scope_status(reg.con, scope["window_ids"])
        total = reg.con.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
    first_try = Counter((a["window_id"], a["page"]) for a in att if a["kind"] == "data")
    ok = (ac.OK, RECOVERED_PREFIX + ac.OK)
    usage = rep.authorization_usage(cp, record) if record else {}
    status = run["status"] if run is not None else (run_out.get("run_status") or "NOT_STARTED")
    cls = RUN_CLASS.get(status, rep.STOP)
    unresolved_geo = len(scope.get("excluded_unknown_geography", [])) + len(scope.get("excluded_unresolved_spellings", []))
    return {
        "report_type": "M3 data phase run report", "data_version": DATA_VERSION, "code_version": CODE_VERSION,
        "generated_utc": now.astimezone(timezone.utc).isoformat(), "execution": "LIVE_INDIA_WRIS_REQUESTS",
        "phase": phase, "run_id": run_id, "authorization_id": (record or {}).get("authorization_id"),
        "record_sha256": (record or {}).get("record_sha256"), "run_tag": run["command"] if run is not None else None,
        "geographic_scope": {"states": scope["states"], "triples": scope["triples"], "windows": scope["windows"],
                             "spec": scope["spec"]},
        "date_range": scope["date_range"], "scope_id": scope["scope_id"],
        "requests": {"planned_minimum": sum(v for k, v in counts.items() if k in PENDING_STATES),
                     "authorized_for_invocation": run_out.get("decision_max_sendable"),
                     "executed_this_run": len(att),
                     "data_attempts": sum(1 for a in att if a["kind"] == "data"),
                     "retry_attempts": sum(n - 1 for n in first_try.values() if n > 1),
                     "uncertain_or_reserved": sum(1 for a in att if a["classification"] in ("UNCERTAIN", "RESERVED")),
                     "authorization": usage, "checkpoint_ledger_total": total,
                     "remaining_budget": usage.get("remaining"),
                     "used_before": (usage_before or {}).get("used")},
        "windows": {"status_counts": counts,
                    "completed": counts.get("VERIFIED_COMPLETE", 0) + counts.get("VERIFIED_EMPTY", 0),
                    "failed": counts.get("FAILED", 0) + counts.get("BLOCKED", 0),
                    "review_required": counts.get("REVIEW_REQUIRED", 0),
                    "pending": sum(counts.get(s, 0) for s in PENDING_STATES),
                    "needing_operator": problems[:200]},
        "source_errors": errs,
        "observations": {"retrieved_this_run": sum((a["record_count"] or 0) for a in att if a["classification"] in ok),
                         "verified_in_scope": verified,
                         "note": "retrieved = records in OK responses of this run; verified = records of "
                                 "VERIFIED_COMPLETE windows in scope (M2 Revision 7 evidence contract)"},
        "unresolved_geographic_coverage": {"count": unresolved_geo,
                                           "excluded_unknown_geography": scope.get("excluded_unknown_geography", [])[:100],
                                           "excluded_unresolved_spellings": scope.get("excluded_unresolved_spellings", [])[:100]},
        "storage": storage_usage(profile), "preflight": preflight,
        "stop_reason": {"run_status": status, "note": (run["notes"] if run is not None else run_out.get("note"))},
        "outcome": {"class": cls, "run_status": status},
        "evidence": {"checkpoint": str(cp), "checkpoint_sha256_after": mp.file_sha256(cp), "raw_dir": str(profile.raw_dir),
                     "attempt_uids_this_run": [a["attempt_uid"] for a in att][:500]},
        "nationwide_claim": "NONE (a run report never claims nationwide coverage)",
    }


def render_md(r: dict) -> str:
    q, w = r["requests"], r["windows"]
    lines = [f"# M3 phase {r['phase']} run {r['run_id']} ({r['authorization_id']})", "",
             f"- Execution: {r['execution']}; outcome: **{r['outcome']['class']}** ({r['outcome']['run_status']})",
             f"- Scope `{r['scope_id'][:16]}…`: {r['geographic_scope']['windows']} windows, "
             f"{r['geographic_scope']['triples']} state/district/agency requests, {len(r['geographic_scope']['states'])} "
             f"states, {r['date_range'][0]}..{r['date_range'][1]}",
             f"- Requests: {q['executed_this_run']} sent this run ({q['retry_attempts']} retries, "
             f"{q['uncertain_or_reserved']} uncertain); remaining authorization budget {q['remaining_budget']}",
             f"- Windows: {w['completed']} verified, {w['pending']} pending, {w['failed']} failed, "
             f"{w['review_required']} review required",
             f"- Observations: {r['observations']['retrieved_this_run']} retrieved this run, "
             f"{r['observations']['verified_in_scope']} verified in scope",
             f"- Source errors this run: {r['source_errors'] or 'none'}",
             f"- Unresolved geographic coverage (not in scope): {r['unresolved_geographic_coverage']['count']}",
             f"- Storage: {r['storage']}",
             f"- Stop reason: {r['stop_reason']}",
             f"- Nationwide claim: {r['nationwide_claim']}"]
    return "\n".join(lines)


def write_run_report(report: dict, out_dir: Path, project_cfg: dict,
                     project_root: Path = m3_paths.PROJECT_ROOT) -> list[Path]:
    """``<stem>.json`` and ``<stem>.md`` (stem as for discovery reports). Never overwrites."""
    stem = rep.report_stem(report["phase"], report["authorization_id"], report["run_id"] or 0)
    out_dir = Path(out_dir)
    if (out_dir / f"{stem}.json").exists():
        stem += "_regenerated_" + report["generated_utc"].replace(":", "").replace("-", "").split(".")[0].replace("+", "")
    written = []
    for name, text in ((f"{stem}.json", json.dumps(report, indent=1, sort_keys=True, default=str) + "\n"),
                       (f"{stem}.md", render_md(report) + "\n")):
        target = m3_paths.guard_m3_write(out_dir / name, project_cfg, project_root)
        if target.exists():
            raise FileExistsError(f"refusing to overwrite {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".partial")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, target)
        written.append(target)
    return written


# ----------------------------------------------------------------------------- coverage audit
def coverage_audit(checkpoint: Path, cfg, raw_dir: Path | None = None, read_archive: bool = False) -> dict:
    """Geographic, temporal, mode and failure coverage of a checkpoint, with the claim it supports. Read-only.

    Coverage is reported as achieved from evidence; unknown, undiscovered and unresolved parts are listed.
    The only claims are ``NO_NATIONWIDE_CLAIM`` and ``COMPLETE_FOR_DISCOVERED_SOURCE_REGISTRY_ONLY``:
    a nationwide claim would need the reference list of states/UTs to be fully matched, which no source
    state list has shown (see ``reference_coverage``).
    """
    with mp.ReadOnlyRegistry(Path(checkpoint)) as reg:
        tasks = md.task_records(reg, cfg.dataset_code, int(cfg.collection["empty_confirm_attempts"]))
        states = [(r[0], r[1]) for r in reg.con.execute(
            "SELECT state_code, state_name_source FROM geo_states WHERE registry_source=? ORDER BY state_code",
            (geo.SRC_MASTER,))]
        wins = [dict(r) for r in reg.con.execute(
            "SELECT window_id, parent_window_id, state_name, district_name, agency_name, start_date, end_exclusive, "
            "status, record_count, last_error_category, last_error_detail FROM windows")]
        modes = mp.observed_modes(reg, raw_dir) if read_archive and raw_dir is not None else {}
    disc = md.summary(tasks)
    by_kind = defaultdict(Counter)
    for t in tasks:
        by_kind[t["kind"]][t["outcome"]] += 1
    geo_state: dict[str, dict] = {}
    for t in tasks:
        sn = t["context"]["state_name"]
        if t["kind"] == mp.KIND_DISTRICTS:
            geo_state.setdefault(sn, {"state_code": t["context"]["state_code"], "district_list": t["outcome"],
                                      "agency_lists": Counter()})
        elif t["kind"] == mp.KIND_AGENCIES:
            geo_state.setdefault(sn, {"state_code": t["context"]["state_code"], "district_list": None,
                                      "agency_lists": Counter()})["agency_lists"][t["outcome"]] += 1
    leaves = [w for w in wins if w["status"] != "SPLIT"]
    temporal: dict[tuple, dict] = {}
    for w in leaves:
        k = (w["state_name"], w["district_name"], w["agency_name"])
        t = temporal.setdefault(k, {"state": k[0], "district": k[1], "agency": k[2], "windows": Counter(),
                                    "first_verified": None, "last_verified": None, "records_verified": 0})
        t["windows"][w["status"]] += 1
        if w["status"] in ("VERIFIED_COMPLETE", "VERIFIED_EMPTY"):
            t["first_verified"] = min(filter(None, [t["first_verified"], w["start_date"]]))
            t["last_verified"] = max(filter(None, [t["last_verified"], w["end_exclusive"]]))
            if w["status"] == "VERIFIED_COMPLETE":
                t["records_verified"] += w["record_count"] or 0
    by_state = defaultdict(Counter)
    by_year = defaultdict(Counter)
    for w in leaves:
        by_state[w["state_name"]][w["status"]] += 1
        by_year[w["start_date"][:4]][w["status"]] += 1
    mode_by_state = defaultdict(Counter)
    for w in wins:
        for m, n in (modes.get(w["window_id"], {}).get("modes") or {}).items():
            mode_by_state[w["state_name"]][m] += n
    failed = [{"window_id": w["window_id"], "request": f"{w['state_name']}|{w['district_name']}|{w['agency_name']}",
               "dates": [w["start_date"], w["end_exclusive"]], "status": w["status"],
               "category": w["last_error_category"], "detail": (w["last_error_detail"] or "")[:300]}
              for w in leaves if w["status"] in FAILED_STATES]
    pending = sum(1 for w in leaves if w["status"] in PENDING_STATES)
    ref = mp.reference_coverage(states)
    discovery_open = [t["task_id"] for t in tasks if t["outcome"] not in md.DONE_OUTCOMES]
    complete = (bool(states) and not discovery_open and not failed and not pending and bool(leaves)
                and not ref.get("unresolved_reference"))
    claim = "COMPLETE_FOR_DISCOVERED_SOURCE_REGISTRY_ONLY" if complete else NO_NATIONWIDE_CLAIM
    reasons = []
    if not states:
        reasons.append("no verified state list")
    if discovery_open:
        reasons.append(f"{len(discovery_open)} discovery task(s) not verified or confirmed empty")
    if failed:
        reasons.append(f"{len(failed)} window(s) failed or under review")
    if pending:
        reasons.append(f"{pending} window(s) not yet collected")
    if ref.get("unresolved_reference"):
        reasons.append(f"{len(ref['unresolved_reference'])} reference state/UT name(s) not matched in the source list")
    return {"data_version": DATA_VERSION, "checkpoint": str(checkpoint), "claim": claim, "claim_reasons": reasons,
            "discovery": {**disc, "by_kind_and_outcome": {k: dict(v) for k, v in sorted(by_kind.items())}},
            "reference_coverage": ref,
            "geographic": {s: {"state_code": v["state_code"], "district_list": v["district_list"],
                               "agency_lists": dict(v["agency_lists"]), "windows": dict(by_state.get(s, {}))}
                           for s, v in sorted(geo_state.items())},
            "temporal_by_year": {y: dict(c) for y, c in sorted(by_year.items())},
            "temporal_by_request": [{**t, "windows": dict(t["windows"])} for _k, t in sorted(temporal.items())],
            "acquisition_modes_by_state": ({s: dict(c) for s, c in sorted(mode_by_state.items())} if read_archive
                                           else "NOT_READ (use --read-archive)"),
            "failed_and_unresolved_windows": failed, "pending_windows": pending,
            "discovery_needing_review": disc["needs_review"]}


def dataset_metadata(cfg) -> dict:
    """What the exported observation tables are and how values relate to the source (no transformation)."""
    return {"source": cfg.source["name"], "dataset_code": cfg.dataset_code, "endpoint": cfg.source["data_endpoint"],
            "method": cfg.source["data_method"], "code_version": CODE_VERSION, "data_version": DATA_VERSION,
            "values": "dataValue preserved as source text (value_text) and exact decimal (value_numeric); never "
                      "converted, filled or interpolated",
            "units": "as supplied per record (unit column); never assumed",
            "timestamps": "dataTime preserved verbatim; tagged IST_ASSUMED (the source sends naive strings)",
            "acquisition_mode": "dataAcquisitionMode as supplied; manual and telemetric records are exported to "
                                "separate tables (observations_manual / observations_telemetric / "
                                "observations_unclassified); no request parameter selects a mode",
            "station_identity": "stationCode as supplied; records without one stay unresolved, never invented",
            "provenance": "every row carries source_window_id, source_page, source_attempt_uid, source_body_sha256"}
