"""M3 operator command: gated nationwide groundwater discovery and collection, audits, recovery, reports.

    .venv\\Scripts\\python.exe -B level1_groundwater\\m3_collect.py <command> [options]

Only ``discover`` (phases A/B) and ``collect`` (phases C/D) can ever send a request, and only through an
allowed ``m3_gate`` decision. Every output states its execution class:

    OFFLINE_DRY_RUN            read-only; nothing written, nothing sent
    OFFLINE_LOCAL_WRITE        writes local files (checkpoint windows, reports, exports); nothing sent
    LIVE_INDIA_WRIS_REQUESTS   gated: refused unless every gate condition holds (today: never)

    status            OFFLINE_DRY_RUN  live-execution blockers, authorization budgets, discovery task summary
    dates             OFFLINE_DRY_RUN  validated bulk and recent date segments (IR-3)
    preflight         OFFLINE_DRY_RUN  disk-space decision for a phase invocation
    draft             OFFLINE_LOCAL_WRITE  DRAFT phase A record (never ACTIVE) from an archived state list
    record-hash       OFFLINE_DRY_RUN  content hash of an authorization record (for the user's activation)
    discover          LIVE  one bounded discovery invocation (phase A or B), then its report
    report            OFFLINE_LOCAL_WRITE  regenerate the discovery report of an earlier run
    scope             OFFLINE_DRY_RUN  the data scope (manifest windows, probe windows, scope_id) of a spec
    draft-data        OFFLINE_LOCAL_WRITE  DRAFT phase C/D record for a scope (never ACTIVE; cap required)
    plan              OFFLINE_LOCAL_WRITE  register a scope's windows in its checkpoint (M3 IN PROGRESS only)
    collect           LIVE  one bounded data invocation (phase C probes or phase D collection), then its report
    data-report       OFFLINE_LOCAL_WRITE  regenerate the data report of an earlier run
    availability      OFFLINE_DRY_RUN  phase C availability per state/district/agency from archived evidence
    coverage          OFFLINE_DRY_RUN  geographic, temporal, mode and failure coverage with the supported claim
    verify            OFFLINE_DRY_RUN  the shared M2 validator over a collection checkpoint
    export            OFFLINE_LOCAL_WRITE  verified observation export + audit tables + dataset metadata
    revisit-plan      OFFLINE_DRY_RUN  whether a revisit round is due, and its WINDOW_LIST scope spec
    recovery-diagnose OFFLINE_LOCAL_WRITE  diagnostic bundle of a damaged window (checkpoint untouched)
    recovery-decide   OFFLINE_LOCAL_WRITE  append an operator decision to the hash-chained decision log
    recovery-verify   OFFLINE_DRY_RUN  check the decision log chain and cited bundles
    recovery-scope    OFFLINE_DRY_RUN  WINDOW_LIST scope spec of the recollection decisions for a round

Safety design (ADR-0012):

- ``discover`` evaluates, before the checkpoint is opened or created: unreported earlier runs of the
  authorization, the archived discovery evidence, the authorization record, the disk preflight and
  every ``m3_gate`` condition (positive ``--max-requests``, ACTIVE unedited record, scope, durable
  ledger budget, M2 COMPLETED, M3 IN PROGRESS, ``M2_GATE_INTEGRATION``). Every failed condition is
  printed; nothing is written and nothing is sent.
- The live transport is constructed only after an allowed decision. While ``M2_GATE_INTEGRATION`` is
  False (today) no decision is allowed, so this command cannot reach the network.
- The request budgets come only from the decision (cumulative ceiling and invocation ceiling) and are
  enforced by ``WrisClient`` against the durable SQLite ledger on every attempt, retries included.

Exit codes: 0 done (or read-only command succeeded), 2 usage or local error, 3 refused (nothing sent),
4 paused (resume later as is), 5 stopped (operator review first), 130 interrupted.
"""
from __future__ import annotations

import argparse
import dataclasses
import inspect
import json
import shutil
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, TextIO

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level1_groundwater.src import collector as col  # noqa: E402  (imported, never modified here)
from level1_groundwater.src import geography as geo  # noqa: E402
from level1_groundwater.src import m3_discovery as md  # noqa: E402
from level1_groundwater.src import m3_gate as gate  # noqa: E402
from level1_groundwater.src import m3_paths  # noqa: E402
from level1_groundwater.src import m3_phase_report as rep  # noqa: E402
from level1_groundwater.src import m3_planning as mp  # noqa: E402
from level1_groundwater.src import m3_preflight as pre  # noqa: E402
from level1_groundwater.src import m3_data as dat  # noqa: E402
from level1_groundwater.src import m3_recovery as recov  # noqa: E402
from level1_groundwater.src import m3_revisit as rv  # noqa: E402
from level1_groundwater.src import m3_time as mt  # noqa: E402
from level1_groundwater.src.config import PROJECT_ROOT, ConfigError, Profile, load_config  # noqa: E402

M3_COLLECT_VERSION = "level1_groundwater m3-collect 0.2.0"
EXIT_OK, EXIT_ERROR, EXIT_REFUSED, EXIT_PAUSE, EXIT_STOP, EXIT_INTERRUPTED = 0, 2, 3, 4, 5, 130
COLLECTION_PROFILE = "collection"
DEFAULT_REPORT_DIR = Path("data/audit/m3/discovery")
DEFAULT_DATA_REPORT_DIR = Path("data/audit/m3/collection")
DEFAULT_RECOVERY_DIR = Path("data/audit/m3/recovery")
DEFAULT_ROUNDS_FILE = Path("data/audit/m3/revisit/rounds.json")
OFFLINE_DRY_RUN, OFFLINE_LOCAL_WRITE, LIVE = "OFFLINE_DRY_RUN", "OFFLINE_LOCAL_WRITE", "LIVE_INDIA_WRIS_REQUESTS"
GIB = 1024 ** 3
# Discovery responses are small (the archived state list is 2,175 bytes); these defaults are ASSUMED
# upper estimates until Phase A measures them, so the preflight needs an operator approval reference.
DEFAULT_DISCOVERY_BYTES_PER_RESPONSE = 64 * 1024
DEFAULT_SIDECAR_BYTES = 4 * 1024
# Data pages hold up to page_size (1,000) records; the M2 sample averaged about 516 bytes per record
# including sidecars (one district). 1 MiB per response is an ASSUMED upper estimate until at least 20
# data responses of the checkpoint are archived; then the measured sizes (p95, at least 1.5 x mean) are used.
DEFAULT_DATA_BYTES_PER_RESPONSE = 1024 * 1024
DEFAULT_DATA_SIDECAR_BYTES = 8 * 1024


def live_transport_factory(cfg, decision):
    """The real HTTPS transport. Called only after an allowed gate decision (never in tests).

    The transport re-checks ``decision`` before every send (m3_gate.transmission_problems, ADR-0015) and
    never sends more than ``decision.max_sendable`` requests.
    """
    from level1_groundwater.src.transport import urllib_transport   # imported lazily, behind the gate
    return urllib_transport(cfg.source["allowed_hosts"], authorization=decision)


