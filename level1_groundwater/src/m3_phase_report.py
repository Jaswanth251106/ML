"""M3 discovery phase run reports, operator outcome classes and request-budget reporting. Read-only.

After every discovery invocation (``m3_collect.py discover``) a report is written that an operator
reviews before the next invocation. It is built only from the checkpoint (opened read-only with
SQLite ``immutable=1``), the archived responses and the run result, and states:

- the outcome class of the invocation (DONE, PAUSE or STOP) with the operator action it needs;
- request-budget consumption: used by the authorization before and after, sent in this invocation,
  remaining, the checkpoint ledger total and ceiling;
- every discovery task by category: COMPLETED, PENDING, FAILED_RETRYABLE, UNRESOLVED (each non-completed
  task with its reason); out-of-scope deferrals; a changed state list;
- archive consistency of the registry (``m3_planning.registry_drift``);
- district names shared by several source IDs and padded names (never merged);
- geographic coverage: the states the source lists, the 36 states/UTs it does not show under a verified
  name, the states whose district list is not verified (their agencies are UNKNOWN), and the coverage
  claim, which is never nationwide from a partial registry;
- a fresh planning dry run (``m3_planning.dry_run``) and the recomputed phase B cap proposal.

Nothing here sends a request or writes into the checkpoint. ``write`` stores the report through
``m3_paths.guard_m3_write`` and never overwrites an earlier report.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from . import m3_discovery as md
from . import m3_gate as gate
from . import m3_paths
from . import m3_planning as mp

REPORT_VERSION = "level1_groundwater m3-phase-report 0.1.0"

# ----------------------------------------------------------------------------- task categories
COMPLETED, PENDING, FAILED, UNRESOLVED = "COMPLETED", "PENDING", "FAILED_RETRYABLE", "UNRESOLVED"
CATEGORY = {md.O_VERIFIED: COMPLETED, md.O_CONFIRMED_EMPTY: COMPLETED,
            md.O_NOT_CHECKED: PENDING, md.O_FIRST_EMPTY: PENDING, md.O_UNCERTAIN: PENDING,
            md.O_API_ERROR: FAILED, md.O_RATE_LIMITED: FAILED, md.O_TRANSIENT: FAILED}
CATEGORY.update({o: UNRESOLVED for o in md.REVIEW_OUTCOMES})


def category(outcome: str) -> str:
    return CATEGORY.get(outcome, UNRESOLVED)          # an unknown outcome is never counted as done


# ----------------------------------------------------------------------------- outcome classes
DONE, PAUSE, STOP = "DONE", "PAUSE", "STOP"
_STOPS = {
    "STOPPED_RATE_LIMITED": "the source rate-limited a request; wait, review the run, then resume deliberately",
    "STOPPED_UNKNOWN_RESPONSE": "an undocumented response (unknown/schema error/redirect); review the archived "
                                "response before any further request",
    "STOPPED_AUTH_REQUIRED": "the source asked for authentication (401/403); stop the phase and review",
    "STOPPED_REGISTRY_DRIFT": "the state list differs from the authorization's expected codes; a new authorization "
                              "computed from the new list is required",
    "CIRCUIT_OPEN": "repeated consecutive failures opened the circuit breaker; review the source's availability",
    "BLOCKED_OPERATOR_REVIEW": "a retry block awaits operator review (see the run's errors)",
    "FATAL_LOCAL_ERROR": "a local checkpoint/archive/disk write failed; fix the cause, then verify before resuming",
    "INTERRUPTED": "the invocation was interrupted; the next invocation recovers the ledger first",
}


def classify_run(run_status: str, remaining_in_phase: int, unresolved: int, authorization_left: int | None) -> dict:
    """Operator-facing class of one invocation: DONE, PAUSE (resume later as is) or STOP (operator first)."""
    if run_status == "COMPLETED":
        if remaining_in_phase:
            return {"class": PAUSE, "outcome": "PAUSED_NEXT_INVOCATION",
                    "reason": f"{remaining_in_phase} task(s) wait for a later invocation (each task is sent at most "
                              "once per invocation; first no-data responses need an independent confirmation)",
                    "operator_action": "review this report, then run the next invocation"}
        if unresolved:
            return {"class": STOP, "outcome": "PHASE_ENDED_WITH_UNRESOLVED_TASKS",
                    "reason": f"{unresolved} task(s) need operator review; they are never re-sent automatically",
                    "operator_action": "review the unresolved tasks; the phase is not complete"}
        return {"class": DONE, "outcome": "PHASE_COMPLETE", "reason": "every authorized task is completed",
                "operator_action": "review this report; the next phase needs its own authorization"}
    if run_status == "BUDGET_EXHAUSTED":
        if authorization_left is not None and authorization_left <= 0:
            return {"class": STOP, "outcome": "AUTHORIZATION_EXHAUSTED",
                    "reason": "the authorization's request cap is spent; remaining tasks stay queued",
                    "operator_action": "review; finishing the phase needs a new authorization record"}
        return {"class": PAUSE, "outcome": "INVOCATION_LIMIT_REACHED",
                "reason": "this invocation's --max-requests is spent; the authorization has requests left",
                "operator_action": "review this report, then run the next invocation"}
    if run_status == "DEFERRED_RETRY_AFTER":
        return {"class": PAUSE, "outcome": "WAITING_FOR_RETRY_DEADLINE",
                "reason": "a Retry-After or uncertain-attempt cooldown is pending; nothing was sent after it",
                "operator_action": "run the next invocation after the deadline in the run's stop detail"}
    return {"class": STOP, "outcome": run_status,
            "reason": _STOPS.get(run_status, f"unrecognised run status {run_status!r}: treated as a stop"),
            "operator_action": "operator review before any further invocation"}


# ----------------------------------------------------------------------------- name groups
def name_groups(records: list[dict]) -> dict:
    """District names listed under several source IDs, and names with surrounding whitespace.

    Report only: each ID stays its own task (requests carry the ID); nothing is merged by name.
    """
    by_name: dict[str, set] = defaultdict(set)
    padded = []
    for r in records:
        if r["kind"] != mp.KIND_AGENCIES:
            continue
        c = r["context"]
        name = c["district_name"] or ""
        by_name[" ".join(name.split()).casefold()].add((c["state_code"], c["district_id"], name))
        if name != name.strip():
            padded.append({"state_code": c["state_code"], "district_id": c["district_id"], "source_name": name})
    shared = [{"name": k, "ids": sorted([{"state_code": s, "district_id": d, "source_name": n} for s, d, n in v],
                                        key=lambda x: (x["state_code"] or "", x["district_id"] or ""))}
              for k, v in sorted(by_name.items()) if len({d for _, d, _ in v}) > 1]
    return {"shared_names": shared, "padded_names": sorted(padded, key=lambda x: (x["state_code"] or "", x["district_id"] or ""))}


# ----------------------------------------------------------------------------- budget
def authorization_usage(checkpoint: Path, record: dict | None) -> dict:
    """Requests charged to an authorization (attempts of runs tagged with it) against its cap."""
    if not record:
        return {"authorization_id": None}
    tag = gate.run_tag(record.get("phase"), record.get("authorization_id"))
    u = gate.ledger_usage(Path(checkpoint), [tag])
    cap = record.get("max_requests")
    used = u["by_tag"].get(tag, 0)
    return {"authorization_id": record.get("authorization_id"), "phase": record.get("phase"),
            "status": record.get("status"), "run_tag": tag, "cap": cap, "per_run_limit": record.get("per_run_limit"),
            "used": used, "remaining": (cap - used) if isinstance(cap, int) else None,
            "checkpoint_total": u["total"], "checkpoint_exists": u["exists"]}


def tagged_runs(checkpoint: Path, tag: str) -> list[dict]:
    if not Path(checkpoint).is_file():
        return []
    with mp.ReadOnlyRegistry(Path(checkpoint)) as reg:
        return [dict(r) for r in reg.con.execute(
            "SELECT run_id, status, started_utc, ended_utc FROM runs WHERE command=? ORDER BY run_id", (tag,))]


# ----------------------------------------------------------------------------- report
def _task_rows(records: list[dict]) -> list[dict]:
    rows = []
    for r in records:
        c = r["context"]
        rows.append({"task_id": r["task_id"], "kind": r["kind"], "state_code": c["state_code"],
                     "state_name": c["state_name"], "district_id": c["district_id"], "district_name": c["district_name"],
                     "outcome": r["outcome"], "category": category(r["outcome"]), "attempts": r["attempts"],
                     "failure_reason": r["failure_reason"], "evidence": r["evidence"]})
    return rows


def build(checkpoint: Path, cfg, *, phase: str, record: dict | None, run: dict | None, usage_before: dict | None,
          now: datetime, raw_dir: Path | None, today: date | None = None) -> dict:
    """The phase report for one invocation (``run`` is the ``m3_discovery.run_phase`` result, or None when a
    report is regenerated for an earlier run)."""
    checkpoint = Path(checkpoint)
    run = run or {}
    today = today or now.date()
    with mp.ReadOnlyRegistry(checkpoint) as reg:
        records = md.task_records(reg, cfg.dataset_code, int(cfg.collection["empty_confirm_attempts"]))
    usage = authorization_usage(checkpoint, record)
    rows = _task_rows(records)
    phase_kinds = (mp.KIND_STATES, mp.KIND_DISTRICTS) if phase == "A" else (mp.KIND_AGENCIES,)
    in_phase = [t for t in rows if t["kind"] in phase_kinds]
    authorized = set((record or {}).get("scope", {}).get("task_ids") or [])
    counts = Counter(t["category"] for t in in_phase if not authorized or t["task_id"] in authorized)
    unresolved = sum(1 for t in in_phase if t["category"] == UNRESOLVED and (not authorized or t["task_id"] in authorized))
    remaining = run.get("remaining_in_phase")
    if remaining is None:
        remaining = sum(1 for t in in_phase if t["category"] in (PENDING, FAILED) and t["task_id"] in authorized)
    dry = mp.dry_run(checkpoint, cfg, today, raw_dir=raw_dir)
    s = dry.summary
    before = (usage_before or {}).get("used")
    outcome = classify_run(run.get("run_status", "UNKNOWN_REGENERATED") if run else "REGENERATED",
                           remaining, unresolved, usage.get("remaining"))
    if not run:
        outcome = {"class": "REPORT", "outcome": "REGENERATED_FOR_EARLIER_RUN",
                   "reason": "report regenerated from the checkpoint; the original invocation result is not available",
                   "operator_action": "compare with the run's status in the checkpoint"}
    states_unknown = s["discovery"].get("states_without_district_list", [])
    report = {
        "report_version": REPORT_VERSION, "generated_utc": now.astimezone(timezone.utc).isoformat(),
        "phase": phase, "authorization_id": (record or {}).get("authorization_id"),
        "record_sha256": (record or {}).get("record_sha256"), "run_id": run.get("run_id"),
        "run_status": run.get("run_status"), "stopped": run.get("stopped"), "error": run.get("error"),
        "outcome": outcome,
        "requests": {"authorization": usage, "used_before_invocation": before,
                     "sent_this_invocation": (usage.get("used") - before) if isinstance(before, int) else None,
                     "checkpoint_total_after": usage.get("checkpoint_total"),
                     "checkpoint_total_from_run": run.get("requests_used_in_checkpoint"),
                     "note": "every attempt is charged, including client retries and uncertain attempts; "
                             "nothing is refunded"},
        "tasks": {"phase_counts_by_category": dict(sorted(counts.items())),
                  "all_counts_by_kind_and_outcome": md.summary(records)["by_kind_and_outcome"],
                  "non_completed": [t for t in rows if t["category"] != COMPLETED],
                  "sent_this_invocation": run.get("sent_tasks", []), "task_outcomes": run.get("task_outcomes", {}),
                  "out_of_scope_deferred": run.get("out_of_scope_deferred", []),
                  "remaining_in_phase": remaining, "unresolved_in_phase": unresolved},
        "state_list_change": run.get("registry_drift"),
        "archive_consistency": s["registry_drift"],
        "names": name_groups(records),
        "geography": {"registry_summary": s["registry_summary"], "reference_coverage": s["reference_coverage"],
                      "state_geography": s["state_geography"], "district_geography": s["district_geography"],
                      "states_without_verified_district_list": states_unknown,
                      "agency_lists_unknown": s["discovery"].get("agency_list_tasks_unknown")},
        "coverage_claim": s["claim"],
        "nationwide_claim": ("NONE: the registry is built from the source's own lists. "
                             + ("It is partial (" + "; ".join(s["claim"]["blocking_reasons"][:3]) + ")."
                                if s["claim"]["claim"] == mp.NO_CLAIM
                                else "Even a complete source-listed registry is not proof of national coverage.")),
        "next_phase": {"discovery_budget_proposal": s["discovery_budget_proposal"],
                       "note": "a proposal from archived evidence; every phase needs its own ACTIVE authorization"},
        "dry_run": {"planning_version": s["planning_version"], "checkpoint_sha256": s["checkpoint_sha256_after"],
                    "manifest_windows": s["manifest"].get("windows"), "requests_in_checkpoint_ledger":
                        s["requests_in_checkpoint_ledger"], "network_requests_sent": 0},
    }
    return report


def render_md(r: dict) -> str:
    q = r["requests"]
    a = q["authorization"]
    t = r["tasks"]
    o = r["outcome"]
    lines = [f"# M3 phase {r['phase']} run report", "",
             f"- Authorization: `{r['authorization_id']}` (record `{r['record_sha256']}`)",
             f"- Run: {r['run_id']} — status **{r['run_status']}**", f"- Generated: {r['generated_utc']}", "",
             f"## Outcome: {o['class']} — {o['outcome']}", "", f"- {o['reason']}", f"- Operator action: {o['operator_action']}"]
    if r.get("stopped") or r.get("error"):
        lines.append(f"- Detail: {r.get('stopped') or r.get('error')}")
    lines += ["", "## Requests", "",
              f"- Authorization cap {a.get('cap')}, used {a.get('used')} (before this invocation {q['used_before_invocation']}),"
              f" sent this invocation {q['sent_this_invocation']}, remaining **{a.get('remaining')}**",
              f"- Checkpoint ledger total: {q['checkpoint_total_after']}", f"- {q['note']}", "",
              "## Tasks", "", "| Category | Count |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in t["phase_counts_by_category"].items()]
    lines += ["", f"- Remaining in phase: {t['remaining_in_phase']}; unresolved: {t['unresolved_in_phase']}",
              f"- Out-of-scope work deferred (never sent): {len(t['out_of_scope_deferred'])}"]
    if t["non_completed"]:
        lines += ["", "| Kind | State | District ID | Outcome | Category | Attempts | Reason |", "|---|---|---|---|---|---|---|"]
        for x in t["non_completed"][:200]:
            lines.append(f"| {x['kind']} | {x['state_code'] or ''} | {x['district_id'] or ''} | {x['outcome']} | "
                         f"{x['category']} | {x['attempts']} | {(x['failure_reason'] or '').replace('|', '/')} |")
        if len(t["non_completed"]) > 200:
            lines.append(f"| ... | | | | | | {len(t['non_completed']) - 200} more in the JSON report |")
    sc = r["state_list_change"]
    lines += ["", "## State list and archive", "",
              f"- State list change: {'none' if not sc else json.dumps({k: sc[k] for k in ('added_state_codes', 'missing_state_codes')})}",
              f"- Archive consistency: {r['archive_consistency']['status']} "
              f"({r['archive_consistency'].get('tasks_checked', 0)} task(s) checked)"]
    n = r["names"]
    lines += ["", "## Names (report only; IDs are never merged)", "",
              f"- Names shared by several district IDs: {len(n['shared_names'])}",
              f"- Names with surrounding whitespace: {len(n['padded_names'])}"]
    for g in n["shared_names"][:50]:
        lines.append(f"  - `{g['name']}`: " + ", ".join(f"{x['state_code']}/{x['district_id']}" for x in g["ids"]))
    g = r["geography"]
    rc = g["reference_coverage"]
    lines += ["", "## Geographic coverage", "",
              f"- Source lists {rc['source_listed']} state/UT entries (reference: {rc['reference_total']})",
              f"- UNRESOLVED reference states/UTs: {[u['reference'] for u in rc['unresolved_reference']]}",
              f"- States without a verified district list (their agencies are UNKNOWN): "
              f"{len(g['states_without_verified_district_list'])}",
              f"- Coverage claim: **{r['coverage_claim']['claim']}**", f"- Nationwide claim: {r['nationwide_claim']}", "",
              "## Next phase (proposal only)", "",
              f"- {json.dumps(r['next_phase']['discovery_budget_proposal'].get('phase_B_agency_lists_known_now'), sort_keys=True)}",
              f"- {r['next_phase']['note']}", ""]
    return "\n".join(lines)


def report_stem(phase: str, authorization_id: str, run_id) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(authorization_id))
    return f"phase_{phase}_{safe}_run{int(run_id):06d}"


def report_exists(out_dir: Path, phase: str, authorization_id: str, run_id) -> bool:
    return (Path(out_dir) / f"{report_stem(phase, authorization_id, run_id)}.json").is_file()


def missing_reports(checkpoint: Path, out_dir: Path, phase: str, authorization_id: str) -> list[int]:
    """Runs of this authorization without a report: the next invocation is refused until they have one."""
    tag = gate.run_tag(phase, authorization_id)
    return [r["run_id"] for r in tagged_runs(checkpoint, tag) if not report_exists(out_dir, phase, authorization_id, r["run_id"])]


def write(report: dict, out_dir: Path, project_cfg: dict, project_root: Path = m3_paths.PROJECT_ROOT) -> list[Path]:
    """Write ``<stem>.json`` and ``<stem>.md``. Never overwrites: an existing stem gets a timestamped sibling."""
    stem = report_stem(report["phase"], report["authorization_id"], report["run_id"] or 0)
    out_dir = Path(out_dir)
    if (out_dir / f"{stem}.json").exists():
        stem += "_regenerated_" + report["generated_utc"].replace(":", "").replace("-", "").split(".")[0].replace("+", "")
    written = []
    for name, text in ((f"{stem}.json", json.dumps(report, indent=1, sort_keys=True, default=str) + "\n"),
                       (f"{stem}.md", render_md(report) + "\n")):
        target = m3_paths.guard_m3_write(out_dir / name, project_cfg, project_root)
        if target.exists():
            raise FileExistsError(f"refusing to overwrite {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".partial")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, target)
        written.append(target)
    return written
