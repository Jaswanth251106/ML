"""SQLite checkpoint for M6: documents (download state, checksum), extracted label records, unresolved items.

Independent of every environmental collector checkpoint. Re-running any step is idempotent: a document whose
stored checksum matches its file is not downloaded again, and the records of a document are replaced as a whole
when it is re-extracted (never appended twice).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  doc_id TEXT PRIMARY KEY, pnm_id INTEGER, title TEXT, publisher TEXT, assessment_year INTEGER, coverage TEXT,
  kind TEXT, url TEXT, final_url TEXT, server_filename TEXT, catalogue_posted_on TEXT, file_path TEXT,
  file_format TEXT, bytes INTEGER, sha256 TEXT, http_status INTEGER, last_modified TEXT, retrieved_utc TEXT,
  download_status TEXT, download_error TEXT, pages INTEGER, text_status TEXT,
  has_unit_level TEXT, has_categories TEXT, has_soe_pct TEXT, extraction_status TEXT, extraction_note TEXT);
CREATE TABLE IF NOT EXISTS records (
  record_id TEXT PRIMARY KEY, doc_id TEXT, table_ref TEXT, page INTEGER, line_no INTEGER, state TEXT,
  district TEXT, assessment_unit_name TEXT, assessment_unit_type TEXT, assessment_unit_id TEXT,
  assessment_year INTEGER, official_category TEXT, category_original TEXT, stage_of_extraction_pct TEXT,
  annual_extractable_resource TEXT, annual_groundwater_extraction TEXT, annual_groundwater_recharge TEXT,
  record_level TEXT, extraction_method TEXT, extraction_status TEXT, flags TEXT, original_record TEXT);
CREATE INDEX IF NOT EXISTS records_doc ON records(doc_id);
CREATE TABLE IF NOT EXISTS unresolved (
  doc_id TEXT, page INTEGER, line_no INTEGER, kind TEXT, detail TEXT, original_text TEXT);
CREATE TABLE IF NOT EXISTS requests (
  ts_utc TEXT, url TEXT, http_status INTEGER, bytes INTEGER, note TEXT);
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

    def close(self) -> None:
        self.con.close()

    # documents
    def upsert_document(self, doc_id: str, **fields) -> None:
        cols = [r[1] for r in self.con.execute("PRAGMA table_info(documents)")]
        fields = {k: v for k, v in fields.items() if k in cols}
        if self.con.execute("SELECT 1 FROM documents WHERE doc_id=?", (doc_id,)).fetchone():
            if fields:
                self.con.execute(f"UPDATE documents SET {', '.join(f'{k}=?' for k in fields)} WHERE doc_id=?",
                                 (*fields.values(), doc_id))
        else:
            fields["doc_id"] = doc_id
            self.con.execute(f"INSERT INTO documents ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})",
                             tuple(fields.values()))
        self.con.commit()

    def document(self, doc_id: str):
        return self.con.execute("SELECT * FROM documents WHERE doc_id=?", (doc_id,)).fetchone()

    def documents(self):
        return self.con.execute("SELECT * FROM documents ORDER BY assessment_year, doc_id").fetchall()

    def log_request(self, url: str, status, nbytes, note: str = "") -> None:
        self.con.execute("INSERT INTO requests VALUES (?,?,?,?,?)", (utcnow(), url, status, nbytes, note))
        self.con.commit()

    # records
    def replace_records(self, doc_id: str, records: list[dict], unresolved: list[dict]) -> None:
        with self.con:
            self.con.execute("DELETE FROM records WHERE doc_id=?", (doc_id,))
            self.con.execute("DELETE FROM unresolved WHERE doc_id=?", (doc_id,))
            cols = [r[1] for r in self.con.execute("PRAGMA table_info(records)")]
            for r in records:
                row = {k: (json.dumps(r[k], ensure_ascii=False) if isinstance(r.get(k), (dict, list)) else r.get(k))
                       for k in cols}
                self.con.execute(f"INSERT OR REPLACE INTO records ({', '.join(cols)}) VALUES "
                                 f"({', '.join('?' * len(cols))})", tuple(row[k] for k in cols))
            for u in unresolved:
                self.con.execute("INSERT INTO unresolved VALUES (?,?,?,?,?,?)",
                                 (doc_id, u.get("page"), u.get("line_no"), u.get("kind"), u.get("detail"),
                                  u.get("original_text")))

    def records(self):
        return self.con.execute("SELECT * FROM records ORDER BY assessment_year, state, district, "
                                "assessment_unit_name, doc_id").fetchall()

    def unresolved(self):
        return self.con.execute("SELECT * FROM unresolved ORDER BY doc_id, page, line_no").fetchall()
