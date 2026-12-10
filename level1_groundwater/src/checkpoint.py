"""SQLite checkpoint: runs, request windows, page receipts, attempt provenance, errors, registry.

Design follows the legacy pilot ``checkpoint_store`` (M1 component C06: idempotent window
registration, BEGIN IMMEDIATE transactions, interrupted-work recovery) with these changes:
explicit schema version, a single-writer lock file, page-level receipts that reference archived
files by checksum, a provenance row for every HTTP attempt (the request ledger also enforces the
request budget), an error table, a status-history table and guarded status transitions.
"""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from . import SCHEMA_VERSION

STATUSES = ("PENDING", "IN_PROGRESS", "VERIFIED_COMPLETE", "VERIFIED_EMPTY", "PARTIAL", "RETRY_PENDING",
            "FAILED", "REVIEW_REQUIRED", "BLOCKED", "SPLIT")
RUNNABLE = ("PENDING", "RETRY_PENDING", "PARTIAL")
TERMINAL_OK = ("VERIFIED_COMPLETE", "VERIFIED_EMPTY", "SPLIT")

ALLOWED_TRANSITIONS = {
    "PENDING": {"IN_PROGRESS", "BLOCKED"},
    "IN_PROGRESS": {"VERIFIED_COMPLETE", "VERIFIED_EMPTY", "PARTIAL", "RETRY_PENDING", "FAILED",
                    "REVIEW_REQUIRED", "BLOCKED", "SPLIT", "PENDING"},
    "PARTIAL": {"IN_PROGRESS", "BLOCKED", "REVIEW_REQUIRED"},
    "RETRY_PENDING": {"IN_PROGRESS", "BLOCKED"},
    "FAILED": {"RETRY_PENDING"},
    "REVIEW_REQUIRED": {"RETRY_PENDING"},
    "BLOCKED": {"PENDING", "RETRY_PENDING"},
    "VERIFIED_COMPLETE": {"REVIEW_REQUIRED"},   # only when verification finds broken evidence
    "VERIFIED_EMPTY": {"REVIEW_REQUIRED"},
    "SPLIT": {"REVIEW_REQUIRED"},               # only when its children cannot be repaired to tile it
}

# Attempt-ledger classifications that are not a response classification (M2 correction).
RESERVED = "RESERVED"      # budget charged and committed before sending; outcome not yet recorded
UNCERTAIN = "UNCERTAIN"    # a reserved attempt whose outcome is unknown after a crash: stays charged
RECOVERED_PREFIX = "RECOVERED_"   # outcome rebuilt from the archived sidecar after a crash


