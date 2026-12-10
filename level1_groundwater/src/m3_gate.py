"""M3 live-execution gate (fail closed). Read-only: it evaluates, it never sends or writes.

A live M3 phase may start only when **every** condition below holds; the decision lists every failed
condition, never just the first:

1. ``max_requests`` is a positive integer (missing, ``None``, ``0``, a bool or a string is refused:
   a missing value never means "unlimited").
2. An authorization ID is given and appears **exactly once** in the durable authorization register
   (``config/m3_authorizations.json``; absent file = nothing authorized). The record is ``ACTIVE``,
   its content hash matches (an edited record is refused), and it carries who authorized it and when.
3. The record's phase equals the requested phase, and every endpoint the phase will call is one the
   record names and one the phase allows (A: state and district lists; B: agency lists; C/D: data).
4. The record names this checkpoint; neither the checkpoint (by path or recorded profile) nor the
   profile is the M2 sample. The M2 sample budget (30/30, closed) is never reused.
5. Scope: every task the invocation would send is inside the record's authorized scope (task IDs for
   discovery phases, the manifest ``scope_id`` for data phases). New work found later (e.g. a state
   added by the refreshed state list) needs a new authorization.
6. Budget, from the durable ledger: requests already charged to this authorization (attempts of runs
   tagged with its ID) plus ``max_requests`` must not exceed the record's cap; ``max_requests`` must
   not exceed the record's per-run limit; and the checkpoint's whole ledger must stay within the sum
   of all ACTIVE authorizations for it (attempts from untagged runs count too).
7. Milestones: M2 COMPLETED and M3 IN PROGRESS in ``config/project.json``.
8. Disk preflight decided PROCEED (or PROCEED_WITH_OPERATOR_APPROVAL).
9. **Integration verified**: the collector integration (IR-1 to IR-3: decision-bound client, discovery
   only through the M3 driver, IST date policy) is applied (2026-12-03, ADR-0014) but not yet
   independently verified. Until a separate verification session approves it and the user authorizes
   live work, ``M2_GATE_INTEGRATION`` is False and **every** live decision is refused with
   ``BLOCKED_BY_M2_INTEGRATION``. Tests flip it with ``mock.patch`` only, against fake transports.

The resulting ``GateDecision`` gives the M3 discovery driver its two budgets: the checkpoint-wide
cumulative ceiling (``profile_budget`` of ``WrisClient``) and the invocation ceiling.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable

from . import m3_planning as mp
from . import m3_preflight as pre
from .config import PROJECT_ROOT

# Flipped only in a reviewed change after independent verification of the collector integration (ADR-0014)
# and the user's authorization of live M3 work. Enabled 2026-12-03 by the user's explicit decision for M3
# Phase A, after the focused pre-live review (docs/milestone_reports/M3_prelive_independent_review_
# 20261203T105208.md). Every live send still needs an allowed decision from an ACTIVE register record.
M2_GATE_INTEGRATION = True
M2_INTEGRATION_BLOCK = ("BLOCKED_BY_M2_INTEGRATION: live M3 execution is disabled until the applied collector "
                        "integration (ADR-0014) is independently verified and the user enables it in a reviewed "
                        "change")

AUTH_REGISTER = PROJECT_ROOT / "config" / "m3_authorizations.json"
REGISTER_SCHEMA = "aquaviz-m3-authorizations-1"
ACTIVE, DRAFT, REVOKED, CLOSED = "ACTIVE", "DRAFT", "REVOKED", "CLOSED"
PHASES = ("A", "B", "C", "D")
PHASE_ENDPOINTS = {"A": frozenset({mp.KIND_STATES, mp.KIND_DISTRICTS}), "B": frozenset({mp.KIND_AGENCIES}),
                   "C": frozenset({"data"}), "D": frozenset({"data"})}
RECORD_FIELDS = ("authorization_id", "phase", "status", "checkpoint", "max_requests", "per_run_limit",
                 "endpoints", "scope", "authorized_by", "authorized_date", "record_sha256")


def run_tag(phase: str, authorization_id: str) -> str:
    """The ``runs.command`` value of every run spending this authorization (how spending is attributed)."""
    return f"m3-{phase}:{authorization_id}"


def record_sha256(record: dict) -> str:
    """Content hash of an authorization record (all fields except ``record_sha256`` itself)."""
    body = {k: v for k, v in record.items() if k != "record_sha256"}
    return hashlib.sha256(mp.canonical_json(body).encode("utf-8")).hexdigest()


def scope_hash(window_ids: Iterable[str]) -> str:
    """The manifest scope ID of a set of window IDs (identical to ``m3_planning.build_manifest``'s scope_id)."""
    return hashlib.sha256("\n".join(sorted(set(window_ids))).encode()).hexdigest()


def _pos_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


# ---- Transmission boundary (ADR-0015). The live HTTPS transport (the transport module) calls
# ``transmission_problems`` immediately before every real-network send, so no CLI route, profile,
# configuration file or checkpoint can put a request on the wire without an allowed M3 gate decision.
# The source host and endpoint paths are pinned here, in code, and not read from the editable configuration.
SOURCE_HOSTS = frozenset({"indiawris.gov.in"})
ENDPOINT_PATHS = {mp.KIND_STATES: "/masterState/StateList", mp.KIND_DISTRICTS: "/masterDistrict/getDistrictbyState",
                  mp.KIND_AGENCIES: "/masterAgency/AgencyListInAnyCase", "data": "/Dataset/Ground Water Level"}
NO_LIVE_AUTHORIZATION = ("NOT_AUTHORIZED: a live India-WRIS request needs an allowed M3 gate decision "
                         "(m3_collect.py with an ACTIVE authorization)")


def transmission_problems(decision, host: str, path: str) -> list[str]:
    """Why ``decision`` cannot authorize one real-network request to ``host`` + ``path`` (empty: it can).

    Checked by the transport at send time, behind m3_gate.evaluate and the collector's checks. It needs the
    integration flag, an allowed GateDecision for phase A-D with positive budgets and its own run tag (data
    phases: window IDs hashing to the authorized scope), a pinned source host and an endpoint of that phase.
    The per-invocation send ceiling (``max_sendable``) is counted by the transport itself.
    """
    p: list[str] = []
    if M2_GATE_INTEGRATION is not True:
        p.append(M2_INTEGRATION_BLOCK)
    if not isinstance(decision, GateDecision):
        return p + [NO_LIVE_AUTHORIZATION + (": none was supplied" if decision is None
                                             else f": got {type(decision).__name__}")]
    if not decision.allowed:
        p.append("the M3 gate decision is not allowed")
    if decision.phase not in PHASES:
        p.append(f"the decision's phase {decision.phase!r} is not an M3 phase")
    if not (_pos_int(decision.max_sendable) and _pos_int(decision.checkpoint_ceiling)):
        p.append("the decision carries no positive request budget")
    if decision.phase in PHASES and decision.run_tag != run_tag(decision.phase, decision.authorization_id or ""):
        p.append("the decision's run tag does not match its phase and authorization")
    if decision.phase in ("C", "D") and (not decision.authorized_window_ids
                                         or scope_hash(decision.authorized_window_ids) != decision.scope_id):
        p.append("the decision's authorized window IDs do not hash to its authorized scope")
    if host not in SOURCE_HOSTS:
        p.append(f"host {host!r} is not the pinned India-WRIS source host")
    allowed = sorted(ENDPOINT_PATHS[k] for k in PHASE_ENDPOINTS.get(decision.phase, ()))
    if path not in allowed:
        p.append(f"endpoint {path!r} is not authorized for phase {decision.phase!r} ({allowed})")
    return p


def load_register(path: Path = AUTH_REGISTER) -> tuple[list[dict], list[str]]:
    """Authorization records and register-level problems. A missing file is an empty register."""
    p = Path(path)
    if not p.exists():
        return [], []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [], [f"authorization register unreadable: {type(exc).__name__}: {exc}"]
    if not isinstance(raw, dict) or raw.get("schema") != REGISTER_SCHEMA or not isinstance(raw.get("records"), list):
        return [], [f"authorization register must be {{'schema': {REGISTER_SCHEMA!r}, 'records': [...]}}"]
    return [r for r in raw["records"] if isinstance(r, dict)], []


def validate_record(r: dict) -> list[str]:
    probs = []
    missing = [f for f in RECORD_FIELDS if f not in r]
    if missing:
        probs.append(f"missing fields {missing}")
    if not isinstance(r.get("authorization_id"), str) or not r.get("authorization_id", "").strip():
        probs.append("authorization_id must be a non-empty string")
    if r.get("phase") not in PHASES:
        probs.append(f"phase must be one of {PHASES}")
    if r.get("status") not in (ACTIVE, DRAFT, REVOKED, CLOSED):
        probs.append("status must be ACTIVE, DRAFT, REVOKED or CLOSED")
    if not _pos_int(r.get("max_requests")):
        probs.append(f"max_requests must be a positive integer, got {r.get('max_requests')!r}")
    if not _pos_int(r.get("per_run_limit")):
        probs.append(f"per_run_limit must be a positive integer, got {r.get('per_run_limit')!r}")
    elif _pos_int(r.get("max_requests")) and r["per_run_limit"] > r["max_requests"]:
        probs.append("per_run_limit exceeds max_requests")
    eps = r.get("endpoints")
    if not isinstance(eps, list) or not eps or not all(isinstance(e, str) for e in eps):
        probs.append("endpoints must be a non-empty list of endpoint kinds")
    elif r.get("phase") in PHASE_ENDPOINTS and not set(eps) <= PHASE_ENDPOINTS[r["phase"]]:
        probs.append(f"endpoints {sorted(set(eps) - PHASE_ENDPOINTS[r['phase']])} are not allowed in phase {r['phase']}")
    sc = r.get("scope")
    if not isinstance(sc, dict) or not (isinstance(sc.get("task_ids"), list) and sc["task_ids"]
                                        or isinstance(sc.get("scope_id"), str) and sc["scope_id"]):
        probs.append("scope must name task_ids (discovery) or a manifest scope_id (data)")
    elif "expected_state_codes" in sc:
        codes = sc["expected_state_codes"]
        if r.get("phase") != "A":
            probs.append("expected_state_codes is a phase A field")
        elif not (isinstance(codes, list) and codes and all(isinstance(c, str) and c.strip() for c in codes)
                  and len(set(codes)) == len(codes)):
            probs.append("expected_state_codes must be a non-empty list of distinct state-code strings")
    if not isinstance(r.get("checkpoint"), str) or not r.get("checkpoint"):
        probs.append("checkpoint must be a path string")
    if not isinstance(r.get("authorized_by"), str) or not r.get("authorized_by", "").strip():
        probs.append("authorized_by is required")
    if not isinstance(r.get("authorized_date"), str) or not r.get("authorized_date", "").strip():
        probs.append("authorized_date is required")
    if r.get("record_sha256") != record_sha256(r):
        probs.append("record_sha256 does not match the record content (edited or unsigned record)")
    return probs


def _cp_path(p: str | Path, project_root: Path) -> Path:
    q = Path(p)
    return q if q.is_absolute() else project_root / q


def _milestones(project_cfg: dict) -> dict:
    try:
        return {m["id"]: m.get("status") for m in project_cfg.get("milestones", [])}
    except (AttributeError, KeyError, TypeError):
        return {}


def ledger_usage(checkpoint: Path, tags: Iterable[str]) -> dict:
    """Attempts in the checkpoint's durable ledger: total, and per run tag. A missing file has none."""
    tags = list(tags)
    if not Path(checkpoint).is_file():
        return {"total": 0, "by_tag": {t: 0 for t in tags}, "exists": False}
    with mp.ReadOnlyRegistry(Path(checkpoint)) as reg:
        total = reg.con.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
        by = {t: reg.con.execute("SELECT COUNT(*) FROM attempts a JOIN runs r ON a.run_id = r.run_id "
                                 "WHERE r.command = ?", (t,)).fetchone()[0] for t in tags}
    return {"total": total, "by_tag": by, "exists": True}


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    reasons: tuple[str, ...]
    phase: str | None
    authorization_id: str | None
    checkpoint: str | None
    run_tag: str | None = None
    record_sha256: str | None = None
    max_sendable: int = 0                     # invocation ceiling (WrisClient invocation_budget)
    checkpoint_ceiling: int = 0               # cumulative ceiling (WrisClient profile_budget)
    used_by_authorization: int = 0
    used_in_checkpoint: int = 0
    authorized_task_ids: tuple[str, ...] = field(default_factory=tuple)
    expected_state_codes: tuple[str, ...] = field(default_factory=tuple)   # phase A drift reference (optional)
    scope_id: str | None = None                                            # phases C/D: the authorized manifest scope
    # phases C/D: the window IDs of that scope, attached by m3_collect after recomputing the scope from the
    # record (``scope_hash(authorized_window_ids) == scope_id``); the collector refuses any other window
    authorized_window_ids: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict:
        return asdict(self)


def evaluate(*, phase: str, authorization_id: str | None, max_requests, checkpoint: Path,
             profile_name: str, planned: Iterable[dict], project_cfg: dict, preflight: dict | None,
             register: tuple[list[dict], list[str]] | None = None, manifest_scope_id: str | None = None,
             forbidden_checkpoints: Iterable[Path] = (), project_root: Path = PROJECT_ROOT) -> GateDecision:
    """Evaluate every gate condition. ``planned``: the tasks this invocation may send (``task_id``, ``kind``)."""
    reasons: list[str] = []
    planned = list(planned)
    cp = Path(checkpoint)
    forbidden = [Path(f) for f in forbidden_checkpoints]
    if phase not in PHASES:
        reasons.append(f"unknown phase {phase!r}")
    if not _pos_int(max_requests):
        reasons.append(f"max_requests must be a positive integer for live M3 work, got {max_requests!r} "
                       "(missing never means unlimited)")
    records, reg_problems = register if register is not None else load_register()
    reasons += reg_problems
    rec = None
    if not (isinstance(authorization_id, str) and authorization_id.strip()):
        reasons.append("no authorization ID given")
    else:
        same = [r for r in records if r.get("authorization_id") == authorization_id]
        if not same:
            reasons.append(f"authorization {authorization_id!r} is not recorded in the durable register")
        elif len(same) > 1:
            reasons.append(f"authorization ID {authorization_id!r} is not unique in the register ({len(same)} records)")
        else:
            rec = same[0]
            probs = validate_record(rec)
            reasons += [f"authorization {authorization_id}: {p}" for p in probs]
            if rec.get("status") != ACTIVE:
                reasons.append(f"authorization {authorization_id} is {rec.get('status')}, not ACTIVE")
            if rec.get("phase") != phase:
                reasons.append(f"authorization {authorization_id} is for phase {rec.get('phase')!r}, not {phase!r}")
            if isinstance(rec.get("checkpoint"), str) and not mp._same_file(_cp_path(rec["checkpoint"], project_root), cp):
                reasons.append(f"authorization {authorization_id} names checkpoint {rec['checkpoint']!r}, not {cp}")
            if probs:
                rec = None if any("record_sha256" in p or "missing" in p for p in probs) else rec
    if profile_name == mp.SAMPLE_PROFILE or mp._is_sample_checkpoint(cp, forbidden):
        reasons.append("the M2 sample profile/checkpoint and its 30-request budget are closed; never used for M3")
    if rec is not None and phase in PHASE_ENDPOINTS:
        kinds = {t.get("kind") for t in planned}
        allowed_eps = set(rec.get("endpoints") or []) & PHASE_ENDPOINTS[phase]
        if not kinds <= allowed_eps:
            reasons.append(f"planned endpoint kinds {sorted(k for k in kinds - allowed_eps if k)} are outside the "
                           f"authorization's endpoints {sorted(allowed_eps)}")
        sc = rec.get("scope") or {}
        if phase in ("A", "B"):
            ids = set(sc.get("task_ids") or [])
            outside = [t.get("task_id") for t in planned if t.get("task_id") not in ids]
            if outside:
                reasons.append(f"{len(outside)} planned task(s) outside the authorized scope (new work needs a new "
                               f"authorization): {outside[:5]}")
        elif sc.get("scope_id") != manifest_scope_id:
            reasons.append(f"manifest scope {manifest_scope_id!r} != authorized scope {sc.get('scope_id')!r}")
    # budget from the durable ledger
    tag = run_tag(phase, authorization_id) if rec is not None else None
    try:
        usage = ledger_usage(cp, [tag] if tag else [])
    except (mp.PlanningError, sqlite3.Error) as exc:   # writer lock held, not a groundwater checkpoint, corrupt
        reasons.append(f"checkpoint ledger unreadable: {type(exc).__name__}: {exc}")
        usage = {"total": 0, "by_tag": {}, "exists": None}
    ceiling = 0
    used_auth = usage["by_tag"].get(tag, 0) if tag else 0
    if rec is not None and _pos_int(rec.get("max_requests")):
        actives = [r for r in records if r.get("status") == ACTIVE and not validate_record(r)
                   and isinstance(r.get("checkpoint"), str) and mp._same_file(_cp_path(r["checkpoint"], project_root), cp)]
        ceiling = sum(r["max_requests"] for r in actives)
        if _pos_int(max_requests):
            if used_auth + max_requests > rec["max_requests"]:
                reasons.append(f"budget insufficient: authorization {authorization_id} has {rec['max_requests'] - used_auth}"
                               f" of {rec['max_requests']} requests left, {max_requests} requested")
            if _pos_int(rec.get("per_run_limit")) and max_requests > rec["per_run_limit"]:
                reasons.append(f"max_requests {max_requests} exceeds the per-run limit {rec['per_run_limit']}")
            if usage["total"] + max_requests > ceiling:
                reasons.append(f"checkpoint ledger {usage['total']} + {max_requests} exceeds the sum of ACTIVE "
                               f"authorizations for it ({ceiling})")
    ms = _milestones(project_cfg)
    if ms.get("M2") != "COMPLETED":
        reasons.append(f"M2 is {ms.get('M2')!r}, not COMPLETED (independent verification required first)")
    if ms.get("M3") != "IN PROGRESS":
        reasons.append(f"M3 is {ms.get('M3')!r}, not IN PROGRESS")
    if not preflight or preflight.get("decision") not in pre.GO:
        reasons.append(f"disk preflight did not pass: {None if not preflight else preflight.get('decision')}")
    if not M2_GATE_INTEGRATION:
        reasons.append(M2_INTEGRATION_BLOCK)
    allowed = not reasons
    sendable = min(max_requests, rec["max_requests"] - used_auth, ceiling - usage["total"]) if allowed else 0
    return GateDecision(allowed=allowed, reasons=tuple(reasons), phase=phase, authorization_id=authorization_id,
                        checkpoint=str(cp), run_tag=tag if allowed else None,
                        record_sha256=rec.get("record_sha256") if rec else None,
                        max_sendable=sendable, checkpoint_ceiling=ceiling if allowed else 0,
                        used_by_authorization=used_auth, used_in_checkpoint=usage["total"],
                        authorized_task_ids=tuple(sorted((rec or {}).get("scope", {}).get("task_ids") or ()))
                        if allowed else (),
                        expected_state_codes=tuple(sorted((rec or {}).get("scope", {}).get("expected_state_codes") or ()))
                        if allowed else (),
                        scope_id=manifest_scope_id if allowed and phase in ("C", "D") else None)


def draft_record(authorization_id: str, phase: str, checkpoint: str, max_requests: int, per_run_limit: int,
                 endpoints: list[str], scope: dict, authorized_by: str = "", authorized_date: str = "") -> dict:
    """A DRAFT record (never ACTIVE). Activating it is the user's act: status ACTIVE, who, when, re-hash."""
    r = {"authorization_id": authorization_id, "phase": phase, "status": DRAFT, "checkpoint": checkpoint,
         "max_requests": max_requests, "per_run_limit": per_run_limit, "endpoints": sorted(endpoints),
         "scope": scope, "authorized_by": authorized_by, "authorized_date": authorized_date}
    r["record_sha256"] = record_sha256(r)
    return r


def register_path_is_absent_or_inactive(path: Path = AUTH_REGISTER) -> dict:
    """Status of the real register for reports: how many records, and how many ACTIVE (expected 0 now)."""
    recs, probs = load_register(path)
    return {"path": os.path.relpath(path, PROJECT_ROOT) if Path(path).is_absolute() else str(path),
            "exists": Path(path).exists(), "records": len(recs),
            "active": sum(r.get("status") == ACTIVE for r in recs), "problems": probs}