@dataclass
class Env:
    """Everything the commands read or inject. Tests replace paths, clocks, transport and disk probe."""
    project_root: Path = PROJECT_ROOT
    config_path: Path | None = None
    project_cfg_path: Path = PROJECT_ROOT / "config" / "project.json"
    project_cfg: dict | None = None
    register_path: Path = gate.AUTH_REGISTER
    report_dir: Path | None = None
    data_report_dir: Path | None = None
    transport_factory: Callable | None = None
    utc_clock: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))
    sleep: Callable | None = None
    monotonic: Callable | None = None
    disk_usage: Callable = shutil.disk_usage
    out: TextIO | None = None

    def cfg(self):
        return load_config(self.config_path) if self.config_path else load_config()

    def project(self) -> dict:
        return self.project_cfg if self.project_cfg is not None else m3_paths.read_project_cfg(self.project_cfg_path)

    def reports(self) -> Path:
        d = self.report_dir if self.report_dir is not None else DEFAULT_REPORT_DIR
        return d if Path(d).is_absolute() else self.project_root / d

    def data_reports(self) -> Path:
        if self.data_report_dir is not None:
            d = self.data_report_dir
        elif self.report_dir is not None:
            d = Path(self.report_dir) / "data"
        else:
            d = DEFAULT_DATA_REPORT_DIR
        return d if Path(d).is_absolute() else self.project_root / d

    def under_root(self, p) -> Path:
        return Path(p) if Path(p).is_absolute() else self.project_root / p

    def emit(self, obj: dict) -> None:
        print(json.dumps(obj, indent=1, sort_keys=True, default=str), file=self.out or sys.stdout)


# ----------------------------------------------------------------------------- integration status
def collector_integration_applied() -> bool:
    """True only when the M2 collector's client is decision-bound for ``collection`` (IR-1 applied)."""
    src = inspect.getsource(col._client)
    return "m3_decision" in src and 'ctx.profile.name != "collection"' not in src


def live_blockers(project_cfg: dict, register_path: Path) -> list[str]:
    """Standing reasons why no live M3 request can be sent now (independent of any one invocation)."""
    out = []
    if not gate.M2_GATE_INTEGRATION:
        out.append("M2_GATE_INTEGRATION is False (m3_gate): every live decision is refused")
    if not collector_integration_applied():
        out.append("IR-1 not applied in collector._client: the M2 CLI 'collection' profile has no ledger budget; "
                   "M3 must not be set IN PROGRESS before it is applied (that status is the M2 CLI's only barrier)")
    ms = gate._milestones(project_cfg)
    if ms.get("M2") != "COMPLETED":
        out.append(f"M2 is {ms.get('M2')!r}, not COMPLETED")
    if ms.get("M3") != "IN PROGRESS":
        out.append(f"M3 is {ms.get('M3')!r}, not IN PROGRESS")
    reg = gate.register_path_is_absent_or_inactive(register_path)
    if not reg["active"]:
        out.append(f"no ACTIVE authorization in {reg['path']} (exists: {reg['exists']})")
    out += [f"register problem: {p}" for p in reg["problems"]]
    return out


# ----------------------------------------------------------------------------- helpers
def _record(register: tuple[list[dict], list[str]], authorization_id: str | None) -> dict | None:
    same = [r for r in register[0] if r.get("authorization_id") == authorization_id]
    return same[0] if len(same) == 1 else None


def _records_view(checkpoint: Path, cfg) -> list[dict] | None:
    if not Path(checkpoint).is_file():
        return None
    with mp.ReadOnlyRegistry(Path(checkpoint)) as reg:
        return md.task_records(reg, cfg.dataset_code, int(cfg.collection["empty_confirm_attempts"]))


def _evidence_problems(checkpoint: Path, raw_dir: Path) -> list[str]:
    """Archived discovery evidence must be intact before more discovery builds on it (fail closed)."""
    if not Path(checkpoint).is_file():
        return []
    with mp.ReadOnlyRegistry(Path(checkpoint)) as reg:
        drift = mp.registry_drift(reg, raw_dir)
    return [f"discovery evidence {p['kind']} {json.dumps(p['payload'], sort_keys=True)} attempt {p['attempt_uid']}: "
            f"{p['status']}" for p in drift.get("problems", [])]


def _scope_problems(record: dict | None, cfg) -> list[str]:
    if not record:
        return []
    sc = record.get("scope") or {}
    codes = sc.get("expected_state_codes")
    if record.get("phase") == "A" and codes:
        want = set(md.scope_task_ids(cfg.dataset_code, "A", list(codes)))
        if want != set(sc.get("task_ids") or []):
            return ["authorization scope task_ids do not equal the phase A tasks of its expected_state_codes"]
    return []


def preflight_inputs(max_requests: int, a) -> pre.SpaceInputs:
    measured = bool(getattr(a, "measured_sizes", False))
    basis = {k: (pre.MEASURED if measured else pre.ASSUMED)
             for k in ("bytes_per_response", "sidecar_bytes", "checkpoint_bytes_per_request")}
    return pre.SpaceInputs(planned_requests=max_requests, bytes_per_response=float(a.bytes_per_response),
                           sidecar_bytes=float(a.sidecar_bytes), reserve_bytes=int(float(a.reserve_gib) * GIB),
                           basis=basis)


def preflight_targets(profile, report_dir: Path) -> list[Path]:
    return [Path(profile.checkpoint_path).parent, Path(profile.raw_dir), Path(report_dir)]


def _planned(records: list[dict] | None, phase: str, cfg, authorized: set[str]) -> tuple[list[dict], list[str]]:
    """Tasks this invocation may send (inside the authorized scope) and tasks deferred as out of scope."""
    if records is None:
        if phase == "A":
            tid = md.scope_task_ids(cfg.dataset_code, "A", [])[0]
            return [{"task_id": tid, "kind": mp.KIND_STATES}], []
        return [], []
    q = md.phase_queue(records, phase)
    return ([{"task_id": r["task_id"], "kind": r["kind"]} for r in q if r["task_id"] in authorized],
            [r["task_id"] for r in q if r["task_id"] not in authorized])


# ----------------------------------------------------------------------------- commands
def cmd_status(a, env: Env) -> int:
    cfg = env.cfg()
    prof = cfg.profile(COLLECTION_PROFILE)
    cp = Path(prof.checkpoint_path)
    project = env.project()
    register = gate.load_register(env.register_path)
    out: dict = {"command": "status", "version": M3_COLLECT_VERSION, "network_requests_sent": 0,
                 "live_execution": "BLOCKED" if live_blockers(project, env.register_path) else "GATE_MAY_ALLOW",
                 "live_blockers": live_blockers(project, env.register_path),
                 "m2_gate_integration": gate.M2_GATE_INTEGRATION,
                 "collector_integration_applied": collector_integration_applied(),
                 "register": gate.register_path_is_absent_or_inactive(env.register_path),
                 "checkpoint": {"path": str(cp), "exists": cp.is_file()}}
    try:
        recs = _records_view(cp, cfg)
        out["authorizations"] = [{**rep.authorization_usage(cp, r), "record_problems": gate.validate_record(r)}
                                 for r in register[0]
                                 if isinstance(r.get("checkpoint"), str)
                                 and mp._same_file(gate._cp_path(r["checkpoint"], env.project_root), cp)]
        if recs is not None:
            cats = {}
            for r in recs:
                cats.setdefault(r["kind"], {}).setdefault(rep.category(r["outcome"]), 0)
                cats[r["kind"]][rep.category(r["outcome"])] += 1
            out["discovery_tasks"] = {"by_kind_and_category": cats,
                                      "needs_review": md.summary(recs)["needs_review"]}
            out["missing_reports"] = {r["authorization_id"]: rep.missing_reports(
                cp, env.reports() if r.get("phase") in ("A", "B") else env.data_reports(), r["phase"],
                r["authorization_id"]) for r in register[0] if r.get("phase") in gate.PHASES}
    except (mp.PlanningError, sqlite3.Error) as exc:
        out["checkpoint"]["error"] = f"{type(exc).__name__}: {exc}"
    out["nationwide_claim"] = "NONE (no nationwide coverage is claimed from a partial registry)"
    env.emit(out)
    return EXIT_OK