class BudgetLimitReached(RuntimeError):
    """The durable ledger already holds ``limit`` attempts: nothing may be reserved or sent."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
  run_id INTEGER PRIMARY KEY AUTOINCREMENT, command TEXT NOT NULL, profile TEXT NOT NULL,
  started_utc TEXT NOT NULL, ended_utc TEXT, status TEXT NOT NULL,
  config_version TEXT, config_sha256 TEXT, code_version TEXT, args_json TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS geo_states (
  state_code TEXT NOT NULL, state_name_source TEXT NOT NULL, state_name_canonical TEXT NOT NULL,
  registry_source TEXT NOT NULL, evidence_attempt_uid TEXT, validation_status TEXT NOT NULL,
  first_seen_utc TEXT NOT NULL, PRIMARY KEY (state_code, registry_source));
CREATE TABLE IF NOT EXISTS geo_districts (
  state_code TEXT NOT NULL, state_name_source TEXT NOT NULL, district_id TEXT NOT NULL,
  district_name_source TEXT NOT NULL, district_name_canonical TEXT NOT NULL, aliases TEXT,
  registry_source TEXT NOT NULL, evidence_attempt_uid TEXT, validation_status TEXT NOT NULL,
  first_seen_utc TEXT NOT NULL, PRIMARY KEY (state_code, district_id, registry_source));
CREATE TABLE IF NOT EXISTS geo_agencies (
  state_name_source TEXT NOT NULL, district_name_source TEXT NOT NULL, district_id TEXT NOT NULL,
  agency_id TEXT, agency_name_source TEXT NOT NULL, registry_source TEXT NOT NULL,
  evidence_attempt_uid TEXT, validation_status TEXT NOT NULL, first_seen_utc TEXT NOT NULL,
  PRIMARY KEY (district_id, agency_name_source, registry_source));
CREATE TABLE IF NOT EXISTS windows (
  window_id TEXT PRIMARY KEY, parent_window_id TEXT, depth INTEGER NOT NULL DEFAULT 0,
  dataset_code TEXT NOT NULL, state_name TEXT NOT NULL, district_name TEXT NOT NULL, agency_name TEXT NOT NULL,
  start_date TEXT NOT NULL, end_exclusive TEXT NOT NULL, api_startdate TEXT NOT NULL, api_enddate TEXT NOT NULL,
  page_size INTEGER NOT NULL, open_ended INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL, attempt_count INTEGER NOT NULL DEFAULT 0,
  page_count INTEGER NOT NULL DEFAULT 0, record_count INTEGER NOT NULL DEFAULT 0,
  records_outside_window INTEGER NOT NULL DEFAULT 0,
  status_reason TEXT, last_error_category TEXT, last_error_detail TEXT,
  created_utc TEXT NOT NULL, updated_utc TEXT NOT NULL, completed_utc TEXT,
  UNIQUE (dataset_code, state_name, district_name, agency_name, start_date, end_exclusive, page_size));
CREATE INDEX IF NOT EXISTS idx_windows_status ON windows (status, state_name, district_name, agency_name, start_date);
CREATE TABLE IF NOT EXISTS attempts (
  attempt_id INTEGER PRIMARY KEY AUTOINCREMENT, attempt_uid TEXT NOT NULL UNIQUE, run_id INTEGER,
  source_id TEXT NOT NULL, kind TEXT NOT NULL, window_id TEXT, page INTEGER,
  method TEXT NOT NULL, url TEXT NOT NULL, query_json TEXT, json_body TEXT,
  requested_utc TEXT NOT NULL, elapsed_ms INTEGER, http_status INTEGER, error_kind TEXT,
  api_status_code INTEGER, api_message TEXT, classification TEXT NOT NULL, record_count INTEGER,
  body_rel TEXT, body_sha256 TEXT, body_bytes INTEGER, meta_rel TEXT NOT NULL, meta_sha256 TEXT NOT NULL,
  response_headers_json TEXT, parser_version TEXT);
CREATE INDEX IF NOT EXISTS idx_attempts_window ON attempts (window_id, page);
CREATE TABLE IF NOT EXISTS pages (
  window_id TEXT NOT NULL, page INTEGER NOT NULL, attempt_uid TEXT NOT NULL,
  http_status INTEGER, api_status_code INTEGER, api_message TEXT, outcome TEXT NOT NULL,
  record_count INTEGER NOT NULL, body_rel TEXT, body_sha256 TEXT, meta_rel TEXT NOT NULL, meta_sha256 TEXT NOT NULL,
  page_signature TEXT, pagination_meta_json TEXT, validation_status TEXT NOT NULL, received_utc TEXT NOT NULL,
  PRIMARY KEY (window_id, page), FOREIGN KEY (window_id) REFERENCES windows(window_id));
CREATE TABLE IF NOT EXISTS errors (
  error_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, window_id TEXT, attempt_uid TEXT, page INTEGER,
  category TEXT NOT NULL, detail TEXT, retry_eligible INTEGER NOT NULL, occurred_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS status_history (
  history_id INTEGER PRIMARY KEY AUTOINCREMENT, window_id TEXT NOT NULL, from_status TEXT, to_status TEXT NOT NULL,
  reason TEXT, run_id INTEGER, changed_utc TEXT NOT NULL);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class CheckpointError(RuntimeError):
    pass


class LockedError(CheckpointError):
    """Another process holds the checkpoint writer lock."""


class TransitionError(CheckpointError):
    pass


class CheckpointLock:
    """Exclusive writer lock: an OS-level byte-range lock on ``<checkpoint>.lock``.

    The operating system releases the lock when the holding process exits, so a crash never leaves
    a stale lock (approach of M1 component C23, msvcrt locking).
    """

    def __init__(self, db_path: Path) -> None:
        self.path = Path(str(db_path) + ".lock")
        self._fh = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+b")
        try:
            if sys.platform == "win32":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:  # pragma: no cover - POSIX path
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            fh.close()
            raise LockedError(f"checkpoint is locked by another writer: {self.path}") from exc
        fh.seek(0)
        fh.truncate()
        fh.write(f"pid={os.getpid()} acquired={utc_now()}\n".encode())
        fh.flush()
        self._fh = fh

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            if sys.platform == "win32":
                import msvcrt
                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover
                import fcntl
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        finally:
            self._fh.close()
            self._fh = None
            try:
                self.path.unlink()
            except OSError:
                pass

    def __enter__(self) -> "CheckpointLock":
        self.acquire()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.release()


@dataclass
class Window:
    window_id: str
    parent_window_id: str | None
    depth: int
    dataset_code: str
    state_name: str
    district_name: str
    agency_name: str
    start_date: str
    end_exclusive: str
    api_startdate: str
    api_enddate: str
    page_size: int
    open_ended: int = 0
    status: str = "PENDING"
    attempt_count: int = 0


class Checkpoint:
    """Writer handle (requires the lock) or read-only handle (``readonly=True``)."""

    # How long SQLite waits for a lock held by another connection before raising
    # "database is locked" (sqlite3.OperationalError). Tests lower it.
    BUSY_TIMEOUT_SEC = 30.0

    def __init__(self, path: Path, readonly: bool = False, profile: str | None = None) -> None:
        self.path = Path(path)
        self.readonly = readonly
        self.lock: CheckpointLock | None = None
        if readonly:
            if not self.path.exists():
                raise CheckpointError(f"checkpoint does not exist: {self.path}")
            self.con = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True, timeout=self.BUSY_TIMEOUT_SEC,
                                       isolation_level=None)
        else:
            self.lock = CheckpointLock(self.path)
            self.lock.acquire()
            con = None
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                con = self.con = sqlite3.connect(str(self.path), timeout=self.BUSY_TIMEOUT_SEC, isolation_level=None)
                self.con.execute("PRAGMA journal_mode=DELETE")   # no -wal/-shm files left behind
                self.con.execute("PRAGMA synchronous=FULL")
                self.con.execute("PRAGMA foreign_keys=ON")
                self._init_schema(profile)
            except BaseException:
                if con is not None:
                    con.close()
                self.lock.release()
                raise
        self.con.row_factory = sqlite3.Row

    # ----- lifecycle
    def _init_schema(self, profile: str | None) -> None:
        # executescript commits implicitly, so the idempotent DDL runs outside a transaction
        self.con.executescript(SCHEMA)
        row = self.con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row is None:
            with self.tx() as c:
                c.execute("INSERT INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
                c.execute("INSERT INTO meta VALUES ('created_utc', ?)", (utc_now(),))
                if profile:
                    c.execute("INSERT INTO meta VALUES ('profile', ?)", (profile,))
        elif int(row[0]) != SCHEMA_VERSION:
            raise CheckpointError(f"checkpoint schema version {row[0]} != supported {SCHEMA_VERSION}; "
                                  "a controlled migration is required")
        if profile:
            stored = self.con.execute("SELECT value FROM meta WHERE key='profile'").fetchone()
            if stored is not None and stored[0] != profile:
                raise CheckpointError(f"checkpoint belongs to profile {stored[0]!r}, not {profile!r}")

    def close(self) -> None:
        try:
            self.con.close()
        finally:
            if self.lock:
                self.lock.release()

    def __enter__(self) -> "Checkpoint":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    @contextlib.contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        if self.readonly:
            raise CheckpointError("read-only checkpoint handle")
        self.con.execute("BEGIN IMMEDIATE")
        try:
            yield self.con
        except BaseException:
            self.con.execute("ROLLBACK")
            raise
        else:
            self.con.execute("COMMIT")

    def meta(self, key: str) -> str | None:
        r = self.con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return None if r is None else r[0]

    # ----- runs
    def start_run(self, command: str, profile: str, config_version: str, config_sha256: str,
                  code_version: str, args: dict) -> int:
        with self.tx() as c:
            cur = c.execute("INSERT INTO runs (command, profile, started_utc, status, config_version, config_sha256, "
                            "code_version, args_json) VALUES (?,?,?,?,?,?,?,?)",
                            (command, profile, utc_now(), "RUNNING", config_version, config_sha256, code_version,
                             json.dumps(args, sort_keys=True, default=str)))
            return int(cur.lastrowid)

    def end_run(self, run_id: int, status: str, notes: str = "") -> None:
        with self.tx() as c:
            c.execute("UPDATE runs SET ended_utc=?, status=?, notes=? WHERE run_id=?", (utc_now(), status, notes, run_id))

    def interrupted_runs(self) -> list[sqlite3.Row]:
        return self.con.execute("SELECT * FROM runs WHERE status='RUNNING'").fetchall()

    def close_interrupted_runs(self, current_run: int) -> int:
        with self.tx() as c:
            cur = c.execute("UPDATE runs SET status='INTERRUPTED', ended_utc=COALESCE(ended_utc, ?) "
                            "WHERE status='RUNNING' AND run_id<>?", (utc_now(), current_run))
            return cur.rowcount

    # ----- budget (ledger of HTTP attempts)
    def requests_used(self) -> int:
        return int(self.con.execute("SELECT COUNT(*) FROM attempts").fetchone()[0])

    # ----- windows
    def register_windows(self, windows: list[Window], run_id: int | None = None) -> int:
        with self.tx() as c:
            return self.insert_windows(c, windows, run_id)

    def insert_windows(self, c: sqlite3.Connection, windows: list[Window], run_id: int | None = None,
                       reason: str = "planned") -> int:
        """Insert windows inside an open transaction ``c`` (idempotent by window_id and request key)."""
        now = utc_now()
        inserted = 0
        for w in windows:
            cur = c.execute(
                "INSERT OR IGNORE INTO windows (window_id, parent_window_id, depth, dataset_code, state_name, "
                "district_name, agency_name, start_date, end_exclusive, api_startdate, api_enddate, page_size, "
                "open_ended, status, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (w.window_id, w.parent_window_id, w.depth, w.dataset_code, w.state_name, w.district_name,
                 w.agency_name, w.start_date, w.end_exclusive, w.api_startdate, w.api_enddate, w.page_size,
                 w.open_ended, "PENDING", now, now))
            if cur.rowcount:
                inserted += 1
                c.execute("INSERT INTO status_history (window_id, from_status, to_status, reason, run_id, changed_utc) "
                          "VALUES (?,?,?,?,?,?)", (w.window_id, None, "PENDING", reason, run_id, now))
        return inserted

    def children_of(self, window_id: str) -> list[sqlite3.Row]:
        return self.con.execute("SELECT * FROM windows WHERE parent_window_id=? ORDER BY start_date",
                                (window_id,)).fetchall()

    def window(self, window_id: str) -> sqlite3.Row | None:
        return self.con.execute("SELECT * FROM windows WHERE window_id=?", (window_id,)).fetchone()

    def set_status(self, c: sqlite3.Connection, window_id: str, to: str, reason: str, run_id: int | None,
                   **fields: Any) -> None:
        """Change a window's status inside an open transaction ``c``; refuses invalid transitions."""
        if to not in STATUSES:
            raise TransitionError(f"unknown status {to}")
        row = c.execute("SELECT status FROM windows WHERE window_id=?", (window_id,)).fetchone()
        if row is None:
            raise TransitionError(f"unknown window {window_id}")
        frm = row[0]
        if to != frm and to not in ALLOWED_TRANSITIONS[frm]:
            raise TransitionError(f"{window_id}: {frm} -> {to} not allowed")
        now = utc_now()
        sets = ["status=?", "status_reason=?", "updated_utc=?"]
        vals: list[Any] = [to, reason, now]
        for k, v in fields.items():
            sets.append(f"{k}=?")
            vals.append(v)
        if to in TERMINAL_OK:
            sets.append("completed_utc=?")
            vals.append(now)
        c.execute(f"UPDATE windows SET {', '.join(sets)} WHERE window_id=?", (*vals, window_id))
        c.execute("INSERT INTO status_history (window_id, from_status, to_status, reason, run_id, changed_utc) "
                  "VALUES (?,?,?,?,?,?)", (window_id, frm, to, reason, run_id, now))

    def runnable_windows(self, limit: int | None = None, filters: dict | None = None,
                         exclude: set[str] | None = None) -> list[Window]:
        sql = ("SELECT window_id, parent_window_id, depth, dataset_code, state_name, district_name, agency_name, "
               "start_date, end_exclusive, api_startdate, api_enddate, page_size, open_ended, status, attempt_count "
               "FROM windows WHERE status IN ('PENDING','RETRY_PENDING','PARTIAL')")
        params: list[Any] = []
        for col, key in (("state_name", "states"), ("district_name", "districts"), ("agency_name", "agencies")):
            vals = (filters or {}).get(key) or []
            if vals:
                sql += f" AND upper({col}) IN ({','.join('?' for _ in vals)})"
                params += [v.upper() for v in vals]
        if (filters or {}).get("window_ids"):
            # a selected window that was split is continued through its children (M2 correction)
            ids = self.with_descendants(filters["window_ids"])
            sql += f" AND window_id IN ({','.join('?' for _ in ids)})"
            params += list(ids)
        if exclude:
            sql += f" AND window_id NOT IN ({','.join('?' for _ in exclude)})"
            params += sorted(exclude)
        sql += " ORDER BY state_name, district_name, agency_name, start_date, depth, window_id"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        return [Window(**dict(r)) for r in self.con.execute(sql, params).fetchall()]

    def with_descendants(self, window_ids) -> list[str]:
        """The given window IDs plus every window split from them, at any depth."""
        ids = sorted({str(i) for i in window_ids})
        if not ids:
            return []
        rows = self.con.execute(
            "WITH RECURSIVE d(id) AS (SELECT window_id FROM windows WHERE window_id IN ("
            + ",".join("?" for _ in ids) + ") UNION SELECT w.window_id FROM windows w JOIN d ON w.parent_window_id=d.id) "
            "SELECT id FROM d", ids).fetchall()
        return sorted(set(ids) | {r[0] for r in rows})

    def select_windows(self, filters: dict | None = None, include_descendants: bool = True) -> list:
        """All windows (any status) in a run's scope: state/district/agency filters (case-insensitive) and
        window IDs, which with ``include_descendants`` also cover their split children."""
        sql, params = "SELECT * FROM windows WHERE 1=1", []
        for col, key in (("state_name", "states"), ("district_name", "districts"), ("agency_name", "agencies")):
            vals = (filters or {}).get(key) or []
            if vals:
                sql += f" AND upper({col}) IN ({','.join('?' for _ in vals)})"
                params += [v.upper() for v in vals]
        if (filters or {}).get("window_ids"):
            ids = (self.with_descendants(filters["window_ids"]) if include_descendants
                   else sorted({str(i) for i in filters["window_ids"]}))
            sql += f" AND window_id IN ({','.join('?' for _ in ids)})"
            params += ids
        return self.con.execute(sql + " ORDER BY window_id", params).fetchall()

    def recover_interrupted(self, run_id: int) -> dict[str, int]:
        """IN_PROGRESS windows left by a crash: PARTIAL if they hold page receipts, else PENDING."""
        out = {"to_partial": 0, "to_pending": 0}
        rows = self.con.execute("SELECT window_id FROM windows WHERE status='IN_PROGRESS'").fetchall()
        with self.tx() as c:
            for (wid,) in rows:
                n = c.execute("SELECT COUNT(*) FROM pages WHERE window_id=? AND validation_status='VALID'", (wid,)).fetchone()[0]
                to = "PARTIAL" if n else "PENDING"
                self.set_status(c, wid, to, "recovered after interrupted run", run_id)
                out["to_partial" if n else "to_pending"] += 1
        return out

    def requeue(self, statuses: tuple[str, ...], run_id: int, reason: str) -> int:
        """Back to RETRY_PENDING. A window that already has child windows (a broken split) is never
        re-run as a whole, because that would request its range twice; it needs an operator."""
        n = 0
        rows = self.con.execute(f"SELECT window_id FROM windows w WHERE status IN ({','.join('?' for _ in statuses)}) "
                                "AND NOT EXISTS (SELECT 1 FROM windows k WHERE k.parent_window_id=w.window_id)",
                                statuses).fetchall()
        with self.tx() as c:
            for (wid,) in rows:
                self.set_status(c, wid, "RETRY_PENDING", reason, run_id)
                n += 1
        return n

    # ----- attempts, pages, errors
    def record_attempt(self, c: sqlite3.Connection, **row: Any) -> None:
        cols = ",".join(row)
        c.execute(f"INSERT INTO attempts ({cols}) VALUES ({','.join('?' for _ in row)})", tuple(row.values()))

    def reserve_attempt(self, budget_limit: int | None, **row: Any) -> int:
        """Charge the budget durably *before* a request is sent (M2 correction, Codex defect 1).

        In one committed transaction: count the ledger, refuse if ``budget_limit`` is reached, and
        insert the attempt as RESERVED. Only after this returns may the request be sent. A crash
        after this point leaves the attempt charged; it is never refunded automatically.
        Returns the number of ledger rows including this one.
        """
        with self.tx() as c:
            used = int(c.execute("SELECT COUNT(*) FROM attempts").fetchone()[0])
            if budget_limit is not None and used >= budget_limit:
                raise BudgetLimitReached(f"ledger holds {used} attempt(s); budget {budget_limit}")
            self.record_attempt(c, classification=RESERVED, meta_rel="", meta_sha256="", **row)
        return used + 1

    def finalize_attempt(self, c: sqlite3.Connection, attempt_uid: str, **fields: Any) -> None:
        """Record the outcome of a RESERVED attempt inside an open transaction ``c``."""
        sets = ", ".join(f"{k}=?" for k in fields)
        cur = c.execute(f"UPDATE attempts SET {sets} WHERE attempt_uid=? AND classification=?",
                        (*fields.values(), attempt_uid, RESERVED))
        if cur.rowcount != 1:
            raise CheckpointError(f"attempt {attempt_uid} is not RESERVED; outcome not recorded")

    def unresolved_attempts(self) -> list[sqlite3.Row]:
        return self.con.execute("SELECT * FROM attempts WHERE classification=? ORDER BY attempt_id",
                                (RESERVED,)).fetchall()

    def record_page(self, c: sqlite3.Connection, **row: Any) -> None:
        """Insert a page receipt; an existing INVALID receipt is replaced, a VALID one never is."""
        old = c.execute("SELECT validation_status FROM pages WHERE window_id=? AND page=?",
                        (row["window_id"], row["page"])).fetchone()
        if old is not None:
            if old[0] == "VALID":
                raise CheckpointError(f"valid receipt already exists for {row['window_id']} page {row['page']}")
            c.execute("DELETE FROM pages WHERE window_id=? AND page=?", (row["window_id"], row["page"]))
        cols = ",".join(row)
        c.execute(f"INSERT INTO pages ({cols}) VALUES ({','.join('?' for _ in row)})", tuple(row.values()))

    def record_error(self, c: sqlite3.Connection, run_id: int | None, window_id: str | None, attempt_uid: str | None,
                     page: int | None, category: str, detail: str, retry_eligible: bool) -> None:
        c.execute("INSERT INTO errors (run_id, window_id, attempt_uid, page, category, detail, retry_eligible, occurred_utc) "
                  "VALUES (?,?,?,?,?,?,?,?)", (run_id, window_id, attempt_uid, page, category, detail[:2000],
                                               int(retry_eligible), utc_now()))

    def pages_of(self, window_id: str) -> list[sqlite3.Row]:
        return self.con.execute("SELECT * FROM pages WHERE window_id=? ORDER BY page", (window_id,)).fetchall()

    def invalidate_page(self, c: sqlite3.Connection, window_id: str, page: int, reason: str) -> None:
        c.execute("UPDATE pages SET validation_status=? WHERE window_id=? AND page=?", (f"INVALID:{reason}", window_id, page))

    # ----- summaries
    def status_counts(self) -> dict[str, int]:
        return {r[0]: r[1] for r in self.con.execute("SELECT status, COUNT(*) FROM windows GROUP BY status")}
