"""M7 checkpoint (data/checkpoints/geographic_references.sqlite): fetched resources and the request log.

Independent of every environmental collector checkpoint.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class GeoRegistry:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(path))
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.executescript("""
        CREATE TABLE IF NOT EXISTS resources(resource_id TEXT PRIMARY KEY, url TEXT, params TEXT, status TEXT,
            file_path TEXT, sha256 TEXT, retrieved_utc TEXT);
        CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY AUTOINCREMENT, time_utc TEXT, url TEXT,
            params TEXT, http_status INTEGER, sha256 TEXT, error TEXT);
        """)
        self.con.commit()

    def resource(self, rid: str):
        return self.con.execute("SELECT * FROM resources WHERE resource_id=?", (rid,)).fetchone()

    def upsert_resource(self, rid: str, **kw):
        cols = ["url", "params", "status", "file_path", "sha256", "retrieved_utc"]
        self.con.execute(f"INSERT OR REPLACE INTO resources(resource_id,{','.join(cols)}) VALUES (?,?,?,?,?,?,?)",
                         [rid] + [kw.get(c) for c in cols])
        self.con.commit()

    def resources(self):
        return self.con.execute("SELECT * FROM resources ORDER BY resource_id").fetchall()

    def log_request(self, url, params, status, sha, error):
        self.con.execute("INSERT INTO requests(time_utc,url,params,http_status,sha256,error) VALUES (?,?,?,?,?,?)",
                         (utcnow(), url, json.dumps(params) if params is not None else None, status, sha, error))
        self.con.commit()

    def close(self):
        self.con.close()
