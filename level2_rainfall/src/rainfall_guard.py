"""Read-only checks that keep rainfall collection away from the running groundwater collector.

Nothing here writes to groundwater files or signals any process. PID liveness uses the Win32 API
(OpenProcess + GetExitCodeProcess) because on Windows ``os.kill(pid, 0)`` would *terminate* the process.

Groundwater is considered active when any of these holds:
- a groundwater progress file says ``runner_state`` RUNNING (or similar) and its ``runner_pid`` is alive;
- a groundwater runner lock file names a live PID;
- a python process command line matches the groundwater scripts (same pattern the groundwater runner uses).

The rainfall collector also holds its own lock (``logs/rainfall_collection/collector.lock``) so that two
rainfall collectors never write one checkpoint.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

GROUNDWATER_CMD_RE = re.compile(
    r"m3_collect\.py\"?\s+(collect|plan|discover|export)|collect_groundwater\.py|collect_nationwide\.py")
ACTIVE_STATES = {"RUNNING", "STARTING", "COLLECTING", "WAITING"}


def pid_alive(pid: int) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        h = k32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() == 5           # ACCESS_DENIED: exists but not ours
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return True
            return code.value == 259                      # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)                                   # POSIX only: signal 0 is a liveness probe
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def python_command_lines() -> list[tuple[int, str]] | None:
    """(pid, command line) of python processes, or None if the scan is unavailable."""
    if sys.platform != "win32":
        return None
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
          "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = []
    for line in r.stdout.splitlines():
        pid, _, cmd = line.partition("\t")
        if pid.strip().isdigit():
            out.append((int(pid), cmd))
    return out


def groundwater_activity(root: Path, guard: dict, scan_processes: bool = True) -> tuple[list[str], list[str]]:
    """Returns (reasons groundwater is active, informational notes). Empty reasons = finished/idle."""
    reasons, notes = [], []
    for rel in guard.get("progress_files", []):
        p = root / rel
        if not p.exists():
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            reasons.append(f"{rel}: unreadable ({exc}); cannot prove groundwater has finished")
            continue
        state, pid = str(doc.get("runner_state", "")), doc.get("runner_pid")
        if state.upper() in ACTIVE_STATES:
            if pid_alive(pid):
                reasons.append(f"{rel}: runner_state={state}, PID {pid} alive (updated {doc.get('updated_utc')})")
            else:
                notes.append(f"{rel}: runner_state={state} but PID {pid} is not running (stopped without "
                             f"updating its progress file)")
        else:
            notes.append(f"{rel}: runner_state={state or 'n/a'} (updated {doc.get('updated_utc')})")
    for rel in guard.get("lock_files", []):
        p = root / rel
        if p.exists():
            try:
                pid = json.loads(p.read_text(encoding="utf-8")).get("pid")
            except (OSError, ValueError):
                pid = None
            if pid_alive(pid):
                reasons.append(f"{rel}: held by live PID {pid}")
            else:
                notes.append(f"{rel}: present but PID {pid} not running (stale)")
    if scan_processes:
        procs = python_command_lines()
        if procs is None:
            notes.append("process scan unavailable; relied on progress and lock files")
        else:
            for pid, cmd in procs:
                if pid != os.getpid() and GROUNDWATER_CMD_RE.search(cmd):
                    reasons.append(f"groundwater process PID {pid}: {cmd.strip()[:160]}")
    return reasons, notes


class LockBusy(RuntimeError):
    pass


class RainfallLock:
    """Single-writer lock for the rainfall checkpoint (stale locks from dead PIDs are taken over)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.held = False

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    pid = json.loads(self.path.read_text(encoding="utf-8")).get("pid")
                except (OSError, ValueError):
                    pid = None
                if pid != os.getpid() and pid_alive(pid):
                    raise LockBusy(f"another rainfall collector (PID {pid}) holds {self.path}")
                self.path.unlink(missing_ok=True)          # stale: its process is gone
                continue
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"pid": os.getpid(), "started_utc": datetime.now(timezone.utc).isoformat()}, fh)
            self.held = True
            return
        raise LockBusy(f"could not acquire {self.path}")

    def release(self) -> None:
        if self.held:
            self.path.unlink(missing_ok=True)
            self.held = False
