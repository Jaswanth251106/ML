"""M3 recovery for damaged historical windows (compatible with M2 Revision 7). No network, no repair.

M2 Revision 7 keeps a window whose archived evidence conflicts (identity, request, ownership,
unreadable or contradictory totals) in REVIEW_REQUIRED for ever: requeue and restart re-derive the
conflict from the archive. This module is the safe way forward (ADR-0014 D5):

1. ``diagnose``         read-only diagnostic bundle of one window: its row, page receipts, every ledger
                        attempt, recorded errors, the shared validator's findings (``window_issues``,
                        deep) and ``advertised_constraints`` summary, and an inventory of every archive
                        file of the window with its sha256. Nothing in the checkpoint or archive changes.
2. ``write_bundle``     stores the bundle as a new file (never overwritten) and returns its sha256.
3. ``append_decision``  an explicit operator decision, appended to a hash-chained JSONL log
                        (``prev_entry_sha256`` + ``entry_sha256``). Allowed actions:
                        ``RECOLLECT_IN_ROUND`` (collect the window's request again in revisit round R01..R99,
                        its own checkpoint and raw folder, under a NEW phase D authorization) and
                        ``KEEP_UNRESOLVED``. There is no action that changes a status, deletes or
                        replaces evidence, or marks anything verified.
4. ``verify_log``       re-checks the chain, every entry hash, unique decision IDs and each cited bundle.
5. ``recollection_scope`` the WINDOW_LIST scope specification (``m3_data``) of every RECOLLECT decision
                        for a round, for the new authorization. The original window stays
                        REVIEW_REQUIRED in the original checkpoint; its evidence stays where it is.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from . import m3_paths
from . import m3_planning as mp
from . import m3_revisit as rv
from .checkpoint import Checkpoint
from .evidence import advertised_constraints, window_issues

RECOVERY_VERSION = "level1_groundwater m3-recovery 0.1.0"
LOG_SCHEMA = "aquaviz-m3-recovery-decision-1"
RECOLLECT, KEEP = "RECOLLECT_IN_ROUND", "KEEP_UNRESOLVED"
ACTIONS = (RECOLLECT, KEEP)
RECOVERABLE_STATUSES = ("REVIEW_REQUIRED", "FAILED", "BLOCKED")
GENESIS = "0" * 64


class RecoveryError(RuntimeError):
    pass


def _sha(obj) -> str:
    return hashlib.sha256(mp.canonical_json(obj).encode("utf-8")).hexdigest()


def _file_sha(p: Path) -> str | None:
    try:
        return mp.file_sha256(p)
    except OSError:
        return None


# ----------------------------------------------------------------------------- diagnosis
def diagnose(checkpoint: Path, cfg, archive, window_id: str, now: datetime) -> dict:
    """Read-only diagnostic bundle of one window (checkpoint opened read-only; files only read)."""
    cp_path = Path(checkpoint)
    before = mp.file_sha256(cp_path)
    empty_confirm = int(cfg.collection["empty_confirm_attempts"])
    with Checkpoint(cp_path, readonly=True) as cp:
        w = cp.con.execute("SELECT * FROM windows WHERE window_id=?", (window_id,)).fetchone()
        if w is None:
            raise RecoveryError(f"no window {window_id} in {cp_path}")
        pages = [dict(p) for p in cp.con.execute("SELECT * FROM pages WHERE window_id=? ORDER BY page", (window_id,))]
        attempts = [dict(a) for a in cp.con.execute("SELECT * FROM attempts WHERE window_id=? ORDER BY attempt_id",
                                                     (window_id,))]
        errors = [dict(e) for e in cp.con.execute("SELECT * FROM errors WHERE window_id=? ORDER BY error_id",
                                                  (window_id,))]
        issues = [{"code": i.code, "page": i.page, "detail": i.detail}
                  for i in window_issues(cp, archive, w, empty_confirm, deep=True)]
        try:
            constraints = advertised_constraints(cp, archive, window_id, int(w["page_size"])).summary()
        except Exception as exc:                                  # noqa: BLE001 - recorded, never hidden
            constraints = {"error": f"{type(exc).__name__}: {exc}"}
        children = [r[0] for r in cp.con.execute("SELECT window_id FROM windows WHERE parent_window_id=?", (window_id,))]
    files = []
    base = Path(archive.root)
    if base.is_dir():
        for kind_dir in sorted((base / "responses").glob("*")) if (base / "responses").is_dir() else []:
            d = kind_dir / window_id
            if d.is_dir():
                for f in sorted(d.iterdir()):
                    files.append({"path": f.relative_to(base).as_posix(), "bytes": f.stat().st_size,
                                  "sha256": _file_sha(f)})
    if mp.file_sha256(cp_path) != before:
        raise RecoveryError("the checkpoint changed while it was diagnosed (a writer is active); diagnose again")
    bundle = {"schema": "aquaviz-m3-recovery-bundle-1", "recovery_version": RECOVERY_VERSION,
              "generated_utc": now.astimezone(timezone.utc).isoformat(), "checkpoint": str(cp_path),
              "checkpoint_sha256": before, "window": dict(w), "child_windows": children, "pages": pages,
              "attempts": attempts, "errors": errors, "validator_issues": issues,
              "advertised_constraints": constraints, "archive_files": files,
              "recoverable": w["status"] in RECOVERABLE_STATUSES,
              "note": "diagnostic only: nothing was changed; the window keeps its status and evidence"}
    return bundle


def write_bundle(bundle: dict, out_dir: Path, project_cfg: dict, project_root: Path = m3_paths.PROJECT_ROOT) -> dict:
    text = json.dumps(bundle, indent=1, sort_keys=True, default=str) + "\n"
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    name = f"bundle_{bundle['window']['window_id']}_{sha[:16]}.json"
    target = m3_paths.guard_m3_write(Path(out_dir) / name, project_cfg, project_root)
    if target.exists():
        raise RecoveryError(f"refusing to overwrite {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".partial")
    tmp.write_bytes(text.encode("utf-8"))            # bytes: the recorded sha256 is the file's (no newline translation)
    os.replace(tmp, target)
    return {"path": str(target), "sha256": sha}


# ----------------------------------------------------------------------------- decision log
def read_log(path: Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except ValueError as exc:
            raise RecoveryError(f"decision log line {n} is not JSON: {exc}") from exc
    return out


def verify_log(path: Path, project_root: Path = m3_paths.PROJECT_ROOT) -> list[str]:
    """Problems of the decision log (empty list = intact): chain, hashes, unique IDs, cited bundles."""
    try:
        entries = read_log(path)
    except RecoveryError as exc:
        return [str(exc)]
    probs, prev, seen = [], GENESIS, set()
    for i, e in enumerate(entries, 1):
        if not isinstance(e, dict) or e.get("schema") != LOG_SCHEMA:
            probs.append(f"entry {i}: not a {LOG_SCHEMA} entry")
            continue
        if e.get("prev_entry_sha256") != prev:
            probs.append(f"entry {i}: chain broken (prev_entry_sha256 does not match entry {i - 1})")
        body = {k: v for k, v in e.items() if k != "entry_sha256"}
        if e.get("entry_sha256") != _sha(body):
            probs.append(f"entry {i}: entry_sha256 does not match its content (edited entry)")
        if e.get("decision_id") in seen:
            probs.append(f"entry {i}: duplicate decision_id {e.get('decision_id')}")
        seen.add(e.get("decision_id"))
        b = e.get("bundle_path")
        bp = Path(b) if b and Path(b).is_absolute() else Path(project_root) / (b or "")
        if not b or _file_sha(bp) != e.get("bundle_sha256"):
            probs.append(f"entry {i}: cited bundle missing or changed ({b})")
        prev = e.get("entry_sha256")
    return probs


def append_decision(log_path: Path, *, decision_id: str, bundle_path: Path, action: str, decided_by: str,
                    reason: str, now: datetime, target_round: str | None = None, project_cfg: dict,
                    project_root: Path = m3_paths.PROJECT_ROOT) -> dict:
    """Append one operator decision. Validates the bundle, the action and the existing chain first."""
    if not (isinstance(decision_id, str) and re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", decision_id)):
        raise RecoveryError("decision_id must be 3-64 characters of A-Z a-z 0-9 _ . -")
    if action not in ACTIONS:
        raise RecoveryError(f"action must be one of {ACTIONS} (no action changes a status or evidence)")
    if not (isinstance(decided_by, str) and decided_by.strip() and isinstance(reason, str) and reason.strip()):
        raise RecoveryError("decided_by and reason are required")
    probs = verify_log(log_path, project_root)
    if probs:
        raise RecoveryError("the decision log is not intact; nothing appended: " + "; ".join(probs))
    entries = read_log(log_path)
    if any(e.get("decision_id") == decision_id for e in entries):
        raise RecoveryError(f"decision_id {decision_id} already used")
    bp = Path(bundle_path)
    bundle_bytes = bp.read_bytes()
    bundle = json.loads(bundle_bytes.decode("utf-8"))
    w = bundle.get("window") or {}
    if w.get("status") not in RECOVERABLE_STATUSES:
        raise RecoveryError(f"window {w.get('window_id')} is {w.get('status')}: only {RECOVERABLE_STATUSES} windows "
                            "can be recovered (a verified window is never re-collected this way)")
    if action == RECOLLECT:
        if rv.round_number(target_round or "") < 1:
            raise RecoveryError("recollection runs in a revisit round R01..R99 with its own checkpoint, never R00")
    elif target_round is not None:
        raise RecoveryError("KEEP_UNRESOLVED takes no target round")
    try:
        rel = bp.resolve().relative_to(Path(project_root).resolve()).as_posix()
    except ValueError:
        rel = str(bp.resolve())
    entry = {"schema": LOG_SCHEMA, "recovery_version": RECOVERY_VERSION, "decision_id": decision_id,
             "decided_utc": now.astimezone(timezone.utc).isoformat(), "decided_by": decided_by.strip(),
             "reason": reason.strip(), "action": action, "target_round": target_round,
             "window_id": w["window_id"], "original_checkpoint": bundle.get("checkpoint"),
             "original_checkpoint_sha256": bundle.get("checkpoint_sha256"), "original_status": w["status"],
             "request": [w["state_name"], w["district_name"], w["agency_name"], w["start_date"], w["end_exclusive"]],
             "bundle_path": rel, "bundle_sha256": hashlib.sha256(bundle_bytes).hexdigest(),
             "requires": ("a new phase D authorization for the round's checkpoint; the original window stays "
                          "unresolved and its evidence is kept" if action == RECOLLECT else "nothing"),
             "prev_entry_sha256": entries[-1]["entry_sha256"] if entries else GENESIS}
    entry["entry_sha256"] = _sha(entry)
    target = m3_paths.guard_m3_write(Path(log_path), project_cfg, project_root)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "a", encoding="utf-8", newline="\n") as f:     # append-only
        f.write(json.dumps(entry, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())
    return entry


def recollection_scope(log_path: Path, round_id: str, project_root: Path = m3_paths.PROJECT_ROOT) -> dict:
    """The WINDOW_LIST scope specification for every RECOLLECT decision of ``round_id`` (intact log only)."""
    probs = verify_log(log_path, project_root)
    if probs:
        raise RecoveryError("the decision log is not intact: " + "; ".join(probs))
    rv.round_number(round_id)
    chosen = [e for e in read_log(log_path) if e["action"] == RECOLLECT and e["target_round"] == round_id]
    if not chosen:
        raise RecoveryError(f"no RECOLLECT decision targets {round_id}")
    keys = sorted({tuple(e["request"]) for e in chosen})
    return {"source": "WINDOW_LIST", "origin": "RECOVERY", "revisit_round": round_id,
            "windows": [list(k) for k in keys],
            "evidence_sha256": _sha(sorted(e["entry_sha256"] for e in chosen)),
            "decisions": [e["decision_id"] for e in chosen]}
