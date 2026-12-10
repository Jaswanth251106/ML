"""Level 1 defect 4 — verify a published rainfall export against its manifest and the rainfall checkpoint (offline).

    .venv\\Scripts\\python.exe -B tools\\level1_verify_rainfall_export.py --state Rajasthan
    [--export data/processed/rainfall/export_v2_20261210/partitions]
    [--checkpoint data_backup/<ts>/checkpoints/rainfall.sqlite]

The Step 3 report found every Rajasthan file of the 2026-12-10 09:52 export truncated (export cut off). Step 3 v2
reran the export offline from the checkpoint into data/processed/rainfall/export_v2_20261210/ (no API request).
This tool re-proves that output independently, so a truncated or partial file can never pass unnoticed:
- every manifest file exists, its bytes and SHA-256 match, its gzip stream decompresses to the end, and its
  non-empty JSONL line count equals the manifest row count;
- the state's total rows equal sum(pages.records) over the checkpoint's COMPLETE windows for that state;
- no *.part file is left in the export.
Read-only. The checkpoint is opened read-only and never checkpointed (NO_CKPT_ON_CLOSE); by default the validated
Level 1 backup copy is read, so the live checkpoint is not touched at all. No network access.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sqlite3
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "data" / "processed" / "rainfall" / "export_v2_20261210" / "partitions"


def latest_backup_checkpoint() -> Path | None:
    found = sorted(p for p in (ROOT / "data_backup").glob("*/checkpoints/rainfall.sqlite")
                   if (p.parents[1] / "backup_manifest.json").is_file())
    return found[-1] if found else None


def checkpoint_rows_by_state(checkpoint: Path) -> dict[str, int]:
    uri = checkpoint.resolve().as_uri() + ("?mode=ro" if checkpoint.with_name(checkpoint.name + "-wal").is_file()
                                           else "?mode=ro&immutable=1")
    con = sqlite3.connect(uri, uri=True)
    con.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
    try:
        return {s: int(n) for s, n in con.execute(
            "SELECT u.state, SUM(p.records) FROM pages p JOIN windows w ON w.window_id=p.window_id "
            "JOIN units u ON u.unit_id=w.unit_id WHERE w.status='COMPLETE' GROUP BY u.state")}
    finally:
        con.close()


def count_jsonl_gz(path: Path) -> int:
    n = 0
    with gzip.open(path, "rt", encoding="utf-8") as g:
        for line in g:
            if line.strip():
                n += 1
    return n


def verify_state(export: Path, state: str, checkpoint_rows: int | None) -> dict:
    manifest = json.loads((export / "export_manifest.json").read_text(encoding="utf-8"))
    files = [f for f in manifest["files"] if f["state"] == state]
    problems, per_file, total = [], [], 0
    if not files:
        problems.append(f"no manifest files for state {state!r}")
    for f in files:
        p = export / f["path"]
        if not p.is_file():
            problems.append(f"{f['path']}: missing")
            continue
        raw = p.read_bytes()
        if len(raw) != f["bytes"]:
            problems.append(f"{f['path']}: {len(raw)} bytes, manifest {f['bytes']}")
        if hashlib.sha256(raw).hexdigest() != f["sha256"]:
            problems.append(f"{f['path']}: sha256 differs from manifest")
        try:
            n = count_jsonl_gz(p)
        except (EOFError, OSError, zlib.error) as e:
            problems.append(f"{f['path']}: gzip stream incomplete or corrupt ({type(e).__name__}: {e})")
            continue
        if n != f["rows"]:
            problems.append(f"{f['path']}: {n} rows, manifest {f['rows']}")
        total += n
        per_file.append({"path": f["path"], "rows": n})
    if checkpoint_rows is not None and total != checkpoint_rows:
        problems.append(f"{state}: export rows {total} != checkpoint COMPLETE records {checkpoint_rows}")
    leftovers = [str(p.relative_to(export)) for p in export.rglob("*.part")]
    if leftovers:
        problems.append(f".part files left in export: {leftovers[:5]}")
    return {"state": state, "files": per_file, "export_rows": total, "checkpoint_rows": checkpoint_rows,
            "problems": problems, "ok": not problems}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--state", default="Rajasthan")
    ap.add_argument("--export", type=Path, default=EXPORT)
    ap.add_argument("--checkpoint", type=Path, default=None)
    a = ap.parse_args(argv)
    ck = a.checkpoint or latest_backup_checkpoint()
    if ck is None:
        print("REFUSED: no checkpoint given and no validated Level 1 backup found")
        return 2
    res = verify_state(a.export, a.state, checkpoint_rows_by_state(ck).get(a.state))
    res["checkpoint"] = str(ck)
    print(json.dumps(res, indent=1))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
