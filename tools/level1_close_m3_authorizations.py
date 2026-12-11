"""Level 1 remediation — close every ACTIVE M3 groundwater collection authorization (operator decision, 2026-12-10).

    .venv\\Scripts\\python.exe -B tools\\level1_close_m3_authorizations.py --dry-run
    .venv\\Scripts\\python.exe -B tools\\level1_close_m3_authorizations.py --apply

Why: the operator closed groundwater collection (V3-D7 Option C: "Do not attempt new groundwater collection"; run 477
ABANDONED). The register config/m3_authorizations.json still held 42 ACTIVE records, including run 477's own
M3-D-NAT-26-RAJASTHAN-C1, so a collector could still have been started under them. On 2026-12-10 the operator chose
"Close all 42" (Level 1 verification follow-up). See docs/decisions/ADR-0018-level1-remediation-and-post-collection-foundation-rules.md.

What it changes: for each ACTIVE record, status ACTIVE -> CLOSED and record_sha256 recomputed with
m3_gate.record_sha256 — exactly how level1_groundwater/nationwide_package.py closes a record. No other field, no
record added or removed, no checkpoint, queue or raw file touched. The register keeps its on-disk format
(indent=1, sorted keys, CRLF), so the Git diff shows only status and record_sha256 lines.

Refuses unless: no groundwater run is RUNNING in the checkpoint (read with immutable=1, never written), the
groundwater lock's process is not a live owner, and the register loads without problems before and after.
A copy of the register is written to logs/level1/ first.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from level1_groundwater.src import m3_gate as gate  # noqa: E402
from tools.level1_abandon_run_477 import lock_info, lock_owner_alive  # noqa: E402

REGISTER = ROOT / "config" / "m3_authorizations.json"
CHECKPOINT = ROOT / "data" / "checkpoints" / "groundwater.sqlite"
IST = timezone(timedelta(hours=5, minutes=30))


def dump(doc: dict) -> str:
    """The register's on-disk format: json indent=1, sorted keys, CRLF line endings, trailing newline."""
    return json.dumps(doc, indent=1, sort_keys=True).replace("\n", "\r\n") + "\r\n"


def running_runs(checkpoint: Path = CHECKPOINT) -> list:
    if not checkpoint.is_file():
        return []
    con = sqlite3.connect(checkpoint.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        return con.execute("SELECT run_id FROM runs WHERE status='RUNNING'").fetchall()
    finally:
        con.close()


def close_all(doc: dict) -> list[str]:
    closed = []
    for r in doc["records"]:
        if r.get("status") == gate.ACTIVE:
            r["status"] = gate.CLOSED
            r["record_sha256"] = gate.record_sha256(r)
            closed.append(r["authorization_id"])
    return closed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    alive, why = lock_owner_alive(*lock_info())
    print(f"groundwater lock: {why}")
    if alive:
        print("REFUSED: a groundwater collector may be running")
        return 2
    runs = running_runs()
    if runs:
        print(f"REFUSED: RUNNING groundwater run(s) in the checkpoint: {runs}")
        return 2
    records, problems = gate.load_register(REGISTER)
    if problems:
        print(f"REFUSED: register problems before the change: {problems}")
        return 2
    text = REGISTER.read_text(encoding="utf-8")
    doc = json.loads(text)
    if dump(doc) != REGISTER.read_bytes().decode("utf-8"):
        print("REFUSED: register is not in the expected on-disk format; refusing to rewrite it")
        return 2
    closed = close_all(doc)
    print(f"ACTIVE records to close: {len(closed)}")
    for aid in closed:
        print(f"  {aid}")
    if a.dry_run or not closed:
        print("dry run: no change" if a.dry_run else "nothing to close")
        return 0
    stamp = datetime.now(IST).strftime("%Y%m%dT%H%M%S")
    backup = ROOT / "logs" / "level1" / f"m3_authorizations_before_close_{stamp}.json.log"
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REGISTER, backup)
    before_sha = hashlib.sha256(REGISTER.read_bytes()).hexdigest()
    tmp = REGISTER.with_suffix(".json.tmp")
    tmp.write_bytes(dump(doc).encode("utf-8"))
    os.replace(tmp, REGISTER)
    records, problems = gate.load_register(REGISTER)
    active = [r["authorization_id"] for r in records if r.get("status") == gate.ACTIVE]
    bad = {r["authorization_id"]: gate.validate_record(r) for r in records if gate.validate_record(r)}
    print(json.dumps({"closed": len(closed), "register_backup": str(backup.relative_to(ROOT)),
                      "register_sha256_before": before_sha,
                      "register_sha256_after": hashlib.sha256(REGISTER.read_bytes()).hexdigest(),
                      "active_after": active, "load_problems": problems, "invalid_records": bad}, indent=1))
    return 0 if not (active or problems or bad) else 1


if __name__ == "__main__":
    sys.exit(main())
