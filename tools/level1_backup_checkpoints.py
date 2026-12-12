"""Level 1 — validated online backup of every SQLite checkpoint in data/checkpoints/.

    .venv\\Scripts\\python.exe -B tools\\level1_backup_checkpoints.py            # back up + validate
    .venv\\Scripts\\python.exe -B tools\\level1_backup_checkpoints.py --verify DIR  # re-validate an existing backup

Safety design (source databases are never modified):
- Each source is opened through a read-only URI (mode=ro) with SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE set, so
  closing the connection can neither checkpoint the WAL into the main file nor delete the -wal file. The
  rainfall checkpoint holds committed records that exist only in rainfall.sqlite-wal; they must survive.
- The copy is made with the SQLite online-backup API (sqlite3.Connection.backup), which reads the main file
  and its WAL as one consistent snapshot. The main file is never copied alone.
- The main file and -wal of every source are SHA-256 hashed before and after; any change aborts with an error.
  (-shm is a shared-memory index, not data, and is not compared.)
- The copy is switched to journal_mode=DELETE so each backup is one self-contained file, then validated with
  PRAGMA integrity_check and a per-table row-count comparison against the source snapshot.

Output: data_backup/<timestamp>/ inside E:\\classification (outside the data/ tree and git-ignored), holding
checkpoints/*.sqlite, backup_manifest.json and backup_manifest.csv. The same physical disk holds C:, D: and E:,
so this directory must still be copied to another physical drive or cloud storage by the operator.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKPOINTS = ROOT / "data" / "checkpoints"
BACKUP_ROOT = ROOT / "data_backup"
IST = timezone(timedelta(hours=5, minutes=30))


def sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fingerprint(db: Path) -> dict:
    wal = db.with_name(db.name + "-wal")
    return {"main_sha256": sha256(db), "main_bytes": db.stat().st_size,
            "wal_sha256": sha256(wal), "wal_bytes": wal.stat().st_size if wal.is_file() else None,
            "shm_exists": db.with_name(db.name + "-shm").is_file()}


def open_source_readonly(db: Path) -> sqlite3.Connection:
    """Read-only source connection that cannot checkpoint, delete or create a -wal/-shm file.

    With a -wal present, mode=ro reads main + WAL. With no -wal, a WAL-mode database would otherwise get a new
    empty -wal and -shm on open, so it is opened immutable: with no WAL file there is no WAL content to miss."""
    uri = db.resolve().as_uri() + ("?mode=ro" if db.with_name(db.name + "-wal").is_file() else "?mode=ro&immutable=1")
    con = sqlite3.connect(uri, uri=True)
    con.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
    return con


def table_counts(con: sqlite3.Connection) -> dict[str, int]:
    names = [r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {n: con.execute(f'SELECT COUNT(*) FROM "{n.replace(chr(34), chr(34) * 2)}"').fetchone()[0] for n in names}


def backup_one(src_path: Path, dst_path: Path, method: str = "backup") -> dict:
    before = fingerprint(src_path)
    src = open_source_readonly(src_path)
    try:
        if method == "vacuum":
            # VACUUM cannot run inside a transaction, so counts and copy are two reads; the unchanged source
            # fingerprint checked below proves no write happened between them.
            src_journal = src.execute("PRAGMA journal_mode").fetchone()[0]
            src_counts = table_counts(src)
            src.execute("VACUUM INTO ?", (str(dst_path),))
            dst = sqlite3.connect(dst_path)
        else:
            src.execute("BEGIN")                  # one read transaction: the counts and the copy see one snapshot
            src_journal = src.execute("PRAGMA journal_mode").fetchone()[0]
            src_counts = table_counts(src)
            dst = sqlite3.connect(dst_path)
        try:
            if method != "vacuum":
                src.backup(dst)
                src.execute("COMMIT")
            dst.execute("PRAGMA journal_mode=DELETE")
            integrity = [r[0] for r in dst.execute("PRAGMA integrity_check")]
            dst_counts = table_counts(dst)
        finally:
            dst.close()
    finally:
        src.close()
    after = fingerprint(src_path)
    if before != after:
        raise RuntimeError(f"SOURCE CHANGED DURING BACKUP: {src_path} before={before} after={after}")
    mismatches = {t: (src_counts.get(t), dst_counts.get(t)) for t in sorted(set(src_counts) | set(dst_counts))
                  if src_counts.get(t) != dst_counts.get(t)}
    return {
        "source": (src_path.resolve().relative_to(ROOT).as_posix() if src_path.resolve().is_relative_to(ROOT)
                   else str(src_path)),
        "source_journal_mode": src_journal,
        "source_fingerprint_before": before,
        "source_unchanged_after_backup": True,
        "backup_file": dst_path.name,
        "backup_sha256": sha256(dst_path),
        "backup_bytes": dst_path.stat().st_size,
        "integrity_check": integrity,
        "integrity_ok": integrity == ["ok"],
        "table_row_counts_source": src_counts,
        "table_row_counts_backup": dst_counts,
        "row_count_mismatches": mismatches,
        "row_counts_match": not mismatches and bool(src_counts) == bool(dst_counts),
    }


def run_backup(out_root: Path = BACKUP_ROOT, checkpoints: Path = CHECKPOINTS, method: str = "backup") -> Path:
    stamp = datetime.now(IST).strftime("%Y%m%dT%H%M%S+0530")
    out = out_root / stamp
    (out / "checkpoints").mkdir(parents=True, exist_ok=False)
    sources = sorted(p for p in checkpoints.glob("*.sqlite") if p.is_file())
    records = []
    for src in sources:
        print(f"backing up {src.name} ...", flush=True)
        rec = backup_one(src, out / "checkpoints" / src.name, method)
        print(f"  integrity={rec['integrity_check'][0]} counts_match={rec['row_counts_match']} "
              f"tables={len(rec['table_row_counts_source'])} rows={sum(rec['table_row_counts_source'].values()):,}",
              flush=True)
        records.append(rec)
    manifest = {
        "created_at": datetime.now(IST).isoformat(timespec="seconds"),
        "tool": "tools/level1_backup_checkpoints.py",
        "tool_sha256": sha256(Path(__file__)),
        "method": ("VACUUM INTO" if method == "vacuum" else "sqlite3 online-backup API")
                  + " from mode=ro source with NO_CKPT_ON_CLOSE; copy set to journal_mode=DELETE",
        "sqlite_version": sqlite3.sqlite_version,
        "backup_directory": str(out),
        "databases": records,
        "all_integrity_ok": all(r["integrity_ok"] for r in records),
        "all_row_counts_match": all(r["row_counts_match"] for r in records),
        "all_sources_unchanged": all(r["source_unchanged_after_backup"] for r in records),
        "note": "Same physical disk as the source. Copy this directory to another physical drive or cloud storage.",
    }
    (out / "backup_manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    with (out / "backup_manifest.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["backup_file", "backup_sha256", "backup_bytes", "source", "source_main_sha256",
                    "source_wal_sha256", "integrity_ok", "row_counts_match", "total_rows"])
        for r in records:
            fp = r["source_fingerprint_before"]
            w.writerow([r["backup_file"], r["backup_sha256"], r["backup_bytes"], r["source"], fp["main_sha256"],
                        fp["wal_sha256"] or "", r["integrity_ok"], r["row_counts_match"],
                        sum(r["table_row_counts_backup"].values())])
    return out


def verify_backup(out: Path) -> list[str]:
    """Re-check an existing backup against its manifest: hashes, integrity and row counts (backup side only)."""
    manifest = json.loads((out / "backup_manifest.json").read_text(encoding="utf-8"))
    problems = []
    for r in manifest["databases"]:
        f = out / "checkpoints" / r["backup_file"]
        if sha256(f) != r["backup_sha256"]:
            problems.append(f"{f.name}: sha256 differs from manifest")
            continue
        con = sqlite3.connect(f"{f.resolve().as_uri()}?mode=ro", uri=True)
        try:
            if [x[0] for x in con.execute("PRAGMA integrity_check")] != ["ok"]:
                problems.append(f"{f.name}: integrity_check failed")
            if table_counts(con) != r["table_row_counts_source"]:
                problems.append(f"{f.name}: row counts differ from the source snapshot")
        finally:
            con.close()
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--verify", type=Path, help="re-validate an existing backup directory")
    ap.add_argument("--method", choices=("backup", "vacuum"), default="backup",
                    help="backup = online-backup API (default); vacuum = VACUUM INTO")
    a = ap.parse_args(argv)
    if a.verify:
        problems = verify_backup(a.verify)
        print("\n".join(problems) if problems else "backup verified: hashes, integrity and row counts OK")
        return 1 if problems else 0
    out = run_backup(method=a.method)
    m = json.loads((out / "backup_manifest.json").read_text(encoding="utf-8"))
    ok = m["all_integrity_ok"] and m["all_row_counts_match"] and m["all_sources_unchanged"]
    print(f"backup directory: {out}\nall integrity ok={m['all_integrity_ok']} counts match="
          f"{m['all_row_counts_match']} sources unchanged={m['all_sources_unchanged']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
