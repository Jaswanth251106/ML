"""Shared M3 test support: the data/ tree guard and gate fixtures. Test-only; no network.

``DataTreeGuard`` snapshots the real project ``data/`` tree (paths, sizes, modification times) before a
test module runs and fails the module if anything under it changed, or if ``data/audit/m3/plan`` exists.
This is the regression guard for the earlier accidental ``data/audit/m3/plan`` write: every M3 test
must work in temporary folders under ``logs/`` (``Workspace``) or a stand-in project root.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from level1_groundwater.src import m3_gate as gate
from level1_groundwater.src.config import PROJECT_ROOT

PROJECT_OK = {"current_milestone": "M3",
              "milestones": [{"id": "M2", "status": "COMPLETED"}, {"id": "M3", "status": "IN PROGRESS"}]}
PREFLIGHT_OK = {"decision": "PROCEED"}


def data_tree_snapshot(root: Path = PROJECT_ROOT / "data") -> dict[str, tuple[int, int]]:
    snap = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for n in sorted(filenames):
            p = Path(dirpath) / n
            st = p.stat()
            snap[p.relative_to(root).as_posix()] = (st.st_size, st.st_mtime_ns)
        snap.setdefault(Path(dirpath).relative_to(root).as_posix() + "/", (0, 0))
    return snap


class DataTreeGuard:
    def __init__(self) -> None:
        self.before: dict | None = None

    def start(self) -> None:
        self.before = data_tree_snapshot()

    def check(self) -> None:
        after = data_tree_snapshot()
        problems = []
        # Since the authorized live Phase A run 1 (2026-12-03) data/audit/m3/discovery legitimately exists, so
        # the absolute check is narrowed to the original regression target; the snapshot diff below still
        # fails on any test write anywhere under data/ (including data/audit/m3).
        if (PROJECT_ROOT / "data" / "audit" / "m3" / "plan").exists():
            problems.append("data/audit/m3/plan exists: an M3 test or tool wrote planning output into the real data tree")
        added = sorted(set(after) - set(self.before or {}))
        removed = sorted(set(self.before or {}) - set(after))
        changed = sorted(k for k in set(after) & set(self.before or {}) if after[k] != self.before[k])
        for label, items in (("added", added), ("removed", removed), ("changed", changed)):
            if items:
                problems.append(f"data/ {label}: {items[:10]}")
        if problems:
            raise AssertionError("real data/ tree modified during M3 tests: " + "; ".join(problems))


def active_record(authorization_id: str, phase: str, checkpoint: Path | str, max_requests: int, per_run_limit: int,
                  endpoints: list[str], task_ids: list[str] | None = None, scope_id: str | None = None) -> dict:
    """An ACTIVE authorization record for tests only (the real register stays absent / inactive)."""
    scope = {"task_ids": list(task_ids)} if task_ids is not None else {"scope_id": scope_id}
    r = gate.draft_record(authorization_id, phase, str(checkpoint), max_requests, per_run_limit, endpoints, scope)
    r.update(status=gate.ACTIVE, authorized_by="offline-test-fixture", authorized_date="2026-12-02")
    r["record_sha256"] = gate.record_sha256(r)
    return r


def add_tagged_attempts(checkpoint: Path, command: str, n: int, kind: str = "master_districts") -> None:
    """Append ``n`` synthetic ledger rows under a run tagged ``command`` (temporary test checkpoints only)."""
    con = sqlite3.connect(checkpoint)
    with con:
        cur = con.execute("INSERT INTO runs (command, profile, started_utc, status) VALUES (?,?,?,?)",
                          (command, "collection", "2026-12-02T00:00:00Z", "COMPLETED"))
        run_id = cur.lastrowid
        start = con.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
        for i in range(n):
            con.execute("INSERT INTO attempts (attempt_uid, run_id, source_id, kind, method, url, requested_utc, "
                        "classification, meta_rel, meta_sha256) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (f"test_{run_id}_{start + i}", run_id, "india-wris", kind, "POST", "https://example.invalid/x",
                         "2026-12-02T00:00:00Z", "API_ERROR", "x.meta.json", "0" * 64))
    con.close()


def live_send_decision(phase: str = "D", max_sendable: int = 5, authorization_id: str = "M3-T-LIVE",
                       checkpoint: str = "offline-test.sqlite") -> "gate.GateDecision":
    """An allowed gate decision for exercising the real transport offline (the opener or socket is patched).

    Only for tests that patch ``m3_gate.M2_GATE_INTEGRATION`` (see ``integration_enabled``); the production
    flag stays False and the real register stays absent.
    """
    ids = ("offline-window-1",) if phase in ("C", "D") else ()
    return gate.GateDecision(allowed=True, reasons=(), phase=phase, authorization_id=authorization_id,
                             checkpoint=checkpoint, run_tag=gate.run_tag(phase, authorization_id),
                             max_sendable=max_sendable, checkpoint_ceiling=max_sendable,
                             scope_id=gate.scope_hash(ids) if ids else None, authorized_window_ids=ids)


def integration_enabled():
    """Patch the production flag on for one offline test (never written to m3_gate.py)."""
    from unittest import mock
    return mock.patch.object(gate, "M2_GATE_INTEGRATION", True)
