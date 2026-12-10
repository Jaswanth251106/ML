"""Dedicated ET checkpoint (SQLite, WAL). Never the groundwater or rainfall checkpoint.

Tables
------
meta        key/value (schema version, resolved dataset code and its evidence)
runs        one row per collector invocation
requests    the request ledger: every HTTP attempt, its outcome and its archived body
discovery   master-list tasks (catalogue, state list, district list per state, agency list per district)
districts   ET district registry from the source (state, statecode, district_id, name)
units       request units: one per distinct (state, district name, agency/product) request identity
windows     date windows per unit with status, pagination progress and counters
pages       one row per saved data page (raw file, checksum, record count)

Window statuses: PENDING, PARTIAL, COMPLETE, CONFIRMED_EMPTY, REVIEW_REQUIRED, FAILED, SPLIT.
Every state change is one transaction (``BEGIN IMMEDIATE``), so an interruption leaves either the old or
the new state, never a mixture. A page row is committed only after its raw body is durably on disk.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

SCHEMA_VERSION = 1
PENDING, PARTIAL, COMPLETE, CONFIRMED_EMPTY = "PENDING", "PARTIAL", "COMPLETE", "CONFIRMED_EMPTY"
REVIEW_REQUIRED, FAILED, SPLIT = "REVIEW_REQUIRED", "FAILED", "SPLIT"
WINDOW_STATUSES = (PENDING, PARTIAL, COMPLETE, CONFIRMED_EMPTY, REVIEW_REQUIRED, FAILED, SPLIT)
TERMINAL = (COMPLETE, CONFIRMED_EMPTY, SPLIT)
UNRESOLVED = (REVIEW_REQUIRED, FAILED)
# discovery task statuses
T_PENDING, T_DONE, T_EMPTY, T_FAILED, T_REVIEW = "PENDING", "DONE", "CONFIRMED_EMPTY", "FAILED", "REVIEW_REQUIRED"

DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
  run_id INTEGER PRIMARY KEY AUTOINCREMENT, pid INTEGER, started_utc TEXT, ended_utc TEXT,
  status TEXT, requests INTEGER DEFAULT 0, note TEXT);
CREATE TABLE IF NOT EXISTS requests (
  request_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, kind TEXT NOT NULL, task_id TEXT,
  window_id TEXT, page INTEGER, attempt INTEGER, method TEXT, url TEXT, json_body TEXT,
  http_status INTEGER, outcome TEXT, api_status INTEGER, api_message TEXT, detail TEXT,
  elapsed_ms INTEGER, body_sha256 TEXT, body_bytes INTEGER, raw_path TEXT, requested_utc TEXT);
CREATE INDEX IF NOT EXISTS ix_requests_window ON requests(window_id);
CREATE TABLE IF NOT EXISTS discovery (
  task_id TEXT PRIMARY KEY, kind TEXT NOT NULL, state TEXT, statecode TEXT, district_id TEXT, district_name TEXT,
  payload TEXT NOT NULL, status TEXT NOT NULL, attempts INTEGER DEFAULT 0, empty_confirmations INTEGER DEFAULT 0,
  rows INTEGER, last_error TEXT, evidence TEXT, updated_utc TEXT);
CREATE TABLE IF NOT EXISTS districts (
  state TEXT NOT NULL, statecode TEXT NOT NULL, district_id TEXT NOT NULL, district_name TEXT NOT NULL,
  evidence TEXT, PRIMARY KEY (statecode, district_id));
CREATE TABLE IF NOT EXISTS units (
  unit_id TEXT PRIMARY KEY, state TEXT NOT NULL, statecode TEXT, district_id TEXT NOT NULL,
  district_name TEXT NOT NULL, agency_id TEXT, agency_name TEXT NOT NULL, alias_ids TEXT NOT NULL DEFAULT '[]',
  created_utc TEXT);
CREATE TABLE IF NOT EXISTS windows (
  window_id TEXT PRIMARY KEY, unit_id TEXT NOT NULL, parent_id TEXT, depth INTEGER NOT NULL DEFAULT 0,
  start_date TEXT NOT NULL, end_date TEXT NOT NULL, status TEXT NOT NULL, pages_done INTEGER NOT NULL DEFAULT 0,
  records_saved INTEGER NOT NULL DEFAULT 0, empty_confirmations INTEGER NOT NULL DEFAULT 0,
  attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT, created_utc TEXT, updated_utc TEXT);
CREATE INDEX IF NOT EXISTS ix_windows_status ON windows(status);
CREATE INDEX IF NOT EXISTS ix_windows_unit ON windows(unit_id);
CREATE TABLE IF NOT EXISTS window_notes (
  window_id TEXT PRIMARY KEY, empty_kind TEXT, empty_message TEXT);
CREATE TABLE IF NOT EXISTS pages (
  window_id TEXT NOT NULL, page INTEGER NOT NULL, records INTEGER NOT NULL, within_page_duplicates INTEGER NOT NULL,
  signature TEXT NOT NULL, body_sha256 TEXT NOT NULL, raw_path TEXT NOT NULL, request_id INTEGER,
  metadata TEXT, saved_utc TEXT, PRIMARY KEY (window_id, page));
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def unit_id(state: str, district_name: str, agency_name: str) -> str:
    h = hashlib.sha1(f"{state}\x1f{district_name}\x1f{agency_name}".encode("utf-8")).hexdigest()[:16]
    return f"u{h}"


def window_id(uid: str, start: str, end: str) -> str:
    return "w" + hashlib.sha1(f"{uid}\x1f{start}\x1f{end}".encode("utf-8")).hexdigest()[:16]


class CheckpointError(RuntimeError):
    pass


class Checkpoint:
    def __init__(self, path: Path, read_only: bool = False) -> None:
        self.path = Path(path)
        if read_only:
            if not self.path.exists():
                raise CheckpointError(f"no ET checkpoint at {self.path}")
            self.conn = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True, isolation_level=None,
                                        timeout=30)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(str(self.path), isolation_level=None, timeout=30)
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=FULL")
            self.conn.executescript(DDL)
            v = self.get_meta("schema_version")
            if v is None:
                self.set_meta("schema_version", str(SCHEMA_VERSION))
            elif int(v) != SCHEMA_VERSION:
                raise CheckpointError(f"checkpoint schema {v} != {SCHEMA_VERSION}")
        self.conn.row_factory = sqlite3.Row

    def close(self) -> None:
        self.conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")

    # ------------------------------------------------------------------ meta / runs
    def get_meta(self, key: str) -> str | None:
        r = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return None if r is None else r[0]

    def set_meta(self, key: str, value: str) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                      (key, value))

    def start_run(self, pid: int, note: str) -> int:
        with self.tx() as c:
            # a previous run that never closed was interrupted (crash, kill, power loss)
            c.execute("UPDATE runs SET status='INTERRUPTED', ended_utc=COALESCE(ended_utc, ?) WHERE status='RUNNING'",
                      (utc_now(),))
            cur = c.execute("INSERT INTO runs(pid, started_utc, status, note) VALUES(?,?,?,?)",
                            (pid, utc_now(), "RUNNING", note))
            return int(cur.lastrowid)

    def end_run(self, run_id: int, status: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE runs SET status=?, ended_utc=? WHERE run_id=?", (status, utc_now(), run_id))

    # ------------------------------------------------------------------ request ledger
    def record_request(self, **f) -> int:
        cols = ("run_id", "kind", "task_id", "window_id", "page", "attempt", "method", "url", "json_body",
                "http_status", "outcome", "api_status", "api_message", "detail", "elapsed_ms", "body_sha256",
                "body_bytes", "raw_path", "requested_utc")
        with self.tx() as c:
            cur = c.execute(f"INSERT INTO requests({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                            tuple(f.get(k) for k in cols))
            if f.get("run_id") is not None:
                c.execute("UPDATE runs SET requests = requests + 1 WHERE run_id=?", (f["run_id"],))
            return int(cur.lastrowid)

    # ------------------------------------------------------------------ discovery
    def ensure_task(self, task_id: str, kind: str, payload: dict, **ctx) -> sqlite3.Row:
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO discovery(task_id, kind, state, statecode, district_id, district_name, "
                      "payload, status, updated_utc) VALUES(?,?,?,?,?,?,?,?,?)",
                      (task_id, kind, ctx.get("state"), ctx.get("statecode"), ctx.get("district_id"),
                       ctx.get("district_name"), json.dumps(payload, sort_keys=True), T_PENDING, utc_now()))
        return self.task(task_id)

    def task(self, task_id: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM discovery WHERE task_id=?", (task_id,)).fetchone()

    def update_task(self, task_id: str, *, status: str, rows: int | None = None, error: str | None = None,
                    evidence: str | None = None, attempt: bool = True, empty_confirmation: bool = False) -> None:
        with self.tx() as c:
            c.execute("UPDATE discovery SET status=?, rows=COALESCE(?, rows), last_error=?, "
                      "evidence=COALESCE(?, evidence), attempts=attempts+?, "
                      "empty_confirmations=empty_confirmations+?, updated_utc=? WHERE task_id=?",
                      (status, rows, error, evidence, 1 if attempt else 0, 1 if empty_confirmation else 0,
                       utc_now(), task_id))

    def add_districts(self, rows: list[tuple[str, str, str, str]], evidence: str) -> None:
        with self.tx() as c:
            c.executemany("INSERT OR IGNORE INTO districts(state, statecode, district_id, district_name, evidence) "
                          "VALUES(?,?,?,?,?)", [(*r, evidence) for r in rows])

    def add_units_and_windows(self, units: list[dict], windows: list[tuple[str, str, str]]) -> None:
        """Insert units (merging alias district IDs) and their windows in one transaction."""
        now = utc_now()
        with self.tx() as c:
            for u in units:
                old = c.execute("SELECT alias_ids FROM units WHERE unit_id=?", (u["unit_id"],)).fetchone()
                if old is None:
                    c.execute("INSERT INTO units(unit_id, state, statecode, district_id, district_name, agency_id, "
                              "agency_name, alias_ids, created_utc) VALUES(?,?,?,?,?,?,?,?,?)",
                              (u["unit_id"], u["state"], u["statecode"], u["district_id"], u["district_name"],
                               u["agency_id"], u["agency_name"], json.dumps(sorted(u["alias_ids"])), now))
                else:
                    merged = sorted(set(json.loads(old[0])) | set(u["alias_ids"]))
                    c.execute("UPDATE units SET alias_ids=? WHERE unit_id=?", (json.dumps(merged), u["unit_id"]))
            c.executemany("INSERT OR IGNORE INTO windows(window_id, unit_id, depth, start_date, end_date, status, "
                          "created_utc, updated_utc) VALUES(?,?,0,?,?,'PENDING',?,?)",
                          [(window_id(uid, s, e), uid, s, e, now, now) for uid, s, e in windows])

    def unit_max_end(self, uid: str) -> str | None:
        r = self.conn.execute("SELECT MAX(end_date) FROM windows WHERE unit_id=? AND parent_id IS NULL",
                              (uid,)).fetchone()
        return r[0] if r else None

    # ------------------------------------------------------------------ windows
    def next_window(self, state_order: list[str], max_attempts: int, skip: set[str]) -> sqlite3.Row | None:
        order = " ".join(f"WHEN ? THEN {i}" for i in range(len(state_order)))
        rows = self.conn.execute(
            f"SELECT w.*, u.state, u.statecode, u.district_id, u.district_name, u.agency_id, u.agency_name "
            f"FROM windows w JOIN units u ON u.unit_id = w.unit_id "
            f"WHERE (w.status IN ('PENDING','PARTIAL') OR (w.status='FAILED' AND w.attempts < ?)) "
            f"ORDER BY CASE w.status WHEN 'PARTIAL' THEN 0 WHEN 'PENDING' THEN 1 ELSE 2 END, "
            f"CASE u.state {order} ELSE 999 END, u.district_name, u.agency_name, w.start_date LIMIT ?",
            (max_attempts, *state_order, len(skip) + 1)).fetchall()
        for r in rows:
            if r["window_id"] not in skip:
                return r
        return None

    def window(self, wid: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT w.*, u.state, u.statecode, u.district_id, u.district_name, u.agency_id, u.agency_name "
            "FROM windows w JOIN units u ON u.unit_id=w.unit_id WHERE w.window_id=?", (wid,)).fetchone()

    def pages(self, wid: str) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM pages WHERE window_id=? ORDER BY page", (wid,)).fetchall()

    def save_page(self, wid: str, page: int, *, records: int, dups: int, signature: str, sha: str, raw_path: str,
                  request_id: int, metadata: dict, saved: int | None = None) -> None:
        """``records``: rows on the page (downloaded); ``saved``: rows inside the requested window (exported)."""
        with self.tx() as c:
            w = c.execute("SELECT pages_done FROM windows WHERE window_id=?", (wid,)).fetchone()
            if w is None or w[0] != page:
                raise CheckpointError(f"window {wid}: page {page} saved out of order (pages_done={w and w[0]})")
            c.execute("INSERT INTO pages(window_id, page, records, within_page_duplicates, signature, body_sha256, "
                      "raw_path, request_id, metadata, saved_utc) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (wid, page, records, dups, signature, sha, raw_path, request_id,
                       json.dumps(metadata, sort_keys=True) if metadata else None, utc_now()))
            c.execute("UPDATE windows SET pages_done=pages_done+1, records_saved=records_saved+?, status='PARTIAL', "
                      "updated_utc=? WHERE window_id=?", (records if saved is None else saved, utc_now(), wid))

    def set_window(self, wid: str, status: str, error: str | None = None, *, attempt: bool = False,
                   empty_confirmation: bool = False) -> None:
        if status not in WINDOW_STATUSES:
            raise CheckpointError(f"unknown window status {status}")
        with self.tx() as c:
            c.execute("UPDATE windows SET status=?, last_error=?, attempts=attempts+?, "
                      "empty_confirmations=empty_confirmations+?, updated_utc=? WHERE window_id=?",
                      (status, error, 1 if attempt else 0, 1 if empty_confirmation else 0, utc_now(), wid))

    def split(self, w: sqlite3.Row, halves: list[tuple[str, str]], reason: str) -> list[str]:
        """Parent -> SPLIT and its children created in one transaction; parent pages stay as evidence."""
        now = utc_now()
        ids = []
        with self.tx() as c:
            c.execute("UPDATE windows SET status='SPLIT', last_error=?, updated_utc=? WHERE window_id=?",
                      (reason, now, w["window_id"]))
            for s, e in halves:
                wid = window_id(w["unit_id"], s, e) + f"d{w['depth'] + 1}"
                ids.append(wid)
                c.execute("INSERT OR IGNORE INTO windows(window_id, unit_id, parent_id, depth, start_date, end_date, "
                          "status, created_utc, updated_utc) VALUES(?,?,?,?,?,?,'PENDING',?,?)",
                          (wid, w["unit_id"], w["window_id"], w["depth"] + 1, s, e, now, now))
        return ids

    # ------------------------------------------------------------------ counters
    def window_counts(self) -> dict[str, int]:
        out = {s: 0 for s in WINDOW_STATUSES}
        for r in self.conn.execute("SELECT status, COUNT(*) FROM windows GROUP BY status"):
            out[r[0]] = r[1]
        return out

    def scalar(self, sql: str, args: tuple = ()) -> int:
        r = self.conn.execute(sql, args).fetchone()
        return int(r[0] or 0) if r else 0
