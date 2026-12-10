"""SQLite checkpoint for the nationwide label pipeline: data/checkpoints/labels_nationwide.sqlite.

Independent of the M6 checkpoint (groundwater_labels.sqlite, read only here) and of every environmental collector.

* documents  - one row per inventoried resource: discovery, download (sha256, bytes, status, attempts), text and
               extraction state. A document whose file still matches its stored sha256 is never requested again.
* records    - extracted source observations, replaced per document as a whole (idempotent re-extraction).
* unresolved - rows or pages that could not be turned into a record, with the reason.
* requests   - every network request (url, status, bytes, note).
* runs       - one row per CLI run (steps, start, end, outcome).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY, pnm_id INTEGER, title TEXT, issuing_organization TEXT, kind TEXT,
  assessment_year INTEGER, publication_date TEXT, coverage TEXT, series TEXT, priority INTEGER, origin TEXT,
  source_url TEXT, resource_url TEXT, final_url TEXT, file_path TEXT, file_format TEXT, bytes INTEGER,
  sha256 TEXT, duplicate_of TEXT, http_status INTEGER, last_modified TEXT, download_utc TEXT,
  download_status TEXT, download_error TEXT, attempts INTEGER DEFAULT 0, plan_status TEXT, plan_reason TEXT,
  pages INTEGER, pages_with_text INTEGER, text_status TEXT, extraction_status TEXT, extraction_note TEXT,
  unit_level TEXT, usable_records INTEGER, extracted_utc TEXT);
CREATE TABLE IF NOT EXISTS records (
  record_id TEXT PRIMARY KEY, doc_id TEXT, payload TEXT);
CREATE INDEX IF NOT EXISTS records_doc ON records(doc_id);
CREATE TABLE IF NOT EXISTS unresolved (
  doc_id TEXT, page INTEGER, line_no INTEGER, kind TEXT, detail TEXT, original_text TEXT);
CREATE TABLE IF NOT EXISTS requests (ts_utc TEXT, url TEXT, http_status INTEGER, bytes INTEGER, note TEXT);
CREATE TABLE IF NOT EXISTS runs (run_id INTEGER PRIMARY KEY AUTOINCREMENT, started_utc TEXT, ended_utc TEXT,
  steps TEXT, outcome TEXT);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Registry:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(self.path)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.executescript(SCHEMA)
        self.con.commit()
        self._cols = [r[1] for r in self.con.execute("PRAGMA table_info(documents)")]

    def close(self) -> None:
        self.con.close()

    # ------------------------------------------------------------------ documents
    def upsert_document(self, doc_id: str, **fields) -> None:
        fields = {k: v for k, v in fields.items() if k in self._cols and k != "doc_id"}
        if self.con.execute("SELECT 1 FROM documents WHERE doc_id=?", (doc_id,)).fetchone():
            if fields:
                self.con.execute(f"UPDATE documents SET {', '.join(f'{k}=?' for k in fields)} WHERE doc_id=?",
                                 (*fields.values(), doc_id))
        else:
            cols = ["doc_id", *fields]
            self.con.execute(f"INSERT INTO documents ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                             (doc_id, *fields.values()))
        self.con.commit()

    def document(self, doc_id: str):
        return self.con.execute("SELECT * FROM documents WHERE doc_id=?", (doc_id,)).fetchone()

    def documents(self):
        return self.con.execute("SELECT * FROM documents ORDER BY priority, doc_id").fetchall()

    def by_sha(self, sha: str, exclude: str):
        return self.con.execute("SELECT doc_id FROM documents WHERE sha256=? AND doc_id<>? AND duplicate_of IS NULL",
                                (sha, exclude)).fetchone()

    # ------------------------------------------------------------------ requests and runs
    def log_request(self, url: str, status, nbytes, note: str = "") -> None:
        self.con.execute("INSERT INTO requests VALUES (?,?,?,?,?)", (utcnow(), url, status, nbytes, note))
        self.con.commit()

    def start_run(self, steps: list[str]) -> int:
        cur = self.con.execute("INSERT INTO runs (started_utc, steps) VALUES (?,?)", (utcnow(), " ".join(steps)))
        self.con.commit()
        return int(cur.lastrowid)

    def end_run(self, run_id: int, outcome: str) -> None:
        self.con.execute("UPDATE runs SET ended_utc=?, outcome=? WHERE run_id=?", (utcnow(), outcome, run_id))
        self.con.commit()

    # ------------------------------------------------------------------ records
    def replace_records(self, doc_id: str, records: list[dict], unresolved: list[dict]) -> None:
        with self.con:
            self.con.execute("DELETE FROM records WHERE doc_id=?", (doc_id,))
            self.con.execute("DELETE FROM unresolved WHERE doc_id=?", (doc_id,))
            self.con.executemany("INSERT INTO records VALUES (?,?,?)",
                                 [(r["source_record_id"], doc_id, json.dumps(r, ensure_ascii=False)) for r in records])
            self.con.executemany("INSERT INTO unresolved VALUES (?,?,?,?,?,?)",
                                 [(doc_id, u.get("page"), u.get("line_no"), u.get("kind"), u.get("detail"),
                                   u.get("original_text")) for u in unresolved])

    def records(self, doc_id: str | None = None) -> list[dict]:
        q, a = ("SELECT payload FROM records WHERE doc_id=? ORDER BY rowid", (doc_id,)) if doc_id else \
            ("SELECT payload FROM records ORDER BY rowid", ())
        return [json.loads(r[0]) for r in self.con.execute(q, a)]

    def unresolved(self):
        return self.con.execute("SELECT * FROM unresolved").fetchall()
