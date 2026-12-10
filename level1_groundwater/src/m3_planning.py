"""M3 offline planning for nationwide groundwater collection. Read-only; no network.

This module prepares M3 without starting it. From evidence already in a checkpoint (and, optionally,
its raw archive) it derives:

- the **discovery tasks**: the state list, one district list per state code and one agency list per
  source district ID, each with a durable task ID and a status derived from the request ledger, plus
  the resumable **discovery work queue** for a budget phase and a **registry drift** check against the
  archived discovery responses;
- the **collection manifest**: exactly the windows ``collect_groundwater.py plan`` would register for
  the verified registry (same verified-alias skip and same reduction against already planned days, so
  the same window IDs), with resume eligibility and the existing windows that already cover the range;
- the **coverage matrix**: states, districts, request triples and triple-months, each with an explicit
  coverage class, and the guard that refuses any nationwide completeness claim;
- **request and storage estimates**, the phased **budget proposal**, the **budget ledger status**, the
  fail-closed **live budget preflight**, the **disk preflight**, the **job-scope overlap check** and the
  **late-arrival revisit schedule**.

Safety properties (tested in group Q):
- nothing here sends a request: the module imports no transport and no client;
- checkpoints are opened with SQLite ``mode=ro&immutable=1`` (no lock, no journal, no write), and only
  when no collector holds the checkpoint's writer lock (an immutable read of a file being written
  could see a torn state);
- nothing here writes a file; the CLI (``level1_groundwater/plan_m3.py``) writes only its own report
  files, outside ``data/``, and checks the checkpoint digest before and after;
- an unverified geography never becomes a planned window: districts whose agency list is not verified
  stay UNKNOWN, padded spellings stay UNRESOLVED_SPELLING, legacy rows stay LEGACY_UNVERIFIED.

Mode (manual / telemetric) is **not** a request dimension: the data API has no mode parameter and
returns every acquisition mode of the requested (state, district, agency, dates). Mode is observed per
record (``dataAcquisitionMode``) and reported by the audit, never planned as separate requests.

Self-audit revision (2026-12-02): status words aligned with the collector (VERIFIED_EMPTY,
REVIEW_REQUIRED, BLOCKED), NOT_CHECKED and UNAVAILABLE added; manifest reproduces ``cmd_plan``'s
alias skip and overlap reduction; writer-lock refusal; archived-body and distinct-file rules for
discovery evidence; registry drift; preflights; scope overlap; discovery queue; district rollup.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import sqlite3
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterable

from . import api_contract as ac
from . import geography as geo
from .checkpoint import RECOVERED_PREFIX, RESERVED, RUNNABLE, TERMINAL_OK, UNCERTAIN, Window
from .request_planner import (PROJECT_START, AliasMap, Pair, apply_verified_aliases, make_window, month_windows,
                              plan)

PLANNING_VERSION = "level1_groundwater m3-planning 0.3.0 (offline pre-collection development)"

KIND_STATES, KIND_DISTRICTS, KIND_AGENCIES = "master_states", "master_districts", "master_agencies"
TASK_ORDER = {KIND_STATES: 0, KIND_DISTRICTS: 1, KIND_AGENCIES: 2}

# Discovery task statuses
D_VERIFIED = "VERIFIED"                        # an archived OK response; its rows are in the registry
D_EMPTY_CONFIRMED = "SOURCE_EMPTY_CONFIRMED"   # >= empty_confirm EMPTY attempts with distinct archived files, no OK
D_EMPTY_UNCONFIRMED = "SOURCE_EMPTY_UNCONFIRMED"   # fewer independent no-data responses: not yet confirmed
D_CONFLICT = "CONFLICTING_RESPONSES"           # OK and EMPTY both seen: REVIEW_REQUIRED
D_INCONSISTENT = "INCONSISTENT"                # OK without an archived body, or with records but no registry rows
D_UNCERTAIN = "UNCERTAIN"                      # reserved / uncertain attempt: outcome unknown, stays charged
D_FAILED = "FAILED"                            # only error outcomes so far: recoverable in a later phase
D_UNCHECKED = "NOT_CHECKED"                    # never requested
D_DONE = (D_VERIFIED, D_EMPTY_CONFIRMED)       # discovery facts the plan may rely on
D_REVIEW = (D_CONFLICT, D_INCONSISTENT)        # never re-requested automatically

# Coverage classes. Window classes use the collector's own status words.
C_COLLECTED = "COLLECTED"                      # VERIFIED_COMPLETE window
C_EMPTY = "VERIFIED_EMPTY"                     # VERIFIED_EMPTY window (independently confirmed no-data)
C_PENDING = "PENDING"                          # PENDING / RETRY_PENDING / PARTIAL / IN_PROGRESS
C_FAILED = "FAILED"
C_REVIEW = "REVIEW_REQUIRED"
C_BLOCKED = "BLOCKED"
C_NOT_PLANNED = "NOT_PLANNED"                  # verified triple, but no window covers the day
C_CONFLICT = "CONFLICT"                        # overlapping verified windows disagree (data vs empty)
C_UNRESOLVED = "UNRESOLVED_SPELLING"           # source spelling cannot be requested exactly
C_UNKNOWN = "UNKNOWN"                          # geography not (fully) discovered: nothing can be planned
C_UNAVAILABLE = "UNAVAILABLE"                  # the source lists nothing to request (confirmed empty list)
C_NOT_CHECKED = D_UNCHECKED                    # a discovery request never made
WINDOW_CLASS = {"VERIFIED_COMPLETE": C_COLLECTED, "VERIFIED_EMPTY": C_EMPTY, "PENDING": C_PENDING,
                "RETRY_PENDING": C_PENDING, "PARTIAL": C_PENDING, "IN_PROGRESS": C_PENDING, "FAILED": C_FAILED,
                "REVIEW_REQUIRED": C_REVIEW, "BLOCKED": C_BLOCKED}
DAY_PRIORITY = (C_COLLECTED, C_EMPTY, C_REVIEW, C_BLOCKED, C_FAILED, C_PENDING)
COVERAGE_CLASSES = [C_COLLECTED, C_EMPTY, C_PENDING, C_FAILED, C_REVIEW, C_BLOCKED, C_NOT_PLANNED, C_CONFLICT,
                    C_UNRESOLVED, C_UNKNOWN, C_UNAVAILABLE, C_NOT_CHECKED]

# Manifest resume eligibility
E_PLAN = "PLAN_REQUIRED"                 # not registered yet: `plan` must register it before collection
E_RESUME = "RESUME_ELIGIBLE"             # PENDING / RETRY_PENDING / PARTIAL: the collector will run it
E_RECOVER = "STARTUP_RECOVERY"           # IN_PROGRESS: resolved by recovery before any request
E_DONE = "DONE_VERIFIED"                 # VERIFIED_COMPLETE / VERIFIED_EMPTY (subject to revisit)
E_SPLIT = "DONE_BY_CHILDREN"             # SPLIT: its children carry the work
E_OPERATOR = "OPERATOR_REQUIRED"         # FAILED / REVIEW_REQUIRED / BLOCKED: never re-run silently

END_POLICIES = ("LAST_COMPLETE_MONTH", "YESTERDAY", "TODAY")
MODE_SCOPE = ("ALL_MODES_IN_RESPONSE (the data API has no acquisition-mode parameter; manual and telemetric "
              "records are separated per record by dataAcquisitionMode during export)")
NO_CLAIM = "NO_NATIONWIDE_CLAIM"
SAMPLE_PROFILE = "sample"
# Observed in the M2 sample: 6,944,363 archive bytes (bodies + sidecars, 30 attempts) for 13,444 records.
SAMPLE_ARCHIVE_BYTES_PER_RECORD = 6_944_363 / 13_444


class PlanningError(RuntimeError):
    pass


# ----------------------------------------------------------------------------- read-only access
def writer_active(db_path: Path) -> bool:
    """True when a collector holds the checkpoint's OS writer lock (``<checkpoint>.lock``).

    The probe takes and immediately releases a non-blocking lock on byte 0 of the lock file, opened
    read-only; it never creates, truncates or writes the file.
    """
    lock = Path(str(db_path) + ".lock")
    if not lock.exists():
        return False
    with open(lock, "rb") as fh:
        if sys.platform == "win32":
            import msvcrt
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBRLCK, 1)
            except OSError:
                return True
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            return False
        import fcntl  # pragma: no cover - POSIX path
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            return True
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        return False


class ReadOnlyRegistry:
    """An immutable, read-only view of a checkpoint (``.con`` like ``Checkpoint`` for the geography helpers).

    ``immutable=1`` tells SQLite the file cannot change: it takes no lock, reads no journal and never
    creates ``-journal``, ``-wal`` or ``.lock`` files. That is only true while no collector writes the
    file, so the view is refused while the checkpoint's writer lock is held.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        if not self.path.is_file():
            raise PlanningError(f"checkpoint does not exist: {self.path}")
        if writer_active(self.path):
            raise PlanningError(f"a collector holds the writer lock of {self.path}; plan when it has finished")
        self.con = sqlite3.connect(f"file:{self.path.resolve().as_posix()}?mode=ro&immutable=1", uri=True)
        self.con.row_factory = sqlite3.Row
        try:
            tables = {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        except sqlite3.Error as exc:            # corrupt or not SQLite: close the handle, refuse (never repair)
            self.con.close()
            raise PlanningError(f"not a readable SQLite checkpoint ({type(exc).__name__}: {exc}): {self.path}") from exc
        missing = {"meta", "geo_states", "geo_districts", "geo_agencies", "windows", "pages", "attempts"} - tables
        if missing:
            self.con.close()
            raise PlanningError(f"not a groundwater checkpoint (missing tables {sorted(missing)}): {self.path}")

    def meta(self, key: str) -> str | None:
        row = self.con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return None if row is None else row[0]

    def close(self) -> None:
        self.con.close()

    def __enter__(self) -> "ReadOnlyRegistry":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def task_id(kind: str, payload: dict) -> str:
    """Durable discovery-task identity: the endpoint kind and its exact request payload."""
    return hashlib.sha256(f"discovery|{kind}|{canonical_json(payload)}".encode("utf-8")).hexdigest()[:24]


def _same_file(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


# ----------------------------------------------------------------------------- date policy
def planning_end(today: date, policy: str = "LAST_COMPLETE_MONTH") -> date:
    """Last day the bulk plan covers.

    LAST_COMPLETE_MONTH (default for M3 bulk collection): the last day of the previous calendar month,
    so no bulk window is open-ended; the current month is collected by revisit rounds. YESTERDAY: the
    last complete day. TODAY: the M2 behaviour (an open-ended current-month window).
    """
    if policy == "LAST_COMPLETE_MONTH":
        return date(today.year, today.month, 1) - timedelta(days=1)
    if policy == "YESTERDAY":
        return today - timedelta(days=1)
    if policy == "TODAY":
        return today
    raise PlanningError(f"unknown end policy {policy!r}; use one of {END_POLICIES}")


# ----------------------------------------------------------------------------- discovery tasks
def _ledger_index(con) -> dict[tuple[str, str], list[sqlite3.Row]]:
    idx: dict[tuple[str, str], list] = defaultdict(list)
    for a in con.execute("SELECT attempt_id, attempt_uid, kind, json_body, classification, record_count, "
                         "requested_utc, body_rel, body_sha256 FROM attempts WHERE kind IN (?,?,?) ORDER BY attempt_id",
                         (KIND_STATES, KIND_DISTRICTS, KIND_AGENCIES)):
        try:
            body = json.loads(a["json_body"]) if a["json_body"] else {}
        except ValueError:
            body = {"_unparseable": a["json_body"]}
        idx[(a["kind"], canonical_json(body))].append(a)
    return idx


def _task_status(attempts: list, registry_rows: int, empty_confirm: int) -> tuple[str, dict]:
    """Status of one discovery task from its ledger rows (structural; ``verify`` checks the files)."""
    get = lambda a, k: a[k] if k in a.keys() else None  # noqa: E731  (sqlite3.Row or dict)
    classes = [a["classification"][len(RECOVERED_PREFIX):] if a["classification"].startswith(RECOVERED_PREFIX)
               else a["classification"] for a in attempts]
    ok = [a for a, c in zip(attempts, classes) if c == ac.OK]
    empty = [a for a, c in zip(attempts, classes) if c == ac.EMPTY]
    info = {"attempts": len(attempts), "classifications": dict(Counter(classes)),
            "evidence_attempt_uid": None, "evidence_body_rel": None, "response_record_count": None}
    if ok:
        last = ok[-1]
        info.update(evidence_attempt_uid=last["attempt_uid"], evidence_body_rel=get(last, "body_rel"),
                    response_record_count=last["record_count"])
        if empty:
            return D_CONFLICT, info
        if not get(last, "body_rel") and "body_rel" in last.keys():
            info["note"] = "OK attempt without an archived body"
            return D_INCONSISTENT, info
        if (last["record_count"] or 0) > 0 and registry_rows == 0:
            info["note"] = "OK response with records but no registry rows"
            return D_INCONSISTENT, info
        return D_VERIFIED, info
    if empty:
        archived = [a for a in empty if get(a, "body_rel") or "body_rel" not in a.keys()]
        distinct = {get(a, "body_rel") or a["attempt_uid"] for a in archived}   # one archived file = one confirmation
        info["evidence_attempt_uid"] = empty[-1]["attempt_uid"]
        info["empty_attempt_uids"] = [a["attempt_uid"] for a in empty]
        info["independent_empty_confirmations"] = len(distinct)
        return (D_EMPTY_CONFIRMED if len(distinct) >= empty_confirm else D_EMPTY_UNCONFIRMED), info
    if any(c in (RESERVED, UNCERTAIN) for c in classes):
        return D_UNCERTAIN, info
    if attempts:
        return D_FAILED, info
    return D_UNCHECKED, info


def discovery_tasks(reg, dataset_code: str, empty_confirm: int = 2) -> list[dict]:
    """Every discovery task implied by the registry so far, with its ledger status.

    Tasks exist only for what has been discovered: district-list tasks for the state codes in the
    state list, agency-list tasks for the source district IDs in verified district lists (one task per
    ID, never per name; an ID listed under several states is one task with several scopes). Agency
    tasks of districts in states whose district list is not yet known cannot be enumerated: they are
    reported UNKNOWN by ``discovery_summary``, never invented.
    """
    con = reg.con
    ledger = _ledger_index(con)
    out: list[dict] = []
    by_id: dict[str, dict] = {}

    def add(kind, payload, scope, rows):
        tid = task_id(kind, payload)
        if tid in by_id:                                  # same payload: one request, several scopes
            by_id[tid].setdefault("other_scopes", []).append(scope)
            return
        attempts = ledger.get((kind, canonical_json(payload)), [])
        status, info = _task_status(attempts, rows, empty_confirm)
        t = {"task_id": tid, "kind": kind, **scope, "payload": payload, "status": status, "registry_rows": rows, **info}
        by_id[tid] = t
        out.append(t)

    n_states = con.execute("SELECT COUNT(*) FROM geo_states WHERE registry_source=?", (geo.SRC_MASTER,)).fetchone()[0]
    add(KIND_STATES, ac.master_payload_states(dataset_code), {"state_code": None, "state_name": None,
                                                              "district_id": None, "district_name": None}, n_states)
    for s in con.execute("SELECT state_code, state_name_source FROM geo_states WHERE registry_source=? "
                         "ORDER BY state_code", (geo.SRC_MASTER,)):
        rows = con.execute("SELECT COUNT(*) FROM geo_districts WHERE state_code=? AND registry_source=?",
                           (s["state_code"], geo.SRC_MASTER)).fetchone()[0]
        add(KIND_DISTRICTS, ac.master_payload_districts(dataset_code, s["state_code"]),
            {"state_code": s["state_code"], "state_name": s["state_name_source"], "district_id": None,
             "district_name": None}, rows)
    for d in con.execute("SELECT state_code, state_name_source, district_id, district_name_source FROM geo_districts "
                         "WHERE registry_source=? ORDER BY state_code, district_id", (geo.SRC_MASTER,)):
        rows = con.execute("SELECT COUNT(*) FROM geo_agencies WHERE district_id=? AND registry_source=?",
                           (d["district_id"], geo.SRC_MASTER)).fetchone()[0]
        add(KIND_AGENCIES, ac.master_payload_agencies(dataset_code, d["district_id"]),
            {"state_code": d["state_code"], "state_name": d["state_name_source"], "district_id": d["district_id"],
             "district_name": d["district_name_source"]}, rows)
    return out


def discovery_summary(tasks: list[dict]) -> dict:
    by = defaultdict(Counter)
    for t in tasks:
        by[t["kind"]][t["status"]] += 1
    states = [t for t in tasks if t["kind"] == KIND_DISTRICTS]
    undiscovered = [t for t in states if t["status"] not in D_DONE]
    return {"tasks_by_kind_and_status": {k: dict(v) for k, v in sorted(by.items())},
            "states_listed": len(states),
            "states_with_district_list_verified": sum(t["status"] == D_VERIFIED for t in states),
            "states_without_district_list": [f"{t['state_code']} {t['state_name']}" for t in undiscovered],
            "agency_list_tasks_known": sum(t["kind"] == KIND_AGENCIES for t in tasks),
            "agency_list_tasks_unknown": ("UNKNOWN: agency-list tasks for the districts of "
                                          f"{len(undiscovered)} state(s) cannot be enumerated until their district "
                                          "lists are discovered") if undiscovered else 0,
            "tasks_needing_review": [t["task_id"] for t in tasks if t["status"] in D_REVIEW],
            "next_tasks": [t["task_id"] for t in sorted(tasks, key=lambda t: (TASK_ORDER[t["kind"]], t["task_id"]))
                           if t["status"] not in D_DONE + D_REVIEW]}


def discovery_queue(tasks: list[dict], phase: str, cap: int) -> dict:
    """The deterministic, resumable work list of a discovery phase (what a phase driver would send).

    Recomputed from the ledger every time, so an interrupted phase resumes where it stopped: VERIFIED
    and SOURCE_EMPTY_CONFIRMED tasks are skipped, FAILED / UNCERTAIN / NOT_CHECKED tasks stay queued,
    one-response empty agency lists are queued for their independent confirmation, and CONFLICTING /
    INCONSISTENT tasks are never queued (operator review). Phase A always starts with one state-list
    refresh. Nothing beyond ``cap`` is queued; the rest is reported, never dropped.
    """
    if phase not in ("A", "B"):
        raise PlanningError("discovery phases are 'A' (state list + district lists) and 'B' (agency lists)")
    if not isinstance(cap, int) or isinstance(cap, bool) or cap < 0:
        raise PlanningError("cap must be a non-negative integer")
    order = lambda t: (t["state_code"] or "", t["district_id"] or "", t["task_id"])  # noqa: E731
    if phase == "A":
        st = [t for t in tasks if t["kind"] == KIND_STATES]
        todo = st + sorted((t for t in tasks if t["kind"] == KIND_DISTRICTS and t["status"] not in D_DONE + D_REVIEW),
                           key=order)
    else:
        todo = sorted((t for t in tasks if t["kind"] == KIND_AGENCIES and t["status"] not in D_DONE + D_REVIEW),
                      key=order)
    queue = [{"task_id": t["task_id"], "kind": t["kind"], "payload": t["payload"], "status": t["status"],
              "purpose": ("confirm empty agency list" if t["status"] == D_EMPTY_UNCONFIRMED else
                          "refresh state list" if t["kind"] == KIND_STATES else "discover")} for t in todo]
    return {"phase": phase, "cap": cap, "queue": queue[:cap], "deferred_by_cap": len(queue[cap:]),
            "excluded_for_review": [t["task_id"] for t in tasks if t["status"] in D_REVIEW
                                    and t["kind"] in ((KIND_STATES, KIND_DISTRICTS) if phase == "A" else (KIND_AGENCIES,))]}


def registry_drift(reg, raw_dir: Path | None) -> dict:
    """Compare the registry with the latest archived OK response of every discovery task.

    The registry inserts with ``INSERT OR IGNORE``: a later response that renames or drops an entry does
    not change rows already stored. Before a refreshed list is relied on, its latest archived response is
    re-read (checksum-verified) and compared. NOT_IN_LATEST_RESPONSE rows may have been renamed or
    removed at the source; MISSING_FROM_REGISTRY rows were served but not stored.
    """
    if raw_dir is None:
        return {"status": "NOT_CHECKED", "reason": "no raw archive folder known for this checkpoint", "tasks": []}
    con = reg.con
    ledger = _ledger_index(con)
    out = []
    for (kind, payload_json), attempts in sorted(ledger.items()):
        ok = [a for a in attempts if a["classification"].removeprefix(RECOVERED_PREFIX) == ac.OK and a["body_rel"]]
        if not ok:
            continue
        last = ok[-1]
        payload = json.loads(payload_json)
        path = Path(raw_dir) / last["body_rel"]
        entry = {"kind": kind, "payload": payload, "attempt_uid": last["attempt_uid"]}
        try:
            data = path.read_bytes()
        except OSError as exc:
            out.append({**entry, "status": "ARCHIVE_UNREADABLE", "detail": str(exc)})
            continue
        if hashlib.sha256(data).hexdigest() != last["body_sha256"]:
            out.append({**entry, "status": "ARCHIVE_CHECKSUM_MISMATCH"})
            continue
        records = ac.classify(200, data).records or []
        if kind == KIND_STATES:
            served = {(str(geo._get(r, "statecode", "stateCode", "state_code")),
                       str(geo._get(r, "state", "stateName", "statename"))) for r in records}
            stored = {(r[0], r[1]) for r in con.execute(
                "SELECT state_code, state_name_source FROM geo_states WHERE registry_source=?", (geo.SRC_MASTER,))}
        elif kind == KIND_DISTRICTS:
            served = {(str(geo._get(r, "district_id", "districtId", "districtcode")),
                       str(geo._get(r, "districtname", "districtName", "district"))) for r in records}
            stored = {(r[0], r[1]) for r in con.execute(
                "SELECT district_id, district_name_source FROM geo_districts WHERE state_code=? AND registry_source=?",
                (str(payload.get("statecode")), geo.SRC_MASTER))}
        else:
            served = {str(geo._get(r, "agencyname", "agencyName")) for r in records}
            stored = {r[0] for r in con.execute(
                "SELECT agency_name_source FROM geo_agencies WHERE district_id=? AND registry_source=?",
                (str(payload.get("district_id")), geo.SRC_MASTER))}
        missing, stale = sorted(served - stored, key=str), sorted(stored - served, key=str)
        out.append({**entry, "status": "CONSISTENT" if not missing and not stale else "DRIFT",
                    "missing_from_registry": [list(x) if isinstance(x, tuple) else x for x in missing],
                    "not_in_latest_response": [list(x) if isinstance(x, tuple) else x for x in stale]})
    drift = [t for t in out if t["status"] != "CONSISTENT"]
    return {"status": "CONSISTENT" if not drift else "DRIFT_OR_ARCHIVE_PROBLEM", "tasks_checked": len(out),
            "problems": drift}


# ----------------------------------------------------------------------------- registry triples
def _alias_map(cfg) -> AliasMap:
    return AliasMap(cfg.request_aliases if cfg.collection.get("casefold_pair_dedup", True) else [])


def request_triples(reg, aliases: AliasMap) -> dict:
    """Verified, sendable request triples after VERIFIED aliases, with the source district IDs each covers."""
    pairs = geo.pairs(reg)
    kept, dropped, groups = apply_verified_aliases(pairs, aliases)
    ids: dict[Pair, set] = defaultdict(set)
    for s, d, did, a, _vs in geo._agency_rows(reg, False):
        if geo.representable(s, d, a):
            ids[Pair(*aliases.request_key(s, d, a))].add(did)
    return {"triples": kept, "district_ids": {p: sorted(ids.get(p, ())) for p in kept},
            "alias_dropped": dropped, "unverified_variant_groups": groups,
            "unresolved": geo.unrepresentable_rows(reg)}


# ----------------------------------------------------------------------------- manifest
def eligibility(status: str | None) -> str:
    if status is None:
        return E_PLAN
    if status in RUNNABLE:
        return E_RESUME
    if status == "IN_PROGRESS":
        return E_RECOVER
    if status == "SPLIT":
        return E_SPLIT
    if status in TERMINAL_OK:
        return E_DONE
    return E_OPERATOR


def reduce_against_existing(reg, windows: list[Window], aliases: AliasMap, today: date) -> tuple[list[Window], list[str], list[str]]:
    """What ``cmd_plan`` would actually register for ``windows`` in this checkpoint.

    Mirrors ``collector.cmd_plan`` (verified-alias skip) and ``collector._without_overlap`` (days of a
    request already covered by a non-SPLIT window are removed; a new window is cut into the uncovered
    segments; an identical existing window is kept as is). Re-implemented here so the planning module
    imports no collector, client or transport; ``test_manifest_matches_cmd_plan_with_existing_windows``
    checks the two stay equal.
    """
    key = lambda s, d, a, ps: (*aliases.request_key(s, d, a), ps)  # noqa: E731
    rows = reg.con.execute("SELECT window_id, state_name, district_name, agency_name, page_size, start_date, "
                           "end_exclusive, status FROM windows").fetchall()
    same_request = {(*aliases.request_key(r["state_name"], r["district_name"], r["agency_name"]), r["start_date"],
                     r["end_exclusive"], r["page_size"]): r["window_id"] for r in rows}
    skipped, keep = [], []
    for w in windows:
        other = same_request.get((*aliases.request_key(w.state_name, w.district_name, w.agency_name), w.start_date,
                                  w.end_exclusive, w.page_size))
        (skipped.append(f"{w.window_id} (same request as {other} by verified alias)") if other and other != w.window_id
         else keep.append(w))
    covered: dict[tuple, list[tuple[date, date]]] = defaultdict(list)
    for r in rows:
        if r["status"] != "SPLIT":
            covered[key(r["state_name"], r["district_name"], r["agency_name"], r["page_size"])].append(
                (date.fromisoformat(r["start_date"]), date.fromisoformat(r["end_exclusive"])))
    existing_ids = {r["window_id"] for r in rows}
    out: list[Window] = []
    notes: list[str] = []
    for w in keep:
        if w.window_id in existing_ids:
            out.append(w)
            continue
        s, e = date.fromisoformat(w.start_date), date.fromisoformat(w.end_exclusive)
        segments = [(s, e)]
        for cs, ce in sorted(covered.get(key(w.state_name, w.district_name, w.agency_name, w.page_size), [])):
            nxt = []
            for a, b in segments:
                if ce <= a or cs >= b:
                    nxt.append((a, b))
                    continue
                if a < cs:
                    nxt.append((a, cs))
                if ce < b:
                    nxt.append((ce, b))
            segments = nxt
        if segments == [(s, e)]:
            out.append(w)
            continue
        notes.append(f"{w.state_name}|{w.district_name}|{w.agency_name} {w.api_startdate}..{w.api_enddate}: "
                     f"already planned days removed; new segment(s) "
                     f"{[(a.isoformat(), (b - timedelta(days=1)).isoformat()) for a, b in segments] or 'none'}")
        out += [make_window(w.dataset_code, w.state_name, w.district_name, w.agency_name, a, b, w.page_size, today)
                for a, b in segments]
    return out, skipped, notes


def request_id(cfg, state: str, district: str, agency: str, api_startdate: str, api_enddate: str, page_size: int,
               page: int = 0) -> str:
    """Deterministic identity of one data request (endpoint, method and exact parameters)."""
    params = ac.data_params(state, district, agency, api_startdate, api_enddate, page, page_size,
                            bool(cfg.collection.get("download_flag", False)))
    return hashlib.sha256(canonical_json({"method": cfg.source["data_method"], "endpoint": cfg.source["data_endpoint"],
                                          "params": params}).encode("utf-8")).hexdigest()[:24]


def observed_modes(reg, raw_dir: Path | None) -> dict[str, dict]:
    """Acquisition modes observed per window in its VALID archived pages (checksum-verified). Read-only."""
    if raw_dir is None:
        return {}
    out: dict[str, Counter] = defaultdict(Counter)
    bad: Counter = Counter()
    for p in reg.con.execute("SELECT window_id, body_rel, body_sha256 FROM pages WHERE validation_status='VALID' "
                             "AND body_rel IS NOT NULL ORDER BY window_id, page"):
        try:
            data = (Path(raw_dir) / p["body_rel"]).read_bytes()
        except OSError:
            bad[p["window_id"]] += 1
            continue
        if hashlib.sha256(data).hexdigest() != p["body_sha256"]:
            bad[p["window_id"]] += 1
            continue
        modes = out[p["window_id"]]                     # a read page with no record still counts as observed
        for r in ac.classify(200, data).records or []:
            modes[str(r.get("dataAcquisitionMode"))] += 1
    result = {w: {"modes": dict(sorted(c.items())), "unreadable_pages": bad.get(w, 0)} for w, c in out.items()}
    for w, n in bad.items():
        result.setdefault(w, {"modes": {}, "unreadable_pages": n})
    return result


def build_manifest(reg, cfg, today: date, start: date | None = None, end: date | None = None,
                   end_policy: str = "LAST_COMPLETE_MONTH", revisit_round: str = "R00",
                   authorization_id: str | None = None, raw_dir: Path | None = None) -> dict:
    """The collection manifest for the verified registry: window rows plus everything left out and why.

    Deterministic for a given checkpoint, configuration, ``today`` and arguments (no clock, no random
    order). Rows describe planned or existing windows only; a row never claims a request that the ledger
    does not hold (``attempt_uids``, ``archived_provenance`` and ``valid_page_receipts`` come from the
    checkpoint, and an unregistered window has none).
    """
    col = cfg.collection
    s = start or date.fromisoformat(col["start_date"])
    if s < PROJECT_START:
        raise PlanningError(f"start {s} precedes the project start {PROJECT_START}")
    e = min(end or planning_end(today, end_policy), today)
    if e < s:
        raise PlanningError(f"end {e} precedes start {s}")
    aliases = _alias_map(cfg)
    tri = request_triples(reg, aliases)
    generated = plan(tri["triples"], cfg.dataset_code, s, e, int(col["window_months"]), int(col["page_size"]), today)
    windows, skipped, overlap = reduce_against_existing(reg, generated, aliases, today)
    existing = {r["window_id"]: dict(r) for r in reg.con.execute(
        "SELECT window_id, dataset_code, state_name, district_name, agency_name, start_date, end_exclusive, "
        "api_startdate, api_enddate, page_size, open_ended, status, record_count, completed_utc, parent_window_id "
        "FROM windows")}
    receipts = Counter(r[0] for r in reg.con.execute("SELECT window_id FROM pages WHERE validation_status='VALID'"))
    attempt_uids: dict[str, list[str]] = defaultdict(list)
    for r in reg.con.execute("SELECT window_id, attempt_uid FROM attempts WHERE kind='data' ORDER BY attempt_id"):
        attempt_uids[r[0]].append(r[1])
    provenance: dict[str, list[dict]] = defaultdict(list)
    advertised: dict[str, int] = {}
    for r in reg.con.execute("SELECT window_id, page, attempt_uid, body_sha256, pagination_meta_json FROM pages "
                             "WHERE validation_status='VALID' ORDER BY window_id, page"):
        provenance[r[0]].append({"page": r[1], "attempt_uid": r[2], "body_sha256": r[3]})
        try:
            meta = json.loads(r[4] or "{}")
        except ValueError:
            meta = {}
        if r[1] == 0 and isinstance(meta, dict) and isinstance(meta.get("totalPages"), int):
            advertised[r[0]] = meta["totalPages"]
    names_by_id = {r[0]: {"state_code": r[1], "district_name_source": r[2]} for r in reg.con.execute(
        "SELECT district_id, state_code, district_name_source FROM geo_districts WHERE registry_source=?",
        (geo.SRC_MASTER,))}
    modes = observed_modes(reg, raw_dir)
    ids_by_key = {aliases.request_key(p.state, p.district, p.agency): tri["district_ids"][p] for p in tri["triples"]}
    end_ex = (e + timedelta(days=1)).isoformat()
    max_pages, confirm = int(col["max_pages_per_window"]), int(col["empty_confirm_attempts"])

    def row(wid, origin, ds, st, di, ag, sd, ee, a_s, a_e, ps, oe):
        ex = existing.get(wid)
        status = ex["status"] if ex else None
        elig = eligibility(status)
        dids = ids_by_key[aliases.request_key(st, di, ag)]
        m = modes.get(wid)
        return {"manifest_id": wid, "request_id": request_id(cfg, st, di, ag, a_s, a_e, ps), "origin": origin,
                "revisit_round": revisit_round, "dataset_code": ds, "state": st, "district": di, "agency": ag,
                "state_codes": sorted({names_by_id[d]["state_code"] for d in dids if d in names_by_id}),
                "source_district_ids": dids,
                "district_source_names": {d: names_by_id[d]["district_name_source"] for d in dids if d in names_by_id},
                "mode_scope": "ALL",
                "acquisition_modes_observed": None if m is None else m["modes"],
                "acquisition_mode_basis": ("NOT_COLLECTED" if not receipts.get(wid) else
                                           "ARCHIVE_NOT_READ" if raw_dir is None else
                                           "OBSERVED_IN_VALID_ARCHIVED_PAGES"),
                "start_date": sd, "end_exclusive": ee, "api_startdate": a_s, "api_enddate": a_e, "page_size": ps,
                "open_ended": oe, "extends_beyond_range": sd < s.isoformat() or ee > end_ex,
                "page_requirement": {"advertised_total_pages": advertised.get(wid), "valid_pages": receipts.get(wid, 0),
                                     "minimum_requests": 1, "empty_window_requests": confirm,
                                     "ceiling_without_split": max_pages,
                                     "basis": ("ADVERTISED_BY_SOURCE" if wid in advertised else
                                               "NOT_ADVERTISED: pages are known only by fetching to the last page")},
                "checkpoint_status": status or "NOT_REGISTERED", "eligibility": elig,
                "recovery_eligible": elig in (E_RESUME, E_RECOVER),
                "unresolved_reasons": ([f"checkpoint status {status}: operator decision required"]
                                       if elig == E_OPERATOR else []),
                "valid_page_receipts": receipts.get(wid, 0), "data_attempts": len(attempt_uids.get(wid, [])),
                "attempt_uids": attempt_uids.get(wid, []), "archived_provenance": provenance.get(wid, []),
                "budget_reference": authorization_id or "NO_ACTIVE_AUTHORIZATION",
                "record_count": ex["record_count"] if ex else None}

    rows = [row(w.window_id, "PLAN", w.dataset_code, w.state_name, w.district_name, w.agency_name, w.start_date,
                w.end_exclusive, w.api_startdate, w.api_enddate, w.page_size, w.open_ended) for w in windows]
    planned_ids = {r["manifest_id"] for r in rows}
    # Existing (non-SPLIT) windows of the same requests that already cover part of the range. They are the
    # days `plan` leaves out, so they belong to the scope; keeping them makes the manifest (and scope_id)
    # the same before and after `plan` registers the new windows.
    # A window split by the collector after `plan` is still the planned window: the collector reaches its
    # children through the parent (with_descendants) and reports roll them up the same way, so descendants
    # of a planned window are not separate scope rows. Listing them made the scope_id change after every
    # split, and an authorization recorded before the split was refused (2026-12-03 May pilot refusal).
    def under_planned(wid: str) -> bool:
        seen, cur = set(), existing[wid]["parent_window_id"]
        while cur and cur not in seen:
            if cur in planned_ids:
                return True
            seen.add(cur)
            cur = existing[cur]["parent_window_id"] if cur in existing else None
        return False

    rows += [row(wid, "EXISTING", x["dataset_code"], x["state_name"], x["district_name"], x["agency_name"],
                 x["start_date"], x["end_exclusive"], x["api_startdate"], x["api_enddate"], x["page_size"],
                 x["open_ended"])
             for wid, x in existing.items()
             if wid not in planned_ids and x["status"] != "SPLIT" and not under_planned(wid) and x["page_size"] == int(col["page_size"])
             and x["dataset_code"] == cfg.dataset_code
             and aliases.request_key(x["state_name"], x["district_name"], x["agency_name"]) in ids_by_key
             and x["start_date"] < end_ex and x["end_exclusive"] > s.isoformat()]
    rows.sort(key=lambda r: (r["state"], r["district"], r["agency"], r["start_date"], r["end_exclusive"]))
    scope = hashlib.sha256("\n".join(sorted(r["manifest_id"] for r in rows)).encode()).hexdigest()
    tasks = discovery_tasks(reg, cfg.dataset_code, int(col["empty_confirm_attempts"]))
    excluded_unknown = [{"state": t["state_name"], "district": t["district_name"], "district_id": t["district_id"],
                         "agency_list_status": t["status"], "coverage": C_UNKNOWN,
                         "reason": "agency list not verified: no agency may be assumed, nothing is planned"}
                        for t in tasks if t["kind"] == KIND_AGENCIES and t["status"] not in D_DONE]
    unavailable = [{"state": t["state_name"], "district": t["district_name"], "district_id": t["district_id"],
                    "coverage": C_UNAVAILABLE, "reason": "agency list confirmed empty at the source"}
                   for t in tasks if t["kind"] == KIND_AGENCIES and t["status"] == D_EMPTY_CONFIRMED]
    return {"planning_version": PLANNING_VERSION, "dataset_code": cfg.dataset_code, "start": s.isoformat(),
            "end": e.isoformat(), "end_policy": end_policy if end is None else "EXPLICIT", "today": today.isoformat(),
            "revisit_round": revisit_round, "budget_reference": authorization_id or "NO_ACTIVE_AUTHORIZATION",
            "window_months": int(col["window_months"]), "page_size": int(col["page_size"]), "mode_scope": MODE_SCOPE,
            "scope_id": scope, "triples": len(tri["triples"]), "windows": len(rows),
            "windows_generated_before_reduction": len(generated),
            "windows_from_plan": len(planned_ids), "windows_existing_covering": len(rows) - len(planned_ids),
            "windows_to_register": sum(r["eligibility"] == E_PLAN for r in rows),
            "eligibility_counts": dict(Counter(r["eligibility"] for r in rows)),
            "origin_counts": dict(Counter(r["origin"] for r in rows)),
            "windows_skipped_verified_alias": skipped, "windows_overlap_adjusted": overlap,
            "verified_alias_dropped": [f"{d.state}|{d.district}|{d.agency} -> {k.state}|{k.district}|{k.agency}"
                                       for d, k in tri["alias_dropped"]],
            "unverified_variant_groups_kept": [["|".join((p.state, p.district, p.agency)) for p in g]
                                               for g in tri["unverified_variant_groups"]],
            "excluded_unresolved_spellings": [{**u, "coverage": C_UNRESOLVED} for u in tri["unresolved"]],
            "excluded_unknown_geography": excluded_unknown, "unavailable_geography": unavailable,
            "rows": rows}


# ----------------------------------------------------------------------------- job scope
def job_scope(manifest: dict, label: str) -> dict:
    """The scope record a batch writes before it starts: requests and half-open date ranges."""
    return {"label": label, "scope_id": manifest["scope_id"],
            "requests": [[r["state"], r["district"], r["agency"], r["start_date"], r["end_exclusive"]]
                         for r in manifest["rows"]]}


def scope_conflicts(new: dict, active: Iterable[dict], aliases: AliasMap | None = None) -> list[dict]:
    """Overlaps between a new job scope and active/unfinished scopes (AGENTS.md: no overlapping downloads).

    Two requests overlap when their exact names (or names joined by a VERIFIED alias) are the same and
    their date ranges intersect, even across checkpoints. Case-only variants without a verified alias
    are different requests and do not conflict.
    """
    amap = aliases or AliasMap()
    index: dict[tuple, list] = defaultdict(list)
    for sc in active:
        for s, d, a, st, en in sc["requests"]:
            index[amap.request_key(s, d, a)].append((st, en, sc["label"]))
    out = []
    for s, d, a, st, en in new["requests"]:
        for ost, oen, label in index.get(amap.request_key(s, d, a), []):
            if st < oen and ost < en:
                out.append({"request": f"{s}|{d}|{a}", "new": [st, en], "active": [ost, oen], "active_scope": label})
    return out


# ----------------------------------------------------------------------------- estimates and budget
def estimate_requests(n_windows: int, cfg, scenarios: dict[str, dict] | None = None) -> dict:
    """Request counts for ``n_windows`` monthly windows. Scenario inputs are assumptions, not evidence.

    Every window costs at least one request; an empty window costs ``empty_confirm_attempts``; a
    window with data costs one request per page; the per-window ceiling is ``max_pages_per_window``
    (more pages trigger a split, whose extra cost is not bounded here). Retries come on top.
    """
    col, net = cfg.collection, cfg.network
    confirm, max_pages = int(col["empty_confirm_attempts"]), int(col["max_pages_per_window"])
    rps = float(net["requests_per_second"])
    scenarios = scenarios if scenarios is not None else {
        "all_single_page": {"share_empty": 0.0, "mean_pages_with_data": 1.0},
        "m2_sample_like": {"share_empty": 0.375, "mean_pages_with_data": 7.0},
    }
    out = {"windows": n_windows, "minimum_requests": n_windows, "ceiling_without_splits": n_windows * max(max_pages, confirm),
           "requests_per_second": rps, "scenarios": {}}
    for name, sc in scenarios.items():
        n = math.ceil(n_windows * (sc["share_empty"] * confirm + (1 - sc["share_empty"]) * sc["mean_pages_with_data"]))
        out["scenarios"][name] = {**sc, "requests": n, "hours_at_rate_limit": round(n / rps / 3600, 1)}
    return out


def storage_estimate(records: int, bytes_per_record: float = SAMPLE_ARCHIVE_BYTES_PER_RECORD,
                     safety_factor: float = 2.0) -> dict:
    """Archive bytes for ``records`` (bodies + sidecars). The default rate is the M2 sample's (one district)."""
    raw = math.ceil(records * bytes_per_record)
    return {"records": records, "bytes_per_record": round(bytes_per_record, 1), "estimated_bytes": raw,
            "required_with_safety_factor": math.ceil(raw * safety_factor), "safety_factor": safety_factor,
            "basis": "M2 sample average (assumption until measured nationally)"}


def disk_preflight(path: Path, required_bytes: int) -> dict:
    """Free space at ``path`` (its nearest existing parent) against ``required_bytes``. Read-only."""
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    usage = shutil.disk_usage(p)
    return {"path": str(path), "measured_at": str(p), "free_bytes": usage.free, "required_bytes": required_bytes,
            "ok": usage.free >= required_bytes}


def discovery_budget(tasks: list[dict], retry_ratio: float = 0.1, min_retry: int = 3,
                     empty_confirm_ratio: float = 0.2) -> dict:
    """Request caps for the bounded live-discovery phases (a proposal; nothing is authorized by it).

    Phase A: refresh the state list once, then every district list not yet verified.
    Phase B: every known agency list not yet verified or confirmed, plus an allowance for confirming
    documented empty agency lists. Its exact size is known only after phase A; it is recomputed then.
    Tasks needing review (CONFLICTING_RESPONSES, INCONSISTENT) are never counted as requests.
    """
    def allowance(n: int) -> int:
        return max(min_retry, math.ceil(n * retry_ratio)) if n else 0

    pend = lambda kind: [t for t in tasks if t["kind"] == kind and t["status"] not in D_DONE + D_REVIEW]  # noqa: E731
    dl = pend(KIND_DISTRICTS)
    ag = pend(KIND_AGENCIES)
    confirm_only = [t for t in ag if t["status"] == D_EMPTY_UNCONFIRMED]
    a_base = 1 + len(dl)
    b_new = len(ag) - len(confirm_only)
    b_base = b_new + len(confirm_only)
    b_confirm = min(b_new, math.ceil(b_new * empty_confirm_ratio))
    undiscovered = [t for t in tasks if t["kind"] == KIND_DISTRICTS and t["status"] not in D_DONE]
    return {
        "phase_A_district_lists": {"state_list_refresh": 1, "district_lists": len(dl), "base_requests": a_base,
                                   "retry_allowance": allowance(a_base), "cap": a_base + allowance(a_base)},
        "phase_B_agency_lists_known_now": {"agency_lists": b_new, "empty_list_confirmations_pending": len(confirm_only),
                                           "empty_confirmation_allowance": b_confirm,
                                           "retry_allowance": allowance(b_base + b_confirm),
                                           "cap": b_base + b_confirm + allowance(b_base + b_confirm),
                                           "complete": not undiscovered,
                                           "note": ("recompute after phase A: the agency lists of districts in "
                                                    f"{len(undiscovered)} state(s) are not yet enumerable")
                                           if undiscovered else "all agency-list tasks are enumerable"},
        "tasks_needing_review_not_counted": [t["task_id"] for t in tasks if t["status"] in D_REVIEW],
    }


def phase_a_requirement(source_state_codes: Iterable[str], verified_district_codes: Iterable[str] = (),
                        retry_ratio: float = 0.1, min_retry: int = 3) -> dict:
    """Phase A size for one checkpoint: 1 state list + every district list not verified *in that checkpoint*.

    A new M3 checkpoint holds no district list yet, so every listed state code needs one; lists verified
    only in another checkpoint (the M2 sample) do not count, because the M3 registry must rest on
    evidence archived with the M3 ledger.
    """
    codes = sorted(set(source_state_codes))
    done = set(verified_district_codes)
    base = 1 + sum(1 for c in codes if c not in done)
    allowance = max(min_retry, math.ceil(base * retry_ratio))
    return {"state_list": 1, "district_lists": base - 1, "base_requests": base, "retry_allowance": allowance,
            "cap": base + allowance}


# Government of India: 28 states and 8 union territories (since 26 January 2020). Used only to report
# which of them the source's state list does not show; never to create, rename or alias requests.
INDIA_STATES = ("Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
                "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur",
                "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu",
                "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal")
INDIA_UTS = ("Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi",
             "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry")


def _norm_name(name: str) -> str:
    return " ".join(str(name).replace("&", " and ").casefold().split())


def reference_coverage(source_states: Iterable[tuple[str, str]]) -> dict:
    """Compare the source state list with the 36 states and UTs of India. A report, never a mapping.

    EXACT: same name ignoring case. NORMALISED: equal after '&' -> 'and' and whitespace folding (reported,
    because it is a spelling difference). Everything else is UNRESOLVED: a reference state/UT the source
    list does not show (or shows under a name not verified to be the same), and source entries with no
    reference match. Possible correspondences (one normalised name starting with the other) are listed as
    UNVERIFIED hints only.
    """
    src = sorted((str(c), str(n)) for c, n in source_states)
    ref = [(n, "STATE") for n in INDIA_STATES] + [(n, "UT") for n in INDIA_UTS]
    by_norm = defaultdict(list)
    for c, n in src:
        by_norm[_norm_name(n)].append((c, n))
    matched, used = [], set()
    for name, kind in ref:
        hit = [x for x in src if x[1].casefold() == name.casefold()]
        how = "EXACT"
        if not hit:
            hit, how = by_norm.get(_norm_name(name), []), "NORMALISED"
        if hit:
            for x in hit:
                used.add(x)
            matched.append({"reference": name, "type": kind, "source": [f"{c} {n}" for c, n in hit], "match": how})
    unresolved_ref = [{"reference": n, "type": k} for n, k in ref if n not in {m["reference"] for m in matched}]
    unmatched_src = [{"state_code": c, "source_name": n} for c, n in src if (c, n) not in used]
    hints = []
    for u in unresolved_ref:
        rn = _norm_name(u["reference"])
        for s_ in unmatched_src:
            sn = _norm_name(s_["source_name"])
            if rn.startswith(sn) or sn.startswith(rn):
                hints.append({"reference": u["reference"], "source": f"{s_['state_code']} {s_['source_name']}",
                              "status": "UNVERIFIED_POSSIBLE_CORRESPONDENCE"})
    return {"reference_total": len(ref), "source_listed": len(src), "matched_exact": sum(m["match"] == "EXACT" for m in matched),
            "matched_normalised": [m for m in matched if m["match"] == "NORMALISED"],
            "unresolved_reference": unresolved_ref, "unmatched_source_entries": unmatched_src,
            "unverified_hints": hints,
            "note": "the source list is authoritative for requests; this comparison only reports gaps"}


def _is_sample_checkpoint(path: Path, forbidden: Iterable[Path]) -> bool:
    if any(_same_file(path, f) for f in forbidden):
        return True
    if path.is_file():
        try:
            with ReadOnlyRegistry(path) as reg:
                return reg.meta("profile") == SAMPLE_PROFILE
        except PlanningError:
            return False
    return False


def budget_ledger_status(authorizations: Iterable[dict], forbidden_checkpoints: Iterable[Path] = ()) -> dict:
    """Authorized versus used live requests per M3 checkpoint, from the durable ledgers (read-only).

    Each authorization: ``{"phase", "checkpoint", "authorized_requests", "authorized_by", "date"}``.
    The used count is the checkpoint's attempt ledger (every reserved attempt counts, including
    discovery, retries and uncertain attempts). Refused: an authorization naming the M2 sample (by path
    or by the checkpoint's recorded profile), a malformed one, or a second one for the same phase and
    checkpoint (a phase is authorized once; a correction is a new phase ID).
    """
    forbidden = [Path(p) for p in forbidden_checkpoints]
    per_cp: dict[str, dict] = {}
    refused = []
    seen = set()
    for a in authorizations:
        p = Path(a.get("checkpoint", ""))
        n = a.get("authorized_requests")
        key = (os.path.normcase(os.path.abspath(p)), a.get("phase"))
        if _is_sample_checkpoint(p, forbidden):
            refused.append({**a, "refused": "the M2 sample checkpoint and budget are closed; never reused for M3"})
            continue
        if (not isinstance(n, int) or isinstance(n, bool) or n < 0 or not a.get("authorized_by")
                or not a.get("phase") or not a.get("checkpoint")):
            refused.append({**a, "refused": "authorization needs a phase, a checkpoint, a non-negative integer and "
                                            "who authorized it"})
            continue
        if key in seen:
            refused.append({**a, "refused": "phase already authorized for this checkpoint"})
            continue
        seen.add(key)
        entry = per_cp.setdefault(key[0], {"path": p, "authorized": 0, "phases": []})
        entry["authorized"] += n
        entry["phases"].append(a["phase"])
    out = []
    for k, v in sorted(per_cp.items()):
        used = 0
        if v["path"].is_file():
            with ReadOnlyRegistry(v["path"]) as reg:
                used = reg.con.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
        out.append({"checkpoint": str(v["path"]), "phases": v["phases"], "authorized": v["authorized"], "used": used,
                    "remaining": max(0, v["authorized"] - used), "over_budget": used > v["authorized"]})
    return {"checkpoints": out, "refused": refused,
            "requests_allowed_now": sum(c["remaining"] for c in out) if out else 0}


def live_budget_preflight(profile_name: str, profile_budget: int | None, max_requests: int | None,
                          checkpoint: Path, authorizations: Iterable[dict],
                          forbidden_checkpoints: Iterable[Path] = ()) -> dict:
    """Fail-closed check a live M3 invocation must pass (specification of pre-live requirement R1).

    Allowed only when every condition holds:
    - the profile is not the M2 sample and the checkpoint is not the sample (path or recorded profile);
    - the profile has a finite positive cumulative ``request_budget`` (``null`` is refused);
    - the invocation names a positive ``--max-requests``;
    - recorded authorizations for this checkpoint exist and their total equals the profile budget, so a
      configuration typo can neither raise nor silently replace the authorized total;
    - the durable ledger has requests left.
    The invocation may then send at most ``min(max_requests, authorized - used)``.
    """
    reasons = []
    cp = Path(checkpoint)
    if profile_name == SAMPLE_PROFILE or _is_sample_checkpoint(cp, forbidden_checkpoints):
        reasons.append("the M2 sample profile/checkpoint is closed (30/30 used); never used for M3")
    if not isinstance(profile_budget, int) or isinstance(profile_budget, bool) or profile_budget <= 0:
        reasons.append(f"profile request_budget must be a positive integer, got {profile_budget!r} (null = refused)")
    if not isinstance(max_requests, int) or isinstance(max_requests, bool) or max_requests <= 0:
        reasons.append(f"--max-requests must be a positive integer for live M3 work, got {max_requests!r}")
    ledger = budget_ledger_status([a for a in authorizations if _same_file(Path(a.get("checkpoint", "")), cp)],
                                  forbidden_checkpoints)
    mine = ledger["checkpoints"][0] if ledger["checkpoints"] else None
    if mine is None:
        reasons.append("no recorded user authorization for this checkpoint")
    elif isinstance(profile_budget, int) and mine["authorized"] != profile_budget:
        reasons.append(f"profile request_budget {profile_budget} != recorded authorizations {mine['authorized']}")
    if mine is not None and mine["remaining"] <= 0:
        reasons.append(f"authorized requests used up ({mine['used']}/{mine['authorized']})")
    sendable = 0 if reasons else min(max_requests, mine["remaining"])
    return {"allowed": not reasons, "max_sendable_this_invocation": sendable, "reasons": reasons,
            "ledger": mine, "refused_authorizations": ledger["refused"]}


# ----------------------------------------------------------------------------- coverage matrix
def _windows_by_key(reg, aliases: AliasMap) -> dict[tuple, list[dict]]:
    by: dict[tuple, list[dict]] = defaultdict(list)
    for r in reg.con.execute("SELECT window_id, state_name, district_name, agency_name, start_date, end_exclusive, "
                             "status, completed_utc, open_ended FROM windows WHERE status <> 'SPLIT'"):
        by[aliases.request_key(r["state_name"], r["district_name"], r["agency_name"])].append(dict(r))
    return by


def _month_cells(wins: list[dict], months: list[tuple[date, date]], lag_days: int) -> list[dict]:
    spans = [(date.fromisoformat(w["start_date"]), date.fromisoformat(w["end_exclusive"]),
              WINDOW_CLASS.get(w["status"], C_REVIEW), w) for w in wins]
    cells = []
    for a, b in months:
        days: Counter = Counter()
        provisional = 0
        for i in range((b - a).days):
            d = a + timedelta(days=i)
            cover = [(cls, w, ws, we) for ws, we, cls, w in spans if ws <= d < we]
            classes = {c for c, *_ in cover}
            if not classes:
                cls = C_NOT_PLANNED
            elif {C_COLLECTED, C_EMPTY} <= classes:
                cls = C_CONFLICT
            else:
                cls = next(c for c in DAY_PRIORITY if c in classes)
            days[cls] += 1
            if cls in (C_COLLECTED, C_EMPTY) and any(_provisional(w, we, lag_days) for c, w, _ws, we in cover if c == cls):
                provisional += 1
        status = next(iter(days)) if len(days) == 1 else "MIXED"
        cells.append({"month": a.strftime("%Y-%m"), "days": (b - a).days, "status": status,
                      "days_by_class": dict(days), "provisional_days": provisional})
    return cells


def _provisional(w: dict, end_exclusive: date, lag_days: int) -> bool:
    if w["open_ended"]:
        return True
    done = date.fromisoformat((w["completed_utc"] or "9999-12-31")[:10])
    return (done - end_exclusive).days < lag_days


def coverage_matrix(reg, cfg, start: date, end: date) -> dict:
    """State, district, triple and triple-month coverage, with the nationwide-claim guard."""
    col = cfg.collection
    confirm, lag = int(col["empty_confirm_attempts"]), int(col.get("late_arrival_revisit_days", 90))
    aliases = _alias_map(cfg)
    tasks = discovery_tasks(reg, cfg.dataset_code, confirm)
    tri = request_triples(reg, aliases)
    months = month_windows(start, end, 1)
    wins = _windows_by_key(reg, aliases)

    agency_status = {t["district_id"]: t for t in tasks if t["kind"] == KIND_AGENCIES}
    district_status = {t["state_code"]: t for t in tasks if t["kind"] == KIND_DISTRICTS}
    agencies_of = defaultdict(list)
    for r in reg.con.execute("SELECT district_id, agency_name_source FROM geo_agencies WHERE registry_source=? "
                             "ORDER BY 1, 2", (geo.SRC_MASTER,)):
        agencies_of[r[0]].append(r[1])

    triples = []
    for p in tri["triples"]:
        cells = _month_cells(wins.get((p.state, p.district, p.agency), []), months, lag)
        totals: Counter = Counter()
        for c in cells:
            totals.update(c["days_by_class"])
        collected = [c["month"] for c in cells if c["days_by_class"].get(C_COLLECTED)]
        triples.append({"state": p.state, "district": p.district, "agency": p.agency,
                        "source_district_ids": tri["district_ids"][p], "days_by_class": dict(totals),
                        "months_by_status": dict(Counter(c["status"] for c in cells)),
                        "first_month_with_records": collected[0] if collected else None,
                        "last_month_with_records": collected[-1] if collected else None,
                        "provisional_days": sum(c["provisional_days"] for c in cells), "months": cells})

    districts = []
    for d in reg.con.execute("SELECT state_code, state_name_source, district_id, district_name_source, aliases "
                             "FROM geo_districts WHERE registry_source=? ORDER BY state_code, district_id",
                             (geo.SRC_MASTER,)):
        t = agency_status.get(d["district_id"])
        st = t["status"] if t else D_UNCHECKED
        mine = [tr for tr in triples if d["district_id"] in tr["source_district_ids"]]
        days: Counter = Counter()
        for tr in mine:
            days.update(tr["days_by_class"])
        districts.append({"state_code": d["state_code"], "state": d["state_name_source"], "district_id": d["district_id"],
                          "district": d["district_name_source"], "agency_list_status": st,
                          "agencies": agencies_of.get(d["district_id"], []),
                          "district_ids_sharing_name": d["aliases"],
                          "request_triples": [f"{tr['state']}|{tr['district']}|{tr['agency']}" for tr in mine],
                          "triple_days_by_class": dict(days),
                          "geography": ("DISCOVERED" if st == D_VERIFIED else
                                        C_UNAVAILABLE if st == D_EMPTY_CONFIRMED else C_UNKNOWN)})

    states = []
    for s in reg.con.execute("SELECT state_code, state_name_source FROM geo_states WHERE registry_source=? "
                             "ORDER BY state_code", (geo.SRC_MASTER,)):
        t = district_status.get(s["state_code"])
        mine = [d for d in districts if d["state_code"] == s["state_code"]]
        agency_counts = Counter(d["agency_list_status"] for d in mine)
        names = {d["state"] for d in mine} | {s["state_name_source"]}
        days: Counter = Counter()
        n_triples = 0
        for tr in triples:
            if tr["state"] in names:
                n_triples += 1
                days.update(tr["days_by_class"])
        if t is None or t["status"] not in D_DONE:
            g = "DISTRICTS_UNDISCOVERED"
        elif t["status"] == D_EMPTY_CONFIRMED:
            g = "SOURCE_LISTS_NO_DISTRICTS"
        elif any(d["geography"] == C_UNKNOWN for d in mine):
            g = "AGENCIES_PARTIALLY_DISCOVERED"
        else:
            g = "DISCOVERED_AS_LISTED_BY_SOURCE"
        states.append({"state_code": s["state_code"], "state": s["state_name_source"],
                       "district_list_status": t["status"] if t else D_UNCHECKED, "districts_known": len(mine),
                       "districts_unavailable": sum(d["geography"] == C_UNAVAILABLE for d in mine),
                       "agency_lists": dict(agency_counts), "request_triples": n_triples,
                       "triple_days_by_class": dict(days), "geography": g})

    unresolved = [{**u, "coverage": C_UNRESOLVED} for u in tri["unresolved"]]
    claim = completeness_claim(tasks, states, districts, triples, unresolved)
    return {"planning_version": PLANNING_VERSION, "start": start.isoformat(), "end": end.isoformat(),
            "coverage_classes": COVERAGE_CLASSES, "discovery": discovery_summary(tasks), "claim": claim,
            "states": states, "districts": districts, "triples": triples, "unresolved_spellings": unresolved,
            "legacy_unverified_rows": reg.con.execute("SELECT COUNT(*) FROM geo_agencies WHERE registry_source=?",
                                                      (geo.SRC_LEGACY,)).fetchone()[0]}


def completeness_claim(tasks, states, districts, triples, unresolved) -> dict:
    """The strongest coverage statement the evidence supports. Never 'nationwide complete'.

    Even when every listed state, district, agency and day is verified, the claim is limited to the
    geography the source lists: the source's state list is not proof that India is covered.
    """
    reasons = []
    st = next((t for t in tasks if t["kind"] == KIND_STATES), None)
    if st is None or st["status"] != D_VERIFIED:
        reasons.append("the state list is not verified")
    if not states:
        reasons.append("no state is listed")
    for s in states:
        if s["geography"] != "DISCOVERED_AS_LISTED_BY_SOURCE":
            reasons.append(f"state {s['state_code']} {s['state']}: {s['geography']}")
    review = [t for t in tasks if t["status"] in D_REVIEW]
    if review:
        reasons.append(f"{len(review)} discovery task(s) need review (conflicting or inconsistent evidence)")
    if unresolved:
        reasons.append(f"{len(unresolved)} source spelling(s) UNRESOLVED (cannot be requested exactly)")
    if not triples and not reasons:
        reasons.append("no verified request triple")
    bad = Counter()
    provisional = 0
    for t in triples:
        for cls, n in t["days_by_class"].items():
            if cls not in (C_COLLECTED, C_EMPTY):
                bad[cls] += n
        provisional += t["provisional_days"]
    for cls, n in sorted(bad.items()):
        reasons.append(f"{n} triple-day(s) {cls}")
    if reasons:
        return {"claim": NO_CLAIM, "blocking_reasons": reasons}
    level = "COMPLETE_FOR_SOURCE_LISTED_GEOGRAPHY" + ("_PROVISIONAL" if provisional else "")
    unavailable = sum(d.get("geography") == C_UNAVAILABLE for d in districts)
    return {"claim": level, "blocking_reasons": [],
            "caveats": ["limited to the states, districts and agencies the source lists; the source list is not "
                        "proof of national coverage",
                        f"{provisional} triple-day(s) provisional (late arrivals possible until revisited)"
                        if provisional else "no provisional days",
                        f"{unavailable} district ID(s) UNAVAILABLE (the source lists no agency for them)"]}


# ----------------------------------------------------------------------------- late arrivals
def revisit_schedule(reg, cfg, today: date) -> dict:
    """Verified windows that may still change, and when each becomes final.

    CURRENT_PERIOD: open-ended or ending after the last complete month: revisit every round.
    DUE_FINAL_REVISIT: completed less than ``late_arrival_revisit_days`` after its end, and that lag
    has now passed: one final revisit closes it. WAITING: still inside the lag; revisit later.
    FINAL: completed at least the lag after its end. Revisits are new requests in a new revisit-round
    checkpoint (see the recovery and late-arrival strategy); nothing is re-requested automatically.
    """
    lag = int(cfg.collection.get("late_arrival_revisit_days", 90))
    out = defaultdict(list)
    for r in reg.con.execute("SELECT window_id, state_name, district_name, agency_name, api_startdate, api_enddate, "
                             "start_date, end_exclusive, completed_utc, open_ended, status FROM windows "
                             "WHERE status IN ('VERIFIED_COMPLETE','VERIFIED_EMPTY') ORDER BY window_id"):
        end_ex = date.fromisoformat(r["end_exclusive"])
        done = date.fromisoformat((r["completed_utc"] or "9999-12-31")[:10])
        if r["open_ended"] or end_ex > planning_end(today) + timedelta(days=1):
            cls = "CURRENT_PERIOD"
        elif (done - end_ex).days >= lag:
            cls = "FINAL"
        elif (today - end_ex).days >= lag:
            cls = "DUE_FINAL_REVISIT"
        else:
            cls = "WAITING"
        out[cls].append({"window_id": r["window_id"], "request": f"{r['state_name']}|{r['district_name']}|"
                         f"{r['agency_name']}", "state_name": r["state_name"], "district_name": r["district_name"],
                         "agency_name": r["agency_name"], "start_date": r["start_date"],
                         "end_exclusive": r["end_exclusive"], "api_startdate": r["api_startdate"],
                         "api_enddate": r["api_enddate"], "status": r["status"],
                         "final_after": (end_ex + timedelta(days=lag)).isoformat()})
    return {"late_arrival_revisit_days": lag, "today": today.isoformat(),
            "counts": {k: len(v) for k, v in sorted(out.items())}, "windows": {k: v for k, v in sorted(out.items())}}


# ----------------------------------------------------------------------------- dry run
@dataclass
class DryRun:
    summary: dict
    manifest: dict
    coverage: dict
    tasks: list


def dry_run(checkpoint: Path, cfg, today: date, start: date | None = None, end: date | None = None,
            end_policy: str = "LAST_COMPLETE_MONTH", authorizations: Iterable[dict] = (),
            forbidden_checkpoints: Iterable[Path] = (), raw_dir: Path | None = None) -> DryRun:
    """Everything above from one read-only checkpoint; the checkpoint digest is checked before and after."""
    checkpoint = Path(checkpoint)
    before = file_sha256(checkpoint)
    with ReadOnlyRegistry(checkpoint) as reg:
        confirm = int(cfg.collection["empty_confirm_attempts"])
        tasks = discovery_tasks(reg, cfg.dataset_code, confirm)
        manifest = build_manifest(reg, cfg, today, start, end, end_policy, raw_dir=raw_dir)
        s, e = date.fromisoformat(manifest["start"]), date.fromisoformat(manifest["end"])
        coverage = coverage_matrix(reg, cfg, s, e)
        revisit = revisit_schedule(reg, cfg, today)
        registry = geo.registry_summary(reg)
        drift = registry_drift(reg, raw_dir)
        profile = reg.meta("profile")
        requests_in_ledger = reg.con.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
        source_states = [(r[0], r[1]) for r in reg.con.execute(
            "SELECT state_code, state_name_source FROM geo_states WHERE registry_source=? ORDER BY state_code",
            (geo.SRC_MASTER,))]
    budget = discovery_budget(tasks)
    queue_a = discovery_queue(tasks, "A", budget["phase_A_district_lists"]["base_requests"])
    ledger = budget_ledger_status(authorizations, forbidden_checkpoints)
    after = file_sha256(checkpoint)
    if after != before:
        raise PlanningError(f"checkpoint changed during the dry run: {before} -> {after}")
    summary = {"planning_version": PLANNING_VERSION, "generated_for_today": today.isoformat(),
               "checkpoint": str(checkpoint), "checkpoint_profile": profile,
               "checkpoint_sha256_before": before, "checkpoint_sha256_after": after,
               "network_requests_sent": 0, "requests_in_checkpoint_ledger": requests_in_ledger,
               "registry_summary": registry, "registry_drift": drift, "discovery": coverage["discovery"],
               "claim": coverage["claim"], "manifest": {k: v for k, v in manifest.items() if k != "rows"},
               "collection_estimate": estimate_requests(manifest["windows"], cfg),
               "discovery_budget_proposal": budget,
               "phase_A_requirement": {
                   "in_this_checkpoint": budget["phase_A_district_lists"],
                   "in_a_new_m3_checkpoint": phase_a_requirement(c for c, _ in source_states),
                   "note": ("the M3 collection checkpoint is new: district lists verified only in this (sample) "
                            "checkpoint must be requested again there, so the new-checkpoint figure applies")},
               "reference_coverage": reference_coverage(source_states),
               "phase_A_queue": {"size": len(queue_a["queue"]), "deferred_by_cap": queue_a["deferred_by_cap"],
                                 "by_purpose": dict(Counter(q["purpose"] for q in queue_a["queue"]))},
               "budget_ledger": ledger, "revisit": revisit["counts"],
               "state_geography": dict(Counter(s["geography"] for s in coverage["states"])),
               "district_geography": dict(Counter(d["geography"] for d in coverage["districts"])),
               "triple_days_by_class": dict(sum((Counter(t["days_by_class"]) for t in coverage["triples"]), Counter()))}
    return DryRun(summary, manifest, coverage, tasks)
