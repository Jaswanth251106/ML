"""M3 resumable discovery: task records, outcome categories, phase queues and the gated phase driver.

Discovery is three task kinds, one task per exact request payload (``m3_planning.task_id``):

- ``master_states``    the state list (once);
- ``master_districts`` one district list per source **state code**;
- ``master_agencies``  one agency list per source **district ID** (never per name: two IDs with the same
  name are two tasks; padded or otherwise unrepresentable names still get their agency task, because
  the payload carries the ID, not the name).

Every task record carries its identity, context and source IDs, the planned request parameters, the
status and outcome category, the attempt count and attempt UIDs, retry eligibility and the failure
reason, the evidence reference (attempt UID, archived body path and checksum) and the time of the
last attempt and of the last verifying response. Everything is derived from the checkpoint's durable
ledger every time, so an interrupted phase resumes exactly where it stopped: completed tasks are
never repeated, failed tasks stay visible and queued (within limits), nothing is skipped silently.

Outcome categories (empty agency-list confirmation, §4C):

==================================  ============================================================
VERIFIED                            archived OK response, rows in the registry
CONFIRMED_EMPTY                     >= ``empty_confirm_attempts`` no-data envelopes, distinct files
FIRST_EMPTY_RESPONSE                one no-data envelope: queued for an independent confirmation
API_ERROR                           application error envelope (not "no data")
RATE_LIMITED                        HTTP or application 429/503 (never data, never empty)
TRANSIENT_ERROR                     other 408/5xx/network failure after the client's retries
SOURCE_UNAVAILABLE_COMBINATION      HTTP 404/410 or application statusCode 404: the source does not
                                    serve this combination; operator review, no automatic retry
UNKNOWN_RESPONSE                    UNKNOWN / SCHEMA_ERROR / REDIRECT: operator review, stops a phase
AUTH_REQUIRED                       401/403: stops a phase
OUTCOME_UNCERTAIN                   reserved/uncertain attempt (crash): resolved by startup recovery
CONFLICTING_RESPONSES / INCONSISTENT  operator review, never re-requested automatically
NOT_CHECKED                         never requested
==================================  ============================================================

The driver (``run_phase``) only runs with an allowed ``m3_gate.GateDecision`` and an injected
transport; it has no default transport, so it cannot reach the network by accident. While
``m3_gate.M2_GATE_INTEGRATION`` is False no decision is ever allowed (live execution is blocked).
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import CODE_VERSION
from . import api_contract as ac
from . import geography as geo
from . import m3_gate as gate
from . import m3_paths
from . import m3_planning as mp
from .api_client import BudgetExhausted, FatalLocalError, RetryBlocked, RetryDeferred, WrisClient
from .checkpoint import RECOVERED_PREFIX, RESERVED, UNCERTAIN, Checkpoint, CheckpointError
from .recovery import recover_ledger, repair_splits, restore_deadlines
from .retry_policy import CircuitOpenError

DISCOVERY_VERSION = "level1_groundwater m3-discovery 0.2.0 (state-list drift stop; live use gated)"

O_VERIFIED = "VERIFIED"
O_CONFIRMED_EMPTY = "CONFIRMED_EMPTY"
O_FIRST_EMPTY = "FIRST_EMPTY_RESPONSE"
O_API_ERROR = "API_ERROR"
O_RATE_LIMITED = "RATE_LIMITED"
O_TRANSIENT = "TRANSIENT_ERROR"
O_UNAVAILABLE = "SOURCE_UNAVAILABLE_COMBINATION"
O_UNKNOWN = "UNKNOWN_RESPONSE"
O_AUTH = "AUTH_REQUIRED"
O_UNCERTAIN = "OUTCOME_UNCERTAIN"
O_CONFLICT = mp.D_CONFLICT
O_INCONSISTENT = mp.D_INCONSISTENT
O_NOT_CHECKED = mp.D_UNCHECKED
O_RETRIES_EXHAUSTED = "RETRIES_EXHAUSTED"

DONE_OUTCOMES = (O_VERIFIED, O_CONFIRMED_EMPTY)
RETRYABLE_OUTCOMES = (O_FIRST_EMPTY, O_API_ERROR, O_RATE_LIMITED, O_TRANSIENT, O_UNCERTAIN, O_NOT_CHECKED)
REVIEW_OUTCOMES = (O_UNAVAILABLE, O_UNKNOWN, O_AUTH, O_CONFLICT, O_INCONSISTENT, O_RETRIES_EXHAUSTED)
# outcomes that end a phase at once (the source is refusing us or answering in an undocumented way)
STOP_OUTCOMES = (O_RATE_LIMITED, O_UNKNOWN, O_AUTH)
DEFAULT_MAX_TASK_INVOCATIONS = 3    # invocations (runs) that tried a task without success before operator review;
                                    # the client's in-request retries belong to one invocation and count once


class DiscoveryRefused(RuntimeError):
    pass


# ----------------------------------------------------------------------------- task records
def _ledger(con) -> dict[tuple[str, str], list[dict]]:
    idx: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for a in con.execute("SELECT attempt_id, attempt_uid, run_id, kind, json_body, classification, http_status, "
                         "error_kind, api_status_code, record_count, requested_utc, body_rel, body_sha256 FROM attempts "
                         "WHERE kind IN (?,?,?) ORDER BY attempt_id", (mp.KIND_STATES, mp.KIND_DISTRICTS, mp.KIND_AGENCIES)):
        try:
            body = json.loads(a["json_body"]) if a["json_body"] else {}
        except ValueError:
            body = {"_unparseable": a["json_body"]}
        idx[(a["kind"], mp.canonical_json(body))].append(dict(a))
    return idx


def attempt_outcome(a: dict) -> str:
    """Outcome category of one ledger attempt (§4C)."""
    c = a["classification"]
    c = c[len(RECOVERED_PREFIX):] if c.startswith(RECOVERED_PREFIX) else c
    http, app = a.get("http_status"), a.get("api_status_code")
    if c == ac.OK:
        return O_VERIFIED
    if c == ac.EMPTY:
        return O_FIRST_EMPTY
    if c in (RESERVED, UNCERTAIN):
        return O_UNCERTAIN
    if c == ac.AUTH:
        return O_AUTH
    if c in (ac.UNKNOWN, ac.SCHEMA_ERROR, ac.REDIRECT):
        return O_UNKNOWN
    if http in (429, 503) or app in ac.APP_RATE_LIMIT:
        return O_RATE_LIMITED
    if http in (404, 410) or app == 404:
        return O_UNAVAILABLE
    if c == ac.TRANSIENT:
        return O_TRANSIENT
    if c == ac.API_ERROR:
        return O_API_ERROR
    if c == ac.PERMANENT:
        return O_UNAVAILABLE if http in (404, 410) else O_UNKNOWN
    return O_UNKNOWN


def _task_outcome(status: str, attempts: list[dict], max_task_invocations: int) -> tuple[str, str | None]:
    if status == mp.D_VERIFIED:
        return O_VERIFIED, None
    if status == mp.D_EMPTY_CONFIRMED:
        return O_CONFIRMED_EMPTY, None
    if status == mp.D_CONFLICT:
        return O_CONFLICT, "OK and no-data responses both archived: operator review"
    if status == mp.D_INCONSISTENT:
        return O_INCONSISTENT, "OK response without archived body or without registry rows: operator review"
    if not attempts:
        return O_NOT_CHECKED, None
    if status == mp.D_EMPTY_UNCONFIRMED:
        return O_FIRST_EMPTY, "one no-data response: needs an independent confirmation"
    last = attempt_outcome(attempts[-1])
    if last in REVIEW_OUTCOMES:
        return last, f"last attempt {attempts[-1]['attempt_uid']}: {attempts[-1]['classification']} " \
                     f"(HTTP {attempts[-1].get('http_status')}, app {attempts[-1].get('api_status_code')})"
    runs = len({a.get("run_id") for a in attempts})
    if runs >= max_task_invocations and last not in STOP_OUTCOMES:
        return O_RETRIES_EXHAUSTED, (f"{runs} invocations ({len(attempts)} attempts) without a verified response "
                                     f"(limit {max_task_invocations})")
    return last, f"last attempt {attempts[-1]['attempt_uid']}: {attempts[-1]['classification']} " \
                 f"(HTTP {attempts[-1].get('http_status')}, app {attempts[-1].get('api_status_code')})"


def task_records(reg, dataset_code: str, empty_confirm: int = 2,
                 max_task_invocations: int = DEFAULT_MAX_TASK_INVOCATIONS) -> list[dict]:
    """Every discovery task the registry implies, as a full resumable record (deterministic order)."""
    tasks = mp.discovery_tasks(reg, dataset_code, empty_confirm)
    ledger = _ledger(reg.con)
    out = []
    for t in tasks:
        attempts = ledger.get((t["kind"], mp.canonical_json(t["payload"])), [])
        outcome, reason = _task_outcome(t["status"], attempts, max_task_invocations)
        evidence = [a for a in attempts if attempt_outcome(a) in (O_VERIFIED, O_FIRST_EMPTY)]
        ev = next((a for a in reversed(attempts) if a["attempt_uid"] == t.get("evidence_attempt_uid")), None)
        out.append({
            "task_id": t["task_id"], "kind": t["kind"],
            "context": {"state_code": t["state_code"], "state_name": t["state_name"],
                        "district_id": t["district_id"], "district_name": t["district_name"]},
            "source_ids": {k: v for k, v in (("state_code", t["state_code"]), ("district_id", t["district_id"]))
                           if v is not None},
            "other_scopes": t.get("other_scopes", []),
            "planned_params": t["payload"], "status": t["status"], "outcome": outcome,
            "attempts": len(attempts), "attempt_uids": [a["attempt_uid"] for a in attempts],
            "outcomes_seen": dict(Counter(attempt_outcome(a) for a in attempts)),
            "retry_eligible": outcome in RETRYABLE_OUTCOMES,
            "failure_reason": reason,
            "evidence": None if ev is None else {"attempt_uid": ev["attempt_uid"], "body_rel": ev["body_rel"],
                                                 "body_sha256": ev["body_sha256"]},
            "independent_empty_confirmations": t.get("independent_empty_confirmations", 0),
            "registry_rows": t["registry_rows"],
            "last_attempt_utc": attempts[-1]["requested_utc"] if attempts else None,
            "last_verification_utc": evidence[-1]["requested_utc"] if evidence else None,
        })
    return out


def phase_queue(records: list[dict], phase: str, exclude: set[str] = frozenset()) -> list[dict]:
    """Tasks a phase would send next, in a fixed order: never DONE or review tasks, never ``exclude``.

    Phase A: the state list (until verified), then district lists by state code. Phase B: agency
    lists by state code and district ID, including first-empty lists awaiting confirmation.
    """
    if phase not in ("A", "B"):
        raise mp.PlanningError("discovery phases are 'A' and 'B'")
    kinds = (mp.KIND_STATES, mp.KIND_DISTRICTS) if phase == "A" else (mp.KIND_AGENCIES,)
    todo = [r for r in records if r["kind"] in kinds and r["retry_eligible"] and r["task_id"] not in exclude]
    return sorted(todo, key=lambda r: (mp.TASK_ORDER[r["kind"]], r["context"]["state_code"] or "",
                                       r["context"]["district_id"] or "", r["task_id"]))


def summary(records: list[dict]) -> dict:
    by = defaultdict(Counter)
    for r in records:
        by[r["kind"]][r["outcome"]] += 1
    return {"tasks": len(records), "by_kind_and_outcome": {k: dict(v) for k, v in sorted(by.items())},
            "retry_eligible": sum(r["retry_eligible"] for r in records),
            "needs_review": sorted(r["task_id"] for r in records if r["outcome"] in REVIEW_OUTCOMES)}


def state_list_drift(records: list[dict], expected_state_codes) -> dict | None:
    """Phase A stop condition: the verified state list differs from the authorization's expected codes.

    ``None`` when there is nothing to compare (no expected codes recorded, or the state list is not
    verified in this checkpoint yet) or when the lists agree. Otherwise the codes the source added and
    the expected codes it no longer lists: either way the authorized scope no longer describes the
    source, so the phase stops and a new authorization (computed from the new list) is needed. Nothing
    is merged, renamed or skipped silently.
    """
    expected = {str(c) for c in expected_state_codes or ()}
    st = next((r for r in records if r["kind"] == mp.KIND_STATES), None)
    if not expected or st is None or st["outcome"] != O_VERIFIED:
        return None
    listed = {str(r["context"]["state_code"]) for r in records if r["kind"] == mp.KIND_DISTRICTS}
    added, removed = sorted(listed - expected), sorted(expected - listed)
    if not added and not removed:
        return None
    return {"status": "STATE_LIST_CHANGED", "added_state_codes": added, "missing_state_codes": removed,
            "expected": len(expected), "listed": len(listed), "state_list_evidence": st["evidence"]}


# ----------------------------------------------------------------------------- phase sizing
phase_a_requirement = mp.phase_a_requirement     # re-exported (defined in m3_planning)


def scope_task_ids(dataset_code: str, phase: str, state_codes: list[str] = (), district_ids: list[str] = ()) -> list[str]:
    """Task IDs an authorization covers, computed from source codes known before the phase.

    Phase A: the state list plus one district list per given state code. Phase B: one agency list per
    given district ID. Work discovered later (a new state code) is outside this scope by design.
    """
    if phase == "A":
        ids = [mp.task_id(mp.KIND_STATES, ac.master_payload_states(dataset_code))]
        ids += [mp.task_id(mp.KIND_DISTRICTS, ac.master_payload_districts(dataset_code, str(c))) for c in state_codes]
    elif phase == "B":
        ids = [mp.task_id(mp.KIND_AGENCIES, ac.master_payload_agencies(dataset_code, str(d))) for d in district_ids]
    else:
        raise mp.PlanningError("discovery scopes exist for phases A and B only")
    return sorted(set(ids))


# ----------------------------------------------------------------------------- driver
def _recover(ctx, cp: Checkpoint, run_id: int, now) -> dict:
    archive = ctx.archive()
    return {"ledger": recover_ledger(ctx.cfg, cp, archive, run_id),
            "deadlines_restored": restore_deadlines(cp, archive, run_id, now),
            "splits": repair_splits(cp, run_id, ctx.today, int(ctx.cfg.collection["min_window_days"]))}


def _send(client, cp, run_id, rec: dict) -> None:
    c = rec["context"]
    if rec["kind"] == mp.KIND_STATES:
        geo.discover_states(client, cp, run_id)
    elif rec["kind"] == mp.KIND_DISTRICTS:
        geo.discover_districts(client, cp, run_id, c["state_code"], c["state_name"])
    else:
        geo.discover_agencies(client, cp, run_id, c["state_name"], c["district_id"], c["district_name"])


def run_phase(ctx, decision: gate.GateDecision, phase: str, project_cfg: dict,
              max_task_invocations: int = DEFAULT_MAX_TASK_INVOCATIONS) -> dict:
    """Run one bounded invocation of discovery phase A or B. Requires an allowed gate decision.

    Each task is sent at most once per invocation (a no-data agency list is confirmed by a later
    invocation, never by an immediate repeat). Per-task failures are recorded and the phase goes on;
    RATE_LIMITED, UNKNOWN_RESPONSE and AUTH_REQUIRED stop it. Tasks outside the authorized scope are
    reported, never sent. Budget exhaustion, retry deadlines, an open circuit and local write failures
    stop the invocation; everything not reached stays queued for the next one. In phase A, when the
    authorization records ``expected_state_codes``, a verified state list that adds or drops a code stops
    the phase (``STOPPED_REGISTRY_DRIFT``) before any district list is requested, and every later
    invocation stops the same way until a new authorization matches the new list.
    """
    if not isinstance(decision, gate.GateDecision) or not decision.allowed:
        raise DiscoveryRefused("live discovery needs an allowed m3_gate decision: "
                               + "; ".join(getattr(decision, "reasons", ()) or ["no decision"]))
    if decision.phase != phase or phase not in ("A", "B"):
        raise DiscoveryRefused(f"decision is for phase {decision.phase!r}, not {phase!r}")
    if getattr(ctx, "transport", None) is None:
        raise DiscoveryRefused("no transport injected; M3 code has no default network transport")
    if not mp._same_file(Path(decision.checkpoint), ctx.profile.checkpoint_path):
        raise DiscoveryRefused("the decision names another checkpoint")
    path_problems = m3_paths.guard_profile(ctx.profile, project_cfg)
    if path_problems:
        raise DiscoveryRefused("profile paths are not writable for M3: " + "; ".join(path_problems))
    if not (decision.max_sendable > 0 and decision.checkpoint_ceiling > 0):
        raise DiscoveryRefused("decision carries no budget")
    kwargs: dict = {}
    for attr, kw in (("sleep", "sleep"), ("utc_clock", "utc_clock"), ("monotonic", "clock")):
        if getattr(ctx, attr, None):
            kwargs[kw] = getattr(ctx, attr)
    confirm = int(ctx.cfg.collection["empty_confirm_attempts"])
    authorized = set(decision.authorized_task_ids)
    out: dict = {"phase": phase, "authorization_id": decision.authorization_id, "sent_tasks": [], "task_outcomes": {},
                 "out_of_scope_deferred": [], "registry_drift": None}
    ctx.profile.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    with Checkpoint(ctx.profile.checkpoint_path, profile=ctx.profile.name) as cp:
        run_id = cp.start_run(decision.run_tag, ctx.profile.name, ctx.cfg.config_version, ctx.cfg.sha256, CODE_VERSION,
                              {"authorization_id": decision.authorization_id, "record_sha256": decision.record_sha256,
                               "max_sendable": decision.max_sendable, "checkpoint_ceiling": decision.checkpoint_ceiling,
                               "discovery_version": DISCOVERY_VERSION, "planning_version": mp.PLANNING_VERSION})
        out["run_id"] = run_id
        status = "COMPLETED"
        try:
            clock = getattr(ctx, "utc_clock", None)
            out["recovery"] = _recover(ctx, cp, run_id, clock() if clock else datetime.now(timezone.utc))
            client = WrisClient(ctx.cfg, cp, ctx.archive(), ctx.transport, decision.checkpoint_ceiling,
                                decision.max_sendable, run_id, **kwargs)
            sent: set[str] = set()
            expected = getattr(decision, "expected_state_codes", ()) if phase == "A" else ()
            while True:
                recs = task_records(cp, ctx.cfg.dataset_code, confirm, max_task_invocations)
                drift = state_list_drift(recs, expected)
                if drift is not None:            # before any further request, also at the start of a resumed phase
                    out["registry_drift"] = drift
                    status, out["stopped"] = "STOPPED_REGISTRY_DRIFT", (
                        f"state list changed: added {drift['added_state_codes']}, missing {drift['missing_state_codes']}"
                        "; a new authorization computed from the new list is required")
                    break
                queue = phase_queue(recs, phase, exclude=sent)
                outside = [r["task_id"] for r in queue if r["task_id"] not in authorized]
                out["out_of_scope_deferred"] = sorted(set(out["out_of_scope_deferred"]) | set(outside))
                queue = [r for r in queue if r["task_id"] in authorized]
                if not queue:
                    break
                rec = queue[0]
                sent.add(rec["task_id"])
                out["sent_tasks"].append(rec["task_id"])
                try:
                    _send(client, cp, run_id, rec)
                except geo.DiscoveryError as exc:
                    after = {r["task_id"]: r for r in task_records(cp, ctx.cfg.dataset_code, confirm, max_task_invocations)}
                    oc = after[rec["task_id"]]["outcome"] if rec["task_id"] in after else O_UNKNOWN
                    out["task_outcomes"][rec["task_id"]] = {"outcome": oc, "error": str(exc)}
                    if oc in STOP_OUTCOMES:
                        status, out["stopped"] = "STOPPED_" + oc, f"task {rec['task_id']}: {exc}"
                        break
        except BudgetExhausted as exc:
            status, out["stopped"] = "BUDGET_EXHAUSTED", str(exc)
        except RetryBlocked as exc:
            status, out["stopped"] = "BLOCKED_OPERATOR_REVIEW", str(exc)
        except RetryDeferred as exc:
            status, out["stopped"] = "DEFERRED_RETRY_AFTER", str(exc)
        except CircuitOpenError as exc:
            status, out["stopped"] = "CIRCUIT_OPEN", str(exc)
        except FatalLocalError as exc:
            status, out["error"] = "FATAL_LOCAL_ERROR", str(exc)
        except (sqlite3.Error, CheckpointError) as exc:
            status, out["error"] = "FATAL_LOCAL_ERROR", f"checkpoint write failed: {type(exc).__name__}: {exc}"
        except BaseException:
            status = "INTERRUPTED"
            raise
        finally:
            recs = task_records(cp, ctx.cfg.dataset_code, confirm, max_task_invocations)
            out["requests_used_in_checkpoint"] = cp.requests_used()
            out["tasks_after"] = summary(recs)
            out["remaining_in_phase"] = len([r for r in phase_queue(recs, phase) if r["task_id"] in authorized])
            cp.end_run(run_id, status, json.dumps({"tasks_after": out["tasks_after"]}, sort_keys=True))
        out["run_status"] = status
    return out