def _parse_date(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def cmd_dates(a, env: Env) -> int:
    now = datetime.fromisoformat(a.now) if a.now else env.utc_clock()
    try:
        seg = mt.collection_segments(now, _parse_date(a.start), _parse_date(a.end), a.include_recent)
    except (mt.DatePolicyError, ValueError) as exc:
        env.emit({"command": "dates", "status": "REFUSED", "error": f"{type(exc).__name__}: {exc}"})
        return EXIT_REFUSED
    env.emit({"command": "dates", "status": "OK", **seg})
    return EXIT_OK


def cmd_preflight(a, env: Env) -> int:
    cfg = env.cfg()
    prof = cfg.profile(COLLECTION_PROFILE)
    if not (isinstance(a.max_requests, int) and a.max_requests > 0):
        env.emit({"command": "preflight", "status": "REFUSED", "error": "--max-requests must be a positive integer"})
        return EXIT_REFUSED
    res = pre.preflight(preflight_targets(prof, env.reports()), preflight_inputs(a.max_requests, a),
                        a.preflight_approval, disk_usage=env.disk_usage)
    env.emit({"command": "preflight", "status": "OK" if res["decision"] in pre.GO else "REFUSED", **res})
    return EXIT_OK if res["decision"] in pre.GO else EXIT_REFUSED


def cmd_record_hash(a, env: Env) -> int:
    """Hash of one record, a draft file ({"draft_record": ...}) or every record of a register ({"records": [...]})."""
    doc = json.loads(Path(a.file).read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        env.emit({"command": "record-hash", "status": "REFUSED", "error": "expected a JSON object"})
        return EXIT_ERROR

    def one(rec: dict) -> dict:
        return {"authorization_id": rec.get("authorization_id"), "record_sha256": gate.record_sha256(rec),
                "matches_recorded": rec.get("record_sha256") == gate.record_sha256(rec),
                "validation_problems": gate.validate_record(rec)}

    if isinstance(doc.get("records"), list):                       # a register: one hash per record, never the whole file
        env.emit({"command": "record-hash", "schema": doc.get("schema"),
                  "records": [one(r) if isinstance(r, dict) else {"error": "record is not an object"}
                              for r in doc["records"]]})
        return EXIT_OK
    env.emit({"command": "record-hash", **one(doc.get("draft_record", doc))})
    return EXIT_OK


def cmd_draft(a, env: Env) -> int:
    """A DRAFT phase A record from the state list archived in a checkpoint (default: the M2 sample)."""
    cfg = env.cfg()
    source_cp = Path(a.source_checkpoint) if a.source_checkpoint else cfg.profile("sample").checkpoint_path
    raw_dir = next((p.raw_dir for p in cfg.profiles.values() if mp._same_file(p.checkpoint_path, source_cp)), None)
    out_path = Path(a.out) if Path(a.out).is_absolute() else env.project_root / a.out
    rel = out_path.resolve().relative_to(Path(env.project_root).resolve()) if out_path.resolve().is_relative_to(
        Path(env.project_root).resolve()) else None
    if rel is None or rel.parts[:1] == ("data",) or out_path.exists():
        env.emit({"command": "draft", "status": "REFUSED",
                  "error": "--out must be a new file inside the project and outside data/"})
        return EXIT_REFUSED
    before = mp.file_sha256(source_cp)
    with mp.ReadOnlyRegistry(source_cp) as reg:
        tasks = md.task_records(reg, cfg.dataset_code, int(cfg.collection["empty_confirm_attempts"]))
        drift = mp.registry_drift(reg, raw_dir)
        states = [(r[0], r[1]) for r in reg.con.execute(
            "SELECT state_code, state_name_source FROM geo_states WHERE registry_source=? ORDER BY state_code",
            (geo.SRC_MASTER,))]
    st = next((t for t in tasks if t["kind"] == mp.KIND_STATES), None)
    st_check = next((p for p in drift.get("problems", []) if p["kind"] == mp.KIND_STATES), None)
    if st is None or st["outcome"] != md.O_VERIFIED or st_check is not None or not states:
        env.emit({"command": "draft", "status": "REFUSED",
                  "error": "the source checkpoint has no verified, archive-consistent state list",
                  "state_list_task": st and st["outcome"], "archive_problem": st_check})
        return EXIT_REFUSED
    codes = [c for c, _ in states]
    req = mp.phase_a_requirement(codes)
    cap = a.max_requests or req["cap"]
    target_cp = Path(cfg.profile(COLLECTION_PROFILE).checkpoint_path)
    try:
        target_rel = target_cp.resolve().relative_to(Path(env.project_root).resolve()).as_posix()
    except ValueError:
        target_rel = str(target_cp)
    rec = gate.draft_record(a.authorization_id, "A", target_rel, cap, min(a.per_run_limit, cap),
                            [mp.KIND_STATES, mp.KIND_DISTRICTS],
                            {"task_ids": md.scope_task_ids(cfg.dataset_code, "A", codes), "expected_state_codes": codes})
    doc = {"purpose": "DRAFT ONLY - not an authorization. Activation (status ACTIVE, authorized_by, authorized_date, "
                      "re-hash, append to config/m3_authorizations.json) is the user's act.",
           "generated_by": M3_COLLECT_VERSION, "generated_utc": env.utc_clock().isoformat(),
           "source_state_list": {"checkpoint": str(source_cp), "checkpoint_sha256": before,
                                 "attempt_uid": st["evidence"]["attempt_uid"], "body_sha256": st["evidence"]["body_sha256"],
                                 "states": [{"state_code": c, "state_name": n} for c, n in states]},
           "requirement": req, "draft_record": rec}
    if mp.file_sha256(source_cp) != before:
        env.emit({"command": "draft", "status": "REFUSED", "error": "source checkpoint changed while reading"})
        return EXIT_REFUSED
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    env.emit({"command": "draft", "status": "DRAFT_WRITTEN", "out": str(out_path), "cap": cap,
              "state_codes": len(codes), "record_sha256": rec["record_sha256"], "record_status": rec["status"]})
    return EXIT_OK


def _report_and_emit(env: Env, cfg, prof, phase, record, run, usage_before, now, extra: dict) -> int:
    project = env.project()
    try:
        report = rep.build(prof.checkpoint_path, cfg, phase=phase, record=record, run=run, usage_before=usage_before,
                           now=now, raw_dir=prof.raw_dir, today=mt.local_today(now))
        paths = rep.write(report, env.reports(), project, env.project_root)
    except Exception as exc:                                         # noqa: BLE001 - reported, never hidden
        env.emit({**extra, "status": "REPORT_WRITE_FAILED", "run": run, "error": f"{type(exc).__name__}: {exc}",
                  "note": "the next invocation of this authorization is refused until `report` succeeds"})
        return EXIT_STOP
    o = report["outcome"]
    env.emit({**extra, "status": run.get("run_status") if run else "REPORTED", "outcome": o,
              "requests": {"authorization": report["requests"]["authorization"],
                           "sent_this_invocation": report["requests"]["sent_this_invocation"]},
              "tasks": report["tasks"]["phase_counts_by_category"],
              "remaining_in_phase": report["tasks"]["remaining_in_phase"],
              "state_list_change": report["state_list_change"], "coverage_claim": report["coverage_claim"]["claim"],
              "report": [str(p) for p in paths]})
    return {rep.DONE: EXIT_OK, rep.PAUSE: EXIT_PAUSE}.get(o["class"], EXIT_STOP if run else EXIT_OK)


def cmd_discover(a, env: Env) -> int:
    cfg = env.cfg()
    prof = cfg.profile(COLLECTION_PROFILE)
    cp = Path(prof.checkpoint_path)
    project = env.project()
    register = gate.load_register(env.register_path)
    record = _record(register, a.authorization_id)
    now = env.utc_clock()
    base = {"command": "discover", "phase": a.phase, "authorization_id": a.authorization_id,
            "checkpoint": str(cp), "version": M3_COLLECT_VERSION}
    local: list[str] = []
    if a.phase not in ("A", "B"):
        local.append(f"discovery phases are A and B, not {a.phase!r}")
    authorized = set((record or {}).get("scope", {}).get("task_ids") or [])
    records = None
    try:
        records = _records_view(cp, cfg)
        local += _evidence_problems(cp, prof.raw_dir)
        if record and a.phase in ("A", "B"):
            missing = rep.missing_reports(cp, env.reports(), a.phase, a.authorization_id)
            local += [f"run {r} of {a.authorization_id} has no phase report: run `m3_collect.py report "
                      f"--phase {a.phase} --authorization-id {a.authorization_id} --run-id {r}` first" for r in missing]
    except (mp.PlanningError, sqlite3.Error) as exc:
        local.append(f"checkpoint unreadable: {type(exc).__name__}: {exc}")
    local += _scope_problems(record, cfg)
    planned, deferred = _planned(records, a.phase, cfg, authorized) if a.phase in ("A", "B") else ([], [])
    max_requests = a.max_requests
    pf = (pre.preflight(preflight_targets(prof, env.reports()), preflight_inputs(max_requests, a), a.preflight_approval,
                        disk_usage=env.disk_usage)
          if isinstance(max_requests, int) and not isinstance(max_requests, bool) and max_requests > 0
          else {"decision": pre.BLOCKED_INPUT, "reasons": ["--max-requests must be a positive integer"]})
    decision = gate.evaluate(phase=a.phase, authorization_id=a.authorization_id, max_requests=max_requests,
                             checkpoint=cp, profile_name=COLLECTION_PROFILE, planned=planned, project_cfg=project,
                             preflight=pf, register=register,
                             forbidden_checkpoints=[cfg.profile("sample").checkpoint_path], project_root=env.project_root)
    if local or not decision.allowed:
        env.emit({**base, "status": "REFUSED", "network_requests_sent": 0, "reasons": local + list(decision.reasons),
                  "preflight": {"decision": pf.get("decision"), "reasons": pf.get("reasons")},
                  "out_of_scope_deferred": deferred})
        return EXIT_REFUSED
    transport = env.transport_factory(cfg) if env.transport_factory else live_transport_factory(cfg, decision)
    ctx = col.Context(cfg, prof, transport=transport, today=mt.local_today(now), sleep=env.sleep,
                      utc_clock=env.utc_clock, monotonic=env.monotonic)
    usage_before = rep.authorization_usage(cp, record)
    base.update(decision={"max_sendable": decision.max_sendable, "checkpoint_ceiling": decision.checkpoint_ceiling,
                          "run_tag": decision.run_tag}, preflight=pf.get("decision"), out_of_scope_deferred=deferred)
    try:
        run = md.run_phase(ctx, decision, a.phase, project)
    except md.DiscoveryRefused as exc:
        env.emit({**base, "status": "REFUSED", "network_requests_sent": 0, "reasons": [str(exc)]})
        return EXIT_REFUSED
    except KeyboardInterrupt:
        runs = rep.tagged_runs(cp, decision.run_tag)
        last = runs[-1] if runs else {"run_id": None, "status": "INTERRUPTED"}
        code = _report_and_emit(env, cfg, prof, a.phase, record,
                                {"run_id": last["run_id"], "run_status": last["status"]}, usage_before, env.utc_clock(),
                                {**base, "interrupted": True})
        return EXIT_INTERRUPTED if code != EXIT_ERROR else code
    return _report_and_emit(env, cfg, prof, a.phase, record, run, usage_before, env.utc_clock(), base)


def cmd_report(a, env: Env) -> int:
    cfg = env.cfg()
    prof = cfg.profile(COLLECTION_PROFILE)
    record = _record(gate.load_register(env.register_path), a.authorization_id)
    runs = rep.tagged_runs(prof.checkpoint_path, gate.run_tag(a.phase, a.authorization_id))
    hit = [r for r in runs if r["run_id"] == a.run_id]
    if not hit:
        env.emit({"command": "report", "status": "REFUSED", "error": f"no run {a.run_id} tagged for {a.authorization_id}"})
        return EXIT_REFUSED
    run = {"run_id": a.run_id, "run_status": hit[0]["status"]}
    return _report_and_emit(env, cfg, prof, a.phase, record, run, None, env.utc_clock(),
                            {"command": "report", "regenerated": True})


# ----------------------------------------------------------------------------- data phases C and D
def round_profile(cfg, round_id: str | None) -> Profile:
    """The collection profile of a round: R00 is the configured ``collection`` profile; R01..R99 get their own
    checkpoint, raw folder, export and audit folders next to it (``m3_revisit.round_storage`` names)."""
    base = cfg.profile(COLLECTION_PROFILE)
    if round_id in (None, "", rv.BASE_ROUND):
        return base
    n = rv.round_number(round_id)
    if n < 1:
        raise rv.RevisitError(f"invalid round {round_id!r}")
    cp, raw = Path(base.checkpoint_path), Path(base.raw_dir)
    return Profile(name=f"{COLLECTION_PROFILE}_{round_id}", request_budget=None,
                   checkpoint_path=cp.with_name(f"{cp.stem}_revisit_{round_id}{cp.suffix}"),
                   raw_dir=raw.parent / "revisit" / round_id,
                   processed_dir=Path(base.processed_dir) / f"revisit_{round_id}",
                   audit_dir=Path(base.audit_dir) / "revisit" / round_id, requires_m3_authorization=True)


def _spec_from_args(a, env: Env) -> dict:
    if getattr(a, "spec_file", None):
        doc = json.loads(env.under_root(a.spec_file).read_text(encoding="utf-8"))
        return doc.get("spec", doc) if isinstance(doc, dict) else doc
    return {"source": dat.REGISTRY, "start": a.start, "end": a.end, "states": a.states or [],
            "district_ids": a.district_ids or [],
            "probe_months": [int(m) for m in a.probe_months] if a.probe_months else
            (list(dat.DEFAULT_PROBE_MONTHS) if getattr(a, "phase", None) == "C" else None),
            "revisit_round": "R00"}


def phase_spec_problems(phase: str, spec: dict, round_id: str | None) -> list[str]:
    """Phase C is probes over the verified registry; phase D is full collection or a round window list."""
    p = []
    src = spec.get("source")
    if phase == "C" and not (src == dat.REGISTRY and spec.get("probe_months")):
        p.append("phase C scopes are REGISTRY probe scopes (probe_months)")
    if phase == "D" and src == dat.REGISTRY and spec.get("probe_months"):
        p.append("a probe scope belongs to phase C, not D")
    rid = round_id or rv.BASE_ROUND
    if src == dat.REGISTRY and rid != rv.BASE_ROUND:
        p.append("REGISTRY scopes run in the base round R00 only")
    if src == dat.WINDOW_LIST and spec.get("revisit_round") != rid:
        p.append(f"the scope belongs to round {spec.get('revisit_round')!r}, not {rid!r}")
    return p


def _data_sizes(a, prof) -> tuple[object, dict]:
    """Preflight inputs for data requests: operator values, else measured sizes, else ASSUMED defaults."""
    measured = dat.measured_sizes(prof.checkpoint_path, prof.raw_dir)
    ns = argparse.Namespace(bytes_per_response=a.bytes_per_response, sidecar_bytes=a.sidecar_bytes,
                            reserve_gib=a.reserve_gib, measured_sizes=a.measured_sizes)
    basis = "OPERATOR"
    if a.bytes_per_response is None:
        if measured and measured.get("sidecar_bytes"):
            ns.bytes_per_response, ns.sidecar_bytes, ns.measured_sizes = (measured["bytes_per_response"],
                                                                          measured["sidecar_bytes"], True)
            basis = "MEASURED_FROM_CHECKPOINT"
        else:
            ns.bytes_per_response, basis = DEFAULT_DATA_BYTES_PER_RESPONSE, "ASSUMED_DEFAULT"
    if ns.sidecar_bytes is None:
        ns.sidecar_bytes = DEFAULT_DATA_SIDECAR_BYTES
    return ns, {"basis": basis, "measured": measured}


def _scope_summary(scope: dict) -> dict:
    return {k: scope.get(k) for k in ("scope_id", "windows", "triples", "states", "date_range", "spec",
                                      "manifest_scope_id", "manifest_windows")} | {
        "unresolved_geography_not_in_scope": len(scope.get("excluded_unknown_geography", []))
        + len(scope.get("excluded_unresolved_spellings", [])),
        "unavailable_geography": len(scope.get("unavailable_geography", []))}


def cmd_scope(a, env: Env) -> int:
    cfg = env.cfg()
    prof = round_profile(cfg, a.round)
    spec = _spec_from_args(a, env)
    try:
        scope = dat.build_scope(spec, cfg, prof.checkpoint_path, prof.raw_dir, env.utc_clock())
    except dat.ScopeError as exc:
        env.emit({"command": "scope", "execution": OFFLINE_DRY_RUN, "status": "REFUSED", "error": str(exc),
                  "network_requests_sent": 0})
        return EXIT_REFUSED
    out = {"command": "scope", "execution": OFFLINE_DRY_RUN, "status": "OK", "network_requests_sent": 0,
           **_scope_summary(scope), "unregistered_windows": len(dat.unregistered(scope, prof.checkpoint_path)),
           "request_estimate": mp.estimate_requests(scope["windows"], cfg),
           "checkpoint": str(prof.checkpoint_path)}
    if a.out:
        target = env.under_root(a.out)
        m3_paths.guard_m3_write(target, env.project(), env.project_root)
        if target.exists():
            raise FileExistsError(f"refusing to overwrite {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"spec": scope["spec"], "scope_id": scope["scope_id"], "rows": scope["rows"]},
                                     indent=1, sort_keys=True) + "\n", encoding="utf-8")
        out["out"] = str(target)
    env.emit(out)
    return EXIT_OK


def cmd_draft_data(a, env: Env) -> int:
    """A DRAFT phase C/D record for a scope. The cap is the operator's (never invented); never ACTIVE."""
    cfg = env.cfg()
    prof = round_profile(cfg, a.round)
    spec = _spec_from_args(a, env)
    out_path = env.under_root(a.out)
    rel = out_path.resolve().relative_to(Path(env.project_root).resolve()) if out_path.resolve().is_relative_to(
        Path(env.project_root).resolve()) else None
    probs = []
    if rel is None or rel.parts[:1] == ("data",) or out_path.exists():
        probs.append("--out must be a new file inside the project and outside data/")
    if not (isinstance(a.max_requests, int) and a.max_requests > 0):
        probs.append("--max-requests (the proposed cap) is required: a budget is the user's decision, never derived")
    try:
        scope = dat.build_scope(spec, cfg, prof.checkpoint_path, prof.raw_dir, env.utc_clock())
        probs += phase_spec_problems(a.phase, scope["spec"], a.round)
    except dat.ScopeError as exc:
        scope, probs = None, probs + [str(exc)]
    if probs:
        env.emit({"command": "draft-data", "execution": OFFLINE_LOCAL_WRITE, "status": "REFUSED", "reasons": probs})
        return EXIT_REFUSED
    try:
        target_rel = Path(prof.checkpoint_path).resolve().relative_to(Path(env.project_root).resolve()).as_posix()
    except ValueError:
        target_rel = str(prof.checkpoint_path)
    rec = gate.draft_record(a.authorization_id, a.phase, target_rel, a.max_requests, min(a.per_run_limit, a.max_requests),
                            ["data"], {"scope_id": scope["scope_id"], "manifest": scope["spec"]})
    doc = {"purpose": "DRAFT ONLY - not an authorization. Activation (status ACTIVE, authorized_by, authorized_date, "
                      "re-hash, append to config/m3_authorizations.json) is the user's act.",
           "generated_by": M3_COLLECT_VERSION, "generated_utc": env.utc_clock().isoformat(),
           "scope": _scope_summary(scope), "request_estimate": mp.estimate_requests(scope["windows"], cfg),
           "estimate_basis": "scenario assumptions (m3_planning.estimate_requests), not evidence; recompute from the "
                             "previous phase's ledger before activation",
           "draft_record": rec}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    env.emit({"command": "draft-data", "execution": OFFLINE_LOCAL_WRITE, "status": "DRAFT_WRITTEN", "out": str(out_path),
              "scope_id": scope["scope_id"], "windows": scope["windows"], "record_status": rec["status"],
              "record_sha256": rec["record_sha256"]})
    return EXIT_OK


def cmd_plan(a, env: Env) -> int:
    """Register a scope's windows (local checkpoint write, no request). Requires M3 IN PROGRESS."""
    cfg = env.cfg()
    project = env.project()
    prof = round_profile(cfg, a.round)
    now = env.utc_clock()
    spec = _spec_from_args(a, env)
    if a.authorization_id:
        rec = _record(gate.load_register(env.register_path), a.authorization_id)
        spec = ((rec or {}).get("scope") or {}).get("manifest") or {}
    probs = []
    if gate._milestones(project).get("M3") != "IN PROGRESS":
        probs.append("M3 is not IN PROGRESS: no M3 checkpoint may be written")
    probs += m3_paths.guard_profile(prof, project, env.project_root)
    scope = None
    try:
        scope = dat.build_scope(spec, cfg, prof.checkpoint_path, prof.raw_dir, now)
        probs += [p for p in phase_spec_problems("D" if not spec.get("probe_months") else "C", scope["spec"], a.round)]
    except dat.ScopeError as exc:
        probs.append(str(exc))
    if probs:
        env.emit({"command": "plan", "execution": OFFLINE_LOCAL_WRITE, "status": "REFUSED", "reasons": probs,
                  "network_requests_sent": 0})
        return EXIT_REFUSED
    res = dat.register_scope(scope, cfg, prof, mt.local_today(now), "m3-plan")
    env.emit({"command": "plan", "execution": OFFLINE_LOCAL_WRITE, "status": "REGISTERED", "network_requests_sent": 0,
              "scope_id": scope["scope_id"], "checkpoint": str(prof.checkpoint_path), **res})
    return EXIT_OK


def _data_report(env: Env, cfg, prof, phase, record, run_id, run_out, scope, usage_before, pf, extra: dict) -> int:
    try:
        report = dat.build_run_report(prof.checkpoint_path, prof, cfg, phase=phase, record=record, run_id=run_id,
                                      run_out=run_out, scope=scope, usage_before=usage_before, now=env.utc_clock(),
                                      preflight=pf)
        paths = dat.write_run_report(report, env.data_reports(), env.project(), env.project_root)
    except Exception as exc:                                         # noqa: BLE001 - reported, never hidden
        env.emit({**extra, "status": "REPORT_WRITE_FAILED", "run_id": run_id, "error": f"{type(exc).__name__}: {exc}",
                  "note": "the next invocation of this authorization is refused until `data-report` succeeds"})
        return EXIT_STOP
    env.emit({**extra, "status": report["outcome"]["run_status"], "outcome": report["outcome"], "run_id": run_id,
              "requests": {k: report["requests"][k] for k in ("executed_this_run", "retry_attempts",
                                                              "uncertain_or_reserved", "remaining_budget")},
              "windows": {k: v for k, v in report["windows"].items() if k != "needing_operator"},
              "observations": report["observations"], "report": [str(p) for p in paths]})
    return {rep.DONE: EXIT_OK, rep.PAUSE: EXIT_PAUSE}.get(report["outcome"]["class"], EXIT_STOP)


def cmd_collect(a, env: Env) -> int:
    """One bounded data invocation (phase C probes / phase D collection) through the gate and the M2 collector."""
    cfg = env.cfg()
    project = env.project()
    now = env.utc_clock()
    base = {"command": "collect", "execution": LIVE, "phase": a.phase, "authorization_id": a.authorization_id,
            "round": a.round or rv.BASE_ROUND, "version": M3_COLLECT_VERSION}
    local: list[str] = []
    try:
        prof = round_profile(cfg, a.round)
    except rv.RevisitError as exc:
        env.emit({**base, "status": "REFUSED", "network_requests_sent": 0, "reasons": [str(exc)]})
        return EXIT_REFUSED
    cp = Path(prof.checkpoint_path)
    base["checkpoint"] = str(cp)
    register = gate.load_register(env.register_path)
    record = _record(register, a.authorization_id)
    scope = None
    spec = ((record or {}).get("scope") or {}).get("manifest")
    if record is not None and not isinstance(spec, dict):
        local.append("the authorization record has no scope.manifest specification; its scope cannot be rebuilt")
    elif isinstance(spec, dict):
        local += phase_spec_problems(a.phase, spec, a.round)
        try:
            scope = dat.build_scope(spec, cfg, cp, None, now)  # raw_dir=None: no per-body mode scan
        except (dat.ScopeError, mp.PlanningError, sqlite3.Error) as exc:
            local.append(f"scope cannot be rebuilt: {type(exc).__name__}: {exc}")
    if scope is not None:
        try:
            missing = dat.unregistered(scope, cp)
            if missing:
                local.append(f"{len(missing)} scope window(s) are not registered: run `m3_collect.py plan "
                             f"--authorization-id {a.authorization_id}` first (local, no request)")
            if spec.get("source") == dat.REGISTRY:
                local += _evidence_problems(cp, prof.raw_dir)
            local += [f"run {r} of {a.authorization_id} has no data report: run `m3_collect.py data-report --phase "
                      f"{a.phase} --authorization-id {a.authorization_id} --run-id {r}` first"
                      for r in rep.missing_reports(cp, env.data_reports(), a.phase, a.authorization_id)]
        except (mp.PlanningError, sqlite3.Error) as exc:
            local.append(f"checkpoint unreadable: {type(exc).__name__}: {exc}")
    local += m3_paths.guard_profile(prof, project, env.project_root)
    sizes, size_basis = _data_sizes(a, prof)
    max_requests = a.max_requests
    pf = (pre.preflight(preflight_targets(prof, env.data_reports()), preflight_inputs(max_requests, sizes),
                        a.preflight_approval, disk_usage=env.disk_usage)
          if isinstance(max_requests, int) and not isinstance(max_requests, bool) and max_requests > 0
          else {"decision": pre.BLOCKED_INPUT, "reasons": ["--max-requests must be a positive integer"]})
    pf = {**pf, "size_basis": size_basis}
    decision = gate.evaluate(phase=a.phase, authorization_id=a.authorization_id, max_requests=max_requests,
                             checkpoint=cp, profile_name=prof.name,
                             planned=[{"task_id": i, "kind": "data"} for i in (scope or {}).get("window_ids", [])],
                             project_cfg=project, preflight=pf, register=register,
                             manifest_scope_id=(scope or {}).get("scope_id"),
                             forbidden_checkpoints=[cfg.profile("sample").checkpoint_path], project_root=env.project_root)
    if local or not decision.allowed or scope is None:
        env.emit({**base, "status": "REFUSED", "network_requests_sent": 0,
                  "reasons": local + list(decision.reasons) + ([] if scope is not None or local or decision.reasons
                                                               else ["no data scope"]),
                  "preflight": {"decision": pf.get("decision"), "reasons": pf.get("reasons"),
                                "size_basis": size_basis["basis"]}})
        return EXIT_REFUSED
    decision = dataclasses.replace(decision, authorized_window_ids=tuple(scope["window_ids"]))
    transport = env.transport_factory(cfg) if env.transport_factory else live_transport_factory(cfg, decision)
    ctx = col.Context(cfg, prof, transport=transport, today=mt.local_today(now), sleep=env.sleep,
                      utc_clock=env.utc_clock, monotonic=env.monotonic, m3_decision=decision, project_status=project)
    usage_before = rep.authorization_usage(cp, record)
    base.update(decision={"max_sendable": decision.max_sendable, "checkpoint_ceiling": decision.checkpoint_ceiling,
                          "run_tag": decision.run_tag, "scope_id": decision.scope_id},
                preflight=pf.get("decision"), scope={"windows": scope["windows"], "triples": scope["triples"]})
    try:
        out = col.cmd_collect(ctx, "m3-collect", None, {"window_ids": list(scope["window_ids"])}, None, False,
                              authorize_m3=True, requeue_failed=a.requeue_failed, revalidate=a.revalidate)
    except col.Refused as exc:
        env.emit({**base, "status": "REFUSED", "network_requests_sent": 0, "reasons": [str(exc)]})
        return EXIT_REFUSED
    except Exception as exc:                                         # noqa: BLE001 - the run is still reported
        runs = rep.tagged_runs(cp, decision.run_tag)
        last = runs[-1] if runs else {"run_id": None, "status": "ERROR"}
        code = _data_report(env, cfg, prof, a.phase, record, last["run_id"], {"run_status": "ERROR", "note": str(exc)},
                            scope, usage_before, pf, {**base, "error": f"{type(exc).__name__}: {exc}"})
        return code if code == EXIT_STOP else EXIT_STOP
    out["decision_max_sendable"] = decision.max_sendable
    return _data_report(env, cfg, prof, a.phase, record, out.get("run_id"), out, scope, usage_before, pf, base)


def cmd_data_report(a, env: Env) -> int:
    cfg = env.cfg()
    prof = round_profile(cfg, a.round)
    record = _record(gate.load_register(env.register_path), a.authorization_id)
    runs = rep.tagged_runs(prof.checkpoint_path, gate.run_tag(a.phase, a.authorization_id))
    hit = [r for r in runs if r["run_id"] == a.run_id]
    spec = ((record or {}).get("scope") or {}).get("manifest")
    if not hit or not isinstance(spec, dict):
        env.emit({"command": "data-report", "status": "REFUSED",
                  "error": f"no run {a.run_id} tagged for {a.authorization_id}, or no scope in its record"})
        return EXIT_REFUSED
    scope = dat.build_scope(spec, cfg, prof.checkpoint_path, None, env.utc_clock())
    return _data_report(env, cfg, prof, a.phase, record, a.run_id, None, scope, None, None,
                        {"command": "data-report", "execution": OFFLINE_LOCAL_WRITE, "regenerated": True})


def cmd_availability(a, env: Env) -> int:
    cfg = env.cfg()
    prof = round_profile(cfg, a.round)
    if a.authorization_id:
        rec = _record(gate.load_register(env.register_path), a.authorization_id)
        spec = ((rec or {}).get("scope") or {}).get("manifest") or {}
    else:
        a.phase = "C"
        spec = _spec_from_args(a, env)
    try:
        scope = dat.build_scope(spec, cfg, prof.checkpoint_path, prof.raw_dir, env.utc_clock())
        res = dat.availability(prof.checkpoint_path, prof.raw_dir, scope)
    except (dat.ScopeError, mp.PlanningError) as exc:
        env.emit({"command": "availability", "execution": OFFLINE_DRY_RUN, "status": "REFUSED", "error": str(exc)})
        return EXIT_REFUSED
    out = {"command": "availability", "execution": OFFLINE_DRY_RUN, "status": "OK", "network_requests_sent": 0,
           "summary": res["summary"], "basis": res["basis"], "scope_id": res["scope_id"]}
    if a.out:
        target = m3_paths.guard_m3_write(env.under_root(a.out), env.project(), env.project_root)
        if target.exists():
            raise FileExistsError(f"refusing to overwrite {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(res, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
        out["out"] = str(target)
    else:
        out["triples"] = res["triples"]
    env.emit(out)
    return EXIT_OK


def cmd_coverage(a, env: Env) -> int:
    cfg = env.cfg()
    prof = round_profile(cfg, a.round)
    res = dat.coverage_audit(prof.checkpoint_path, cfg, prof.raw_dir, a.read_archive)
    out = {"command": "coverage", "execution": OFFLINE_DRY_RUN, "status": "OK", "network_requests_sent": 0,
           "claim": res["claim"], "claim_reasons": res["claim_reasons"]}
    if a.out:
        target = m3_paths.guard_m3_write(env.under_root(a.out), env.project(), env.project_root)
        if target.exists():
            raise FileExistsError(f"refusing to overwrite {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(res, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
        out["out"] = str(target)
    else:
        out["coverage"] = res
    env.emit(out)
    return EXIT_OK


def cmd_verify(a, env: Env) -> int:
    cfg = env.cfg()
    prof = round_profile(cfg, a.round)
    res = col.cmd_verify(col.Context(cfg, prof))
    env.emit({"command": "verify", "execution": OFFLINE_DRY_RUN, "network_requests_sent": 0, **res})
    return EXIT_OK if res.get("status") == "PASS" else EXIT_ERROR


def cmd_export(a, env: Env) -> int:
    """Verified observation export (manual / telemetric / unclassified tables), audit tables, coverage and
    dataset metadata. Refused unless verification passes (M2 rule) and M3's write areas are open."""
    cfg = env.cfg()
    project = env.project()
    prof = round_profile(cfg, a.round)
    probs = m3_paths.guard_profile(prof, project, env.project_root)
    if probs:
        env.emit({"command": "export", "execution": OFFLINE_LOCAL_WRITE, "status": "REFUSED", "reasons": probs})
        return EXIT_REFUSED
    try:
        res = col.cmd_audit(col.Context(cfg, prof))
    except col.Refused as exc:
        env.emit({"command": "export", "execution": OFFLINE_LOCAL_WRITE, "status": "REFUSED", "reasons": [str(exc)]})
        return EXIT_REFUSED
    out = {"command": "export", "execution": OFFLINE_LOCAL_WRITE, "network_requests_sent": 0,
           "status": res.get("status"), "export": res.get("export"), "normalisation": res.get("normalisation")}
    if res.get("status") == "PASS":
        meta = m3_paths.guard_m3_write(Path(prof.audit_dir) / "dataset_metadata.json", project, env.project_root)
        meta.write_text(json.dumps({**dat.dataset_metadata(cfg), "coverage_claim":
                                    dat.coverage_audit(prof.checkpoint_path, cfg)["claim"]}, indent=1, sort_keys=True)
                        + "\n", encoding="utf-8")
        out["dataset_metadata"] = str(meta)
    env.emit(out)
    return EXIT_OK if res.get("status") == "PASS" else EXIT_ERROR


def cmd_revisit_plan(a, env: Env) -> int:
    cfg = env.cfg()
    now = env.utc_clock()
    today = mt.local_today(now)
    prof = cfg.profile(COLLECTION_PROFILE)
    rounds_path = env.under_root(a.rounds_file or DEFAULT_ROUNDS_FILE)
    previous = json.loads(rounds_path.read_text(encoding="utf-8")).get("rounds", []) if rounds_path.exists() else []
    with mp.ReadOnlyRegistry(Path(prof.checkpoint_path)) as reg:
        schedule = mp.revisit_schedule(reg, cfg, today)
    storage = [s for n in range(1, 100) for s in rv.round_storage(n).values() if (env.project_root / s).exists()]
    res = rv.next_round(previous, schedule, today, existing_storage=storage)
    out = {"command": "revisit-plan", "execution": OFFLINE_DRY_RUN, "network_requests_sent": 0, **res}
    if res.get("decision") == "NEW_ROUND":
        r = res["round"]
        out["scope_spec"] = {"source": dat.WINDOW_LIST, "origin": "REVISIT", "revisit_round": r["round_id"],
                             "windows": r["windows"], "evidence_sha256": r["round_key"]}
    env.emit(out)
    return EXIT_OK


def cmd_recovery_diagnose(a, env: Env) -> int:
    cfg = env.cfg()
    prof = round_profile(cfg, a.round)
    ctx = col.Context(cfg, prof)
    bundle = recov.diagnose(prof.checkpoint_path, cfg, ctx.archive(), a.window_id, env.utc_clock())
    out_dir = env.under_root(a.out_dir or DEFAULT_RECOVERY_DIR)
    written = recov.write_bundle(bundle, out_dir, env.project(), env.project_root)
    env.emit({"command": "recovery-diagnose", "execution": OFFLINE_LOCAL_WRITE, "network_requests_sent": 0,
              "status": "BUNDLE_WRITTEN", "window_status": bundle["window"]["status"],
              "validator_issues": bundle["validator_issues"], "recoverable": bundle["recoverable"], **written})
    return EXIT_OK


def cmd_recovery_decide(a, env: Env) -> int:
    log = env.under_root(a.log or DEFAULT_RECOVERY_DIR / "decisions.jsonl")
    try:
        e = recov.append_decision(log, decision_id=a.decision_id, bundle_path=env.under_root(a.bundle), action=a.action,
                                  decided_by=a.decided_by, reason=a.reason, now=env.utc_clock(),
                                  target_round=a.target_round, project_cfg=env.project(),
                                  project_root=env.project_root)
    except (recov.RecoveryError, rv.RevisitError) as exc:
        env.emit({"command": "recovery-decide", "execution": OFFLINE_LOCAL_WRITE, "status": "REFUSED", "error": str(exc)})
        return EXIT_REFUSED
    env.emit({"command": "recovery-decide", "execution": OFFLINE_LOCAL_WRITE, "status": "APPENDED", "entry": e})
    return EXIT_OK


def cmd_recovery_verify(a, env: Env) -> int:
    log = env.under_root(a.log or DEFAULT_RECOVERY_DIR / "decisions.jsonl")
    probs = recov.verify_log(log, env.project_root)
    env.emit({"command": "recovery-verify", "execution": OFFLINE_DRY_RUN, "status": "INTACT" if not probs else "BROKEN",
              "entries": len(recov.read_log(log)) if not probs or log.exists() else 0, "problems": probs})
    return EXIT_OK if not probs else EXIT_ERROR


def cmd_recovery_scope(a, env: Env) -> int:
    log = env.under_root(a.log or DEFAULT_RECOVERY_DIR / "decisions.jsonl")
    try:
        spec = recov.recollection_scope(log, a.round, env.project_root)
    except (recov.RecoveryError, rv.RevisitError) as exc:
        env.emit({"command": "recovery-scope", "execution": OFFLINE_DRY_RUN, "status": "REFUSED", "error": str(exc)})
        return EXIT_REFUSED
    env.emit({"command": "recovery-scope", "execution": OFFLINE_DRY_RUN, "status": "OK", "scope_spec": spec})
    return EXIT_OK


# ----------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="m3_collect", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    s = sub.add_parser("dates")
    s.add_argument("--start")
    s.add_argument("--end")
    s.add_argument("--include-recent", action="store_true")
    s.add_argument("--now", help="aware ISO timestamp for reproducible checks (default: the system clock)")

    def preflight_opts(p):
        p.add_argument("--max-requests", type=int, required=False, default=None)
        p.add_argument("--bytes-per-response", type=float, default=DEFAULT_DISCOVERY_BYTES_PER_RESPONSE)
        p.add_argument("--sidecar-bytes", type=float, default=DEFAULT_SIDECAR_BYTES)
        p.add_argument("--reserve-gib", type=float, default=pre.DEFAULT_RESERVE_BYTES / GIB)
        p.add_argument("--measured-sizes", action="store_true",
                       help="the per-request sizes were measured (otherwise they are ASSUMED and need --preflight-approval)")
        p.add_argument("--preflight-approval", default=None, help="operator approval reference for an UNCERTAIN estimate")

    preflight_opts(sub.add_parser("preflight"))
    s = sub.add_parser("discover")
    s.add_argument("--phase", required=True, choices=("A", "B"))
    s.add_argument("--authorization-id", required=True)
    preflight_opts(s)
    s = sub.add_parser("report")
    s.add_argument("--phase", required=True, choices=("A", "B"))
    s.add_argument("--authorization-id", required=True)
    s.add_argument("--run-id", required=True, type=int)
    s = sub.add_parser("draft")
    s.add_argument("--authorization-id", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--source-checkpoint", default=None)
    s.add_argument("--max-requests", type=int, default=None, help="default: the computed phase A cap")
    s.add_argument("--per-run-limit", type=int, default=20)
    s = sub.add_parser("record-hash")
    s.add_argument("file")

    def round_opt(p):
        p.add_argument("--round", default=None, help="revisit round R01..R99 (default: the base round R00)")

    def spec_opts(p):
        p.add_argument("--start", default=None, help="YYYY-MM-DD (default and earliest 2020-01-01)")
        p.add_argument("--end", default=None, help="YYYY-MM-DD inclusive (default: last complete month, IST; "
                                                   "a later end is refused, never shortened)")
        p.add_argument("--states", nargs="*", default=[], help="exact source state names (narrowing only)")
        p.add_argument("--district-ids", nargs="*", default=[], help="source district IDs (narrowing only)")
        p.add_argument("--probe-months", nargs="*", default=None, help="phase C probe months (default: 1 = January)")
        p.add_argument("--spec-file", default=None, help="JSON scope specification (e.g. a WINDOW_LIST round scope)")
        round_opt(p)

    s = sub.add_parser("scope")
    s.add_argument("--phase", choices=dat.DATA_PHASES, default="D")
    spec_opts(s)
    s.add_argument("--out", default=None)
    s = sub.add_parser("draft-data")
    s.add_argument("--phase", required=True, choices=dat.DATA_PHASES)
    s.add_argument("--authorization-id", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--max-requests", type=int, default=None, help="the proposed cap (required; the user decides)")
    s.add_argument("--per-run-limit", type=int, default=200)
    spec_opts(s)
    s = sub.add_parser("plan")
    s.add_argument("--authorization-id", default=None, help="register the scope of this authorization record")
    spec_opts(s)
    s = sub.add_parser("collect")
    s.add_argument("--phase", required=True, choices=dat.DATA_PHASES)
    s.add_argument("--authorization-id", required=True)
    s.add_argument("--max-requests", type=int, default=None)
    s.add_argument("--bytes-per-response", type=float, default=None,
                   help="default: measured from this checkpoint (>= 20 responses), else an ASSUMED 1 MiB")
    s.add_argument("--sidecar-bytes", type=float, default=None)
    s.add_argument("--reserve-gib", type=float, default=pre.DEFAULT_RESERVE_BYTES / GIB)
    s.add_argument("--measured-sizes", action="store_true")
    s.add_argument("--preflight-approval", default=None)
    s.add_argument("--requeue-failed", action="store_true",
                   help="retry FAILED/REVIEW_REQUIRED windows (Revision 7 conflicts stay blocked before any request)")
    s.add_argument("--revalidate", action="store_true", help="deep re-check of verified evidence first")
    round_opt(s)
    s = sub.add_parser("data-report")
    s.add_argument("--phase", required=True, choices=dat.DATA_PHASES)
    s.add_argument("--authorization-id", required=True)
    s.add_argument("--run-id", required=True, type=int)
    round_opt(s)
    s = sub.add_parser("availability")
    s.add_argument("--authorization-id", default=None)
    spec_opts(s)
    s.add_argument("--out", default=None)
    s = sub.add_parser("coverage")
    s.add_argument("--read-archive", action="store_true", help="also read archived pages for acquisition modes")
    s.add_argument("--out", default=None)
    round_opt(s)
    s = sub.add_parser("verify")
    round_opt(s)
    s = sub.add_parser("export")
    round_opt(s)
    s = sub.add_parser("revisit-plan")
    s.add_argument("--rounds-file", default=None)
    s = sub.add_parser("recovery-diagnose")
    s.add_argument("--window-id", required=True)
    s.add_argument("--out-dir", default=None)
    round_opt(s)
    s = sub.add_parser("recovery-decide")
    s.add_argument("--decision-id", required=True)
    s.add_argument("--bundle", required=True)
    s.add_argument("--action", required=True, choices=recov.ACTIONS)
    s.add_argument("--target-round", default=None)
    s.add_argument("--decided-by", required=True)
    s.add_argument("--reason", required=True)
    s.add_argument("--log", default=None)
    s = sub.add_parser("recovery-verify")
    s.add_argument("--log", default=None)
    s = sub.add_parser("recovery-scope")
    s.add_argument("--round", required=True)
    s.add_argument("--log", default=None)
    return ap


COMMANDS = {"status": cmd_status, "dates": cmd_dates, "preflight": cmd_preflight, "discover": cmd_discover,
            "report": cmd_report, "draft": cmd_draft, "record-hash": cmd_record_hash,
            "scope": cmd_scope, "draft-data": cmd_draft_data, "plan": cmd_plan, "collect": cmd_collect,
            "data-report": cmd_data_report, "availability": cmd_availability, "coverage": cmd_coverage,
            "verify": cmd_verify, "export": cmd_export, "revisit-plan": cmd_revisit_plan,
            "recovery-diagnose": cmd_recovery_diagnose, "recovery-decide": cmd_recovery_decide,
            "recovery-verify": cmd_recovery_verify, "recovery-scope": cmd_recovery_scope}


def main(argv: list[str] | None = None, env: Env | None = None) -> int:
    a = build_parser().parse_args(argv)
    env = env or Env()
    try:
        return COMMANDS[a.command](a, env)
    except (ConfigError, mp.PlanningError, m3_paths.UnsafePathError, OSError, ValueError, sqlite3.Error,
            recov.RecoveryError, rv.RevisitError, col.Refused) as exc:
        env.emit({"command": a.command, "status": "ERROR", "error": f"{type(exc).__name__}: {exc}",
                  "network_requests_sent": 0})
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
