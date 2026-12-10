"""SQLite checkpoint of the NWDP pipeline (data/checkpoints/nwdp_bulk.sqlite) and its single-writer lock.

Tables
- catalogue_snapshots: every CKAN catalogue retrieval (file hash, time, counts).
- resources: one row per (resource_id); catalogue metadata, classification, selection and priority.
- downloads: one row per (resource_id, version_key); state machine
  PENDING -> IN_PROGRESS -> COMPLETE | FAILED | REJECTED. A new source version (other ETag/size/MD5) gets a
  new row; completed earlier versions and their files are never overwritten.
- attempts: every HTTP transfer attempt (status, range start, bytes, outcome, error).
- processing: per downloaded file version: inspection and normalization results.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from level1_groundwater.src.checkpoint import CheckpointLock, LockedError  # reused unchanged (msvcrt lock)

__all__ = ["NwdpCheckpoint", "LockedError", "utc_now"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS catalogue_snapshots (
  snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT, retrieved_utc TEXT NOT NULL, url TEXT NOT NULL,
  rel_path TEXT NOT NULL, sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, package_count INTEGER NOT NULL,
  relevant_packages INTEGER NOT NULL, relevant_resources INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS resources (
  resource_id TEXT PRIMARY KEY, snapshot_id INTEGER NOT NULL, package_name TEXT NOT NULL, package_title TEXT,
  organization TEXT, dataset_kind TEXT NOT NULL, resource_name TEXT, url TEXT NOT NULL, format TEXT,
  size_declared INTEGER, md5_declared TEXT, last_modified_declared TEXT, frequency TEXT, mode TEXT, unit TEXT,
  period_start INTEGER, period_end INTEGER, state_hint TEXT, pilot_state TEXT, observation_type TEXT,
  aggregation TEXT, selected INTEGER NOT NULL, priority INTEGER NOT NULL, selection_reason TEXT NOT NULL,
  package_json TEXT NOT NULL, resource_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS downloads (
  download_id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id TEXT NOT NULL, version_key TEXT NOT NULL,
  state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, bytes_transferred INTEGER NOT NULL DEFAULT 0,
  expected_size INTEGER, final_size INTEGER, sha256 TEXT, md5 TEXT, md5_declared TEXT, http_etag TEXT,
  http_last_modified TEXT, raw_rel TEXT, part_rel TEXT, retrieved_utc TEXT, error TEXT,
  retry_eligible INTEGER NOT NULL DEFAULT 1, next_attempt_utc TEXT, integrity TEXT, findings_json TEXT,
  updated_utc TEXT NOT NULL,
  UNIQUE(resource_id, version_key));
CREATE TABLE IF NOT EXISTS attempts (
  attempt_id INTEGER PRIMARY KEY AUTOINCREMENT, download_id INTEGER NOT NULL, started_utc TEXT NOT NULL,
  ended_utc TEXT, http_status INTEGER, range_start INTEGER NOT NULL, bytes INTEGER NOT NULL DEFAULT 0,
  outcome TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS processing (
  download_id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL, state TEXT NOT NULL, schema_family TEXT,
  encoding TEXT, rows_total INTEGER, rows_before_target INTEGER, rows_normalized INTEGER, rows_quarantined INTEGER,
  rows_exact_duplicate INTEGER, rows_conflicting_duplicate INTEGER, first_date TEXT, last_date TEXT,
  partitions_json TEXT, findings_json TEXT, error TEXT, code_version TEXT, updated_utc TEXT NOT NULL);
"""

DL_PENDING, DL_IN_PROGRESS, DL_COMPLETE, DL_FAILED, DL_REJECTED = (
    "PENDING", "IN_PROGRESS", "COMPLETE", "FAILED", "REJECTED")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class NwdpCheckpoint:
    """Writable checkpoint, held under an exclusive lock (``<db>.lock``) for the life of the object."""

    def __init__(self, path: Path, readonly: bool = False) -> None:
        self.path = Path(path)
        self.readonly = readonly
        self._lock = None
        if readonly:
            if not self.path.exists():
                raise FileNotFoundError(f"checkpoint does not exist: {self.path}")
            self.con = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._lock = CheckpointLock(self.path)
            self._lock.acquire()
            self.con = sqlite3.connect(self.path, timeout=30)
            self.con.execute("PRAGMA journal_mode=WAL")
            self.con.execute("PRAGMA synchronous=FULL")
            self.con.executescript(SCHEMA)
        self.con.row_factory = sqlite3.Row

    def close(self) -> None:
        try:
            self.con.close()
        finally:
            if self._lock is not None:
                self._lock.release()
                self._lock = None

    def __enter__(self) -> "NwdpCheckpoint":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        if self.readonly:
            raise RuntimeError("read-only checkpoint")
        with self.con:
            yield self.con

    # ------------------------------------------------------------------ helpers
    def rows(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        return list(self.con.execute(sql, args))

    def one(self, sql: str, args: tuple = ()):
        r = self.con.execute(sql, args).fetchone()
        return None if r is None else r[0]

    def set_meta(self, key: str, value) -> None:
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, json.dumps(value)))

    def get_meta(self, key: str, default=None):
        v = self.one("SELECT value FROM meta WHERE key=?", (key,))
        return default if v is None else json.loads(v)
