"""Level 1 — record groundwater run 477 as ABANDONED (operator decision V3-D7, Option C).

    .venv\\Scripts\\python.exe -B tools\\level1_abandon_run_477.py --dry-run
    .venv\\Scripts\\python.exe -B tools\\level1_abandon_run_477.py --apply

Changes exactly one row: runs.run_id = 477 (status RUNNING -> ABANDONED, ended_utc set, notes set).
Nothing else is changed: windows (incl. the RETRY_PENDING / IN_PROGRESS / PARTIAL ones), attempts, pages, errors,
status_history, the raw archive and the stale lock file are all preserved as collection evidence.
The run is not resumed and no request is sent. Refuses unless:
- the row is still RUNNING with ended_utc NULL,
- the lock file's PID is not a live process, and
- a validated Level 1 backup holding this checkpoint exists (data_backup/*/backup_manifest.json).
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "checkpoints" / "groundwater.sqlite"
LOCK = DB.with_name(DB.name + ".lock")
RUN_ID = 477
NEW_STATUS = "ABANDONED"
NOTE = ("ABANDONED by operator decision V3-D7 Option C (Jaswanth, operator; recorded 2026-12-10 IST in Level 1). "
        "Gap retry interrupted ~2026-12-10T04:22Z when the owning session ended; lock PID 16052 dead. Not resumed. "
        "Windows left exactly as found (RETRY_PENDING/IN_PROGRESS/PARTIAL kept as evidence). Step 4 pins "
        "reconciled_five_state_v1_20261209_v1. See docs/handoffs/LEVEL1_RUN_477_ABANDONED.md.")


def process_start_utc(pid: int) -> datetime | None:
    """Start time of a live process, or None if no such process. Windows only (the project platform);
    elsewhere a live PID is reported with an unknown start time, which the caller treats as a possible owner."""
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return datetime.min.replace(tzinfo=timezone.utc)   # unknown start: treated as a possible owner
        except OSError:
            return None
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        code = wintypes.DWORD()
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:  # STILL_ACTIVE
            return None
        c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
        if not k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
            return datetime.min.replace(tzinfo=timezone.utc)
        ticks = (c.dwHighDateTime << 32) | c.dwLowDateTime          # 100 ns since 1601-01-01 UTC
        return datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=ticks // 10)
    finally:
        k32.CloseHandle(h)


def lock_info() -> tuple[int | None, datetime | None]:
    if not LOCK.is_file():
        return None, None
    pid = acquired = None
    for part in LOCK.read_text(encoding="utf-8", errors="replace").split():
        if part.startswith("pid="):
            pid = int(part[4:])
        elif part.startswith("acquired="):
            acquired = datetime.fromisoformat(part[9:].replace("Z", "+00:00"))
    return pid, acquired


def lock_owner_alive(pid: int | None, acquired: datetime | None) -> tuple[bool, str]:
    """True if the lock's process may still own the checkpoint. A live process that started after the lock was
    acquired cannot be the owner: Windows reuses PIDs."""
    if pid is None:
        return False, "no lock file"
    started = process_start_utc(pid)
    if started is None:
        return False, f"PID {pid} not running"
    if acquired is not None and started > acquired:
        return False, f"PID {pid} reused: current process started {started.isoformat()} after lock {acquired.isoformat()}"
    return True, f"PID {pid} alive and started {started.isoformat()} (lock acquired {acquired})"


def backup_has_checkpoint() -> str | None:
    for m in sorted((ROOT / "data_backup").glob("*/backup_manifest.json")):
        man = json.loads(m.read_text(encoding="utf-8"))
        if man.get("all_integrity_ok") and man.get("all_row_counts_match") and any(
                d["backup_file"] == DB.name and d["integrity_ok"] and d["row_counts_match"] for d in man["databases"]):
            return str(m.parent)
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    pid, acquired = lock_info()
    alive, why = lock_owner_alive(pid, acquired)
    print(f"lock: {why}")
    if alive:
        print("REFUSED: the lock's process may still own the checkpoint")
        return 2
    backup = backup_has_checkpoint()
    if not backup:
        print("REFUSED: no validated Level 1 backup containing groundwater.sqlite")
        return 2
    con = sqlite3.connect(DB)
    try:
        row = con.execute("SELECT status, ended_utc FROM runs WHERE run_id=?", (RUN_ID,)).fetchone()
        windows_before = con.execute("SELECT status, COUNT(*) FROM windows GROUP BY status ORDER BY status").fetchall()
        print(f"run {RUN_ID}: {row}; backup {backup}")
        print(f"window statuses (unchanged by this tool): {windows_before}")
        if row is None or row[0] != "RUNNING" or row[1] is not None:
            print(f"REFUSED: run {RUN_ID} is not an open RUNNING run")
            return 2
        if a.dry_run:
            print("dry run: no change")
            return 0
        ended = datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
        with con:
            cur = con.execute("UPDATE runs SET status=?, ended_utc=?, notes=? "
                              "WHERE run_id=? AND status='RUNNING' AND ended_utc IS NULL",
                              (NEW_STATUS, ended, NOTE, RUN_ID))
            if cur.rowcount != 1:
                raise RuntimeError(f"expected to update 1 row, updated {cur.rowcount}")
        after = con.execute("SELECT run_id, status, ended_utc FROM runs WHERE run_id=?", (RUN_ID,)).fetchone()
        windows_after = con.execute("SELECT status, COUNT(*) FROM windows GROUP BY status ORDER BY status").fetchall()
        if windows_after != windows_before:
            raise RuntimeError("window statuses changed unexpectedly")
        print(f"recorded: {after}; windows unchanged: {windows_after == windows_before}")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    sys.exit(main())
