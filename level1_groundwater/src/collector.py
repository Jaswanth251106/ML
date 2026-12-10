"""Command implementations. The CLI (collect_groundwater.py) only parses arguments and calls these."""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from . import CODE_VERSION
from . import geography as geo
from . import m3_time
from .api_client import (RETRY_BLOCK_CLEARED_THROUGH_KEY, RETRY_NOT_BEFORE_KEY, RETRY_NOT_BEFORE_REASON_KEY,
                         RETRY_OPERATOR_REVIEW_KEY, BudgetExhausted, CircuitOpenError, FatalLocalError, RetryBlocked,
                         RetryDeferred, WrisClient)
from .audit import COVERAGE_COLUMNS, ExportRefused, coverage, export_tables, normalise_profile, verify, write_csv
from .checkpoint import RESERVED, UNCERTAIN, Checkpoint, CheckpointError, LockedError, Window
from .config import GroundwaterConfig, Profile, m3_authorized
from .evidence import window_issues
from .pagination import StopRun, WindowExecutor
from .recovery import recover_ledger, repair_splits, restore_deadlines
from .request_planner import AliasMap, Pair, PlanError, apply_verified_aliases, filter_pairs, make_window, plan
from .response_archive import ResponseArchive
from .retry_policy import utc_now as default_utc_clock
from .transport import urllib_transport

log = logging.getLogger("groundwater")

# Exit codes (M2 correction, Codex defect 8): the code reflects what is left to do, not only how the process ended.
EXIT_OK = 0           # every window in scope verified (complete, empty, or split into verified children)
EXIT_ERROR = 1        # local error, verification FAIL, export refused
EXIT_REFUSED = 2      # refused by a safety control
EXIT_STOPPED = 3      # stopped early or resumable work remains (budget, deferral, interruption, pending windows)
EXIT_REVIEW = 4       # failed / review-required / blocked work remains, or the source is blocked for review

RUN_EXIT = {"COMPLETED": EXIT_OK,
            "PENDING_WORK_REMAINS": EXIT_STOPPED, "BUDGET_EXHAUSTED": EXIT_STOPPED, "DEFERRED_RETRY_AFTER": EXIT_STOPPED,
            "CIRCUIT_OPEN": EXIT_STOPPED, "INTERRUPTED": EXIT_STOPPED,
            "FAILED_WORK_REMAINS": EXIT_REVIEW, "STOPPED_BLOCKED": EXIT_REVIEW, "BLOCKED_OPERATOR_REVIEW": EXIT_REVIEW,
            "FAILED": EXIT_REVIEW,
            "FATAL_LOCAL_ERROR": EXIT_ERROR, "ERROR": EXIT_ERROR}

PENDING_STATES = ("PENDING", "RETRY_PENDING", "PARTIAL", "IN_PROGRESS")
FAILED_STATES = ("FAILED", "REVIEW_REQUIRED", "BLOCKED")


class Refused(RuntimeError):
    """A safety control refused the command."""


@dataclass
class Context:
    cfg: GroundwaterConfig
    profile: Profile
    transport: Callable | None = None
    today: date = field(default_factory=date.today)
    sleep: Callable[[float], None] | None = None
    project_config: Path | None = None
    utc_clock: Callable[[], datetime] | None = None    # injectable for offline tests (retry deadlines)
    monotonic: Callable[[], float] | None = None       # injectable for rate limiter / circuit breaker
    # M3 integration (IR-1, ADR-0014): an allowed m3_gate.GateDecision, set only by m3_collect.py after the
    # gate passed. Without it no M3 profile can build a client. ``project_status`` is the project.json
    # content the gate evaluated (so both checks read the same milestone status).
    m3_decision: object | None = None
    project_status: dict | None = None

    def archive(self) -> ResponseArchive:
        return ResponseArchive(self.profile.raw_dir, self.cfg.source["name"], self.cfg.dataset_code, CODE_VERSION)


def setup_logging(ctx: Context, command: str) -> logging.Handler:
    """Attach a per-invocation log file; the caller must pass the handler to ``close_logging``."""
    d = ctx.cfg.log_dir
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{ctx.profile.name}_{command}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.log"
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    handler.log_path = path
    return handler


def close_logging(handler: logging.Handler | None) -> None:
    if handler is not None:
        log.removeHandler(handler)
        handler.close()


def is_m3_profile(profile: Profile) -> bool:
    """Nationwide (M3) profiles: the configured ``collection`` profile and every profile that requires M3
    authorization (revisit rounds included). These never send a request without an allowed gate decision."""
    return bool(profile.requires_m3_authorization) or profile.name == "collection"


def _pos_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def m3_decision_problems(ctx: Context, phases: tuple[str, ...]) -> list[str]:
    """Why ``ctx.m3_decision`` cannot authorize requests of ``phases`` here (empty list: it can).

    Defence in depth behind m3_gate.evaluate: the decision must be an allowed GateDecision for one of the
    phases, carry positive cumulative and invocation budgets and a run tag, name this checkpoint, and,
    for data phases, carry the authorized window IDs whose hash is the authorized manifest scope.
    """
    from . import m3_gate                                   # local import: m3 modules never import the collector
    d = ctx.m3_decision
    if d is None:
        return ["no M3 gate decision (live M3 requests run only through level1_groundwater/m3_collect.py)"]
    if not isinstance(d, m3_gate.GateDecision):
        return ["the M3 decision is not an m3_gate.GateDecision"]
    p = []
    if not d.allowed:
        p.append("the M3 gate decision is not allowed: " + "; ".join(d.reasons)[:300])
    if d.phase not in phases:
        p.append(f"the decision is for phase {d.phase!r}; this command needs phase {'/'.join(phases)}")
    if not (_pos_int(d.max_sendable) and _pos_int(d.checkpoint_ceiling)):
        p.append("the decision carries no positive request budget")
    if not d.run_tag:
        p.append("the decision carries no run tag (spending could not be attributed)")
    try:
        same = Path(d.checkpoint).resolve() == Path(ctx.profile.checkpoint_path).resolve()
    except (OSError, TypeError):
        same = False
    if not same:
        p.append(f"the decision names checkpoint {d.checkpoint!r}, not {ctx.profile.checkpoint_path}")
    if d.phase in ("C", "D"):
        if not d.authorized_window_ids or m3_gate.scope_hash(d.authorized_window_ids) != d.scope_id:
            p.append("the decision's authorized window IDs do not hash to its authorized manifest scope")
    return p


def _m3_status(ctx: Context) -> tuple[bool, str]:
    if ctx.project_status is not None:
        try:
            st = {m.get("id"): m.get("status") for m in ctx.project_status.get("milestones", [])}
        except (AttributeError, TypeError):
            st = {}
        return st.get("M3") == "IN PROGRESS", f"M3 status is {st.get('M3')!r}"
    return m3_authorized(ctx.project_config) if ctx.project_config else m3_authorized()


def _gate(ctx: Context, authorize_m3: bool) -> None:
    if not is_m3_profile(ctx.profile):
        return
    ok, why = _m3_status(ctx)
    if not authorize_m3 or not ok:
        raise Refused(f"profile {ctx.profile.name!r} is nationwide collection (M3). Refused: "
                      f"{'--authorize-m3 not given; ' if not authorize_m3 else ''}{why}. "
                      "M3 must be authorized by the user and set IN PROGRESS in config/project.json first.")


def _now(ctx: Context) -> datetime:
    return (ctx.utc_clock or default_utc_clock)()


def startup_recovery(ctx: Context, cp: Checkpoint, run_id: int) -> dict:
    """Resolve what a crash left behind before any new request: ledger, retry deadline, splits."""
    archive = ctx.archive()
    out = {"ledger": recover_ledger(ctx.cfg, cp, archive, run_id)}
    out["deadlines_restored"] = restore_deadlines(cp, archive, run_id, _now(ctx))
    out["splits"] = repair_splits(cp, run_id, ctx.today, int(ctx.cfg.collection["min_window_days"]))
    return out


def clear_retry_block(cp: Checkpoint, run_id: int) -> str | None:
    """Operator action: lift a block for review. Recorded, and earlier attempts never re-impose it."""
    reason = cp.meta(RETRY_OPERATOR_REVIEW_KEY)
    if not reason:
        return None
    with cp.tx() as c:
        last = c.execute("SELECT COALESCE(MAX(attempt_id), 0) FROM attempts").fetchone()[0]
        c.execute("DELETE FROM meta WHERE key=?", (RETRY_OPERATOR_REVIEW_KEY,))
        c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (RETRY_BLOCK_CLEARED_THROUGH_KEY, str(last)))
        cp.record_error(c, run_id, None, None, None, "OPERATOR_CLEARED_RETRY_BLOCK",
                        f"operator cleared: {reason} (attempts up to id {last} reviewed)", False)
    return reason


LEGACY_ACQUISITION_DISABLED = (
    "LEGACY_ACQUISITION_DISABLED: profile {name!r} is an M2 profile; new India-WRIS requests from M2 profiles are "
    "disabled (ADR-0015). The M2 sample is closed at its archived attempts, and no configuration file, budget, "
    "checkpoint or CLI route re-opens it. Offline commands still work: status, verify, audit, plan and "
    "--dry-run. New requests run only through level1_groundwater/m3_collect.py under an ACTIVE M3 authorization.")


def legacy_acquisition_refusal(ctx: Context) -> str | None:
    """Why this command may not send live requests from ``ctx.profile`` (None: it may proceed).

    Checked before any checkpoint is opened. Only the live transport is refused: an injected in-process
    transport (offline tests; not selectable from the command line) never reaches the network. M3 profiles
    have their own pre-open checks (IR-1, IR-2) and need an allowed gate decision.
    """
    if ctx.transport is None and not is_m3_profile(ctx.profile):
        return LEGACY_ACQUISITION_DISABLED.format(name=ctx.profile.name)
    return None


def _client(ctx: Context, cp: Checkpoint, run_id: int, max_requests: int | None) -> WrisClient:
    refusal = legacy_acquisition_refusal(ctx)
    if refusal:
        raise Refused(refusal)
    kwargs: dict = {"sleep": ctx.sleep} if ctx.sleep else {}
    if ctx.utc_clock:
        kwargs["utc_clock"] = ctx.utc_clock
    if ctx.monotonic:
        kwargs["clock"] = ctx.monotonic
    if is_m3_profile(ctx.profile):
        # IR-1: an M3 profile has no budget of its own; both ceilings come from the allowed gate decision and
        # are enforced by WrisClient against the durable ledger on every attempt, retries included.
        probs = m3_decision_problems(ctx, ("C", "D"))
        if probs:
            raise Refused("IR-1: M3 data requests need an allowed M3 gate decision with a positive budget: "
                          + "; ".join(probs))
        d = ctx.m3_decision
        inv = d.max_sendable if max_requests is None else min(d.max_sendable, max_requests)
        if not _pos_int(inv):
            raise Refused("IR-1: the invocation request limit must be a positive integer")
        # the live transport re-checks the decision before every send (ADR-0015 transmission boundary)
        transport = ctx.transport or urllib_transport(ctx.cfg.source["allowed_hosts"], authorization=d)
        return WrisClient(ctx.cfg, cp, ctx.archive(), transport, d.checkpoint_ceiling, inv, run_id, **kwargs)
    # Every other profile needs a positive cumulative (ledger) budget; a missing one never means unlimited,
    # and a per-invocation --max-requests alone is not a cumulative budget.
    if not _pos_int(ctx.profile.request_budget):
        raise Refused(f"profile {ctx.profile.name!r} has no positive cumulative request_budget; refused")
    if max_requests is not None and not _pos_int(max_requests):
        raise Refused("--max-requests must be a positive integer")
    # only an injected in-process transport reaches this line (legacy_acquisition_refusal above)
    return WrisClient(ctx.cfg, cp, ctx.archive(), ctx.transport, ctx.profile.request_budget, max_requests, run_id,
                      **kwargs)


def _open(ctx: Context) -> Checkpoint:
    try:
        return Checkpoint(ctx.profile.checkpoint_path, profile=ctx.profile.name)
    except LockedError as exc:
        raise Refused(str(exc)) from exc


# ----------------------------------------------------------------- status (read-only)
def cmd_status(ctx: Context) -> dict:
    p = ctx.profile.checkpoint_path
    if not p.exists():
        return {"profile": ctx.profile.name, "checkpoint": str(p), "exists": False}
    with Checkpoint(p, readonly=True) as cp:
        runs = [dict(r) for r in cp.con.execute("SELECT run_id, command, started_utc, ended_utc, status, notes FROM runs "
                                                 "ORDER BY run_id DESC LIMIT 5")]
        return {"profile": ctx.profile.name, "checkpoint": str(p), "exists": True,
                "schema_version": cp.meta("schema_version"),
                "requests_used": cp.requests_used(), "request_budget": ctx.profile.request_budget,
                "window_status": cp.status_counts(), "registry": geo.registry_summary(cp),
                "retry_not_before_utc": cp.meta(RETRY_NOT_BEFORE_KEY),
                "retry_not_before_reason": cp.meta(RETRY_NOT_BEFORE_REASON_KEY),
                "retry_operator_review": cp.meta(RETRY_OPERATOR_REVIEW_KEY),
                "attempts_reserved_unresolved": cp.con.execute("SELECT COUNT(*) FROM attempts WHERE classification=?",
                                                               (RESERVED,)).fetchone()[0],
                "attempts_uncertain": cp.con.execute("SELECT COUNT(*) FROM attempts WHERE classification=?",
                                                     (UNCERTAIN,)).fetchone()[0],
                "provisional_windows_to_revisit": provisional_windows(ctx, cp),
                "errors_by_category": {r[0]: r[1] for r in
                                       cp.con.execute("SELECT category, COUNT(*) FROM errors GROUP BY category")},
                "recent_runs": runs}


def provisional_windows(ctx: Context, cp: Checkpoint) -> dict:
    """Verified windows that may still gain late-arriving records (M2 correction, Codex defect 10).

    A window is provisional while it was completed less than ``collection.late_arrival_revisit_days``
    after its last requested day (open-ended windows always are). Such a window is verified for
    what the source held at collection time, not as the final record for its period: it must be
    revisited before the period is treated as closed (strategy in data/audit/m2/
    geographic_registry_validation.md). Nothing is re-requested automatically.
    """
    lag = int(ctx.cfg.collection.get("late_arrival_revisit_days", 90))
    rows = cp.con.execute("SELECT window_id, end_exclusive, completed_utc, open_ended FROM windows "
                          "WHERE status IN ('VERIFIED_COMPLETE','VERIFIED_EMPTY')").fetchall()
    ids = []
    for wid, end_ex, done, open_ended in rows:
        finished = date.fromisoformat((done or "9999-12-31")[:10])
        if open_ended or (finished - date.fromisoformat(end_ex)).days < lag:
            ids.append(wid)
    return {"late_arrival_revisit_days": lag, "count": len(ids), "window_ids": ids[:50]}


# ----------------------------------------------------------------- discover
def cmd_discover(ctx: Context, states: list[str], districts: list[str], max_requests: int | None,
                 include_openapi: bool = False, import_legacy: Path | None = None, authorize_m3: bool = False) -> dict:
    _gate(ctx, authorize_m3)
    if is_m3_profile(ctx.profile):
        # IR-2: nationwide discovery runs only through the resumable M3 driver (m3_discovery.run_phase), which
        # m3_collect.py calls after the gate: no state-list re-request, scope from the authorization record.
        raise Refused("IR-2: M3 discovery runs only through `m3_collect.py discover --phase A|B`")
    if include_openapi or states or districts or not import_legacy:      # this run would send requests
        refusal = legacy_acquisition_refusal(ctx)
        if refusal:
            raise Refused(refusal)                    # before the checkpoint is opened: nothing written
    out: dict = {"profile": ctx.profile.name}
    with _open(ctx) as cp:
        run_id = cp.start_run("discover", ctx.profile.name, ctx.cfg.config_version, ctx.cfg.sha256, CODE_VERSION,
                              {"states": states, "districts": districts, "max_requests": max_requests,
                               "openapi": include_openapi, "legacy": str(import_legacy) if import_legacy else None})
        status = "COMPLETED"
        try:
            out["recovery"] = startup_recovery(ctx, cp, run_id)   # the same ledger rules apply to discovery
            if import_legacy:
                out["legacy_rows_imported"] = geo.import_legacy_pairs(cp, import_legacy)
            if include_openapi or states or districts or not import_legacy:
                client = _client(ctx, cp, run_id, max_requests)
                if include_openapi:
                    res = client.openapi()
                    out["openapi"] = {"kind": res.cls.kind, "http": res.response.http_status,
                                      "attempt": res.archived.uid if res.archived else None}
                st_list = geo.discover_states(client, cp, run_id)
                out["states"] = len(st_list)
                wanted = {s.upper() for s in states}
                for st in st_list:
                    if wanted and st["state_name"].strip().upper() not in wanted:
                        continue
                    ds = geo.discover_districts(client, cp, run_id, st["state_code"], st["state_name"])
                    out.setdefault("districts", {})[st["state_name"]] = len(ds)
                    wanted_d = {d.upper() for d in districts}
                    for d in ds:
                        if not wanted_d or d["district_name"].strip().upper() not in wanted_d:
                            continue
                        ags = geo.discover_agencies(client, cp, run_id, st["state_name"], d["district_id"], d["district_name"])
                        out.setdefault("agencies", {})[f"{st['state_name']}|{d['district_name']}|{d['district_id']}"] = \
                            [a["agency_name"] for a in ags]
        except BudgetExhausted as exc:
            status, out["stopped"] = "BUDGET_EXHAUSTED", str(exc)
        except RetryBlocked as exc:
            status, out["stopped"] = "BLOCKED_OPERATOR_REVIEW", str(exc)
        except RetryDeferred as exc:
            status, out["stopped"], out["retry_not_before_utc"] = "DEFERRED_RETRY_AFTER", str(exc), exc.not_before_utc
        except (geo.DiscoveryError, CircuitOpenError) as exc:
            status, out["error"] = "FAILED", str(exc)
        except FatalLocalError as exc:
            status, out["error"] = "FATAL_LOCAL_ERROR", str(exc)
        except (sqlite3.Error, CheckpointError) as exc:
            status, out["error"] = "FATAL_LOCAL_ERROR", f"checkpoint write failed: {type(exc).__name__}: {exc}"
        except BaseException:
            status = "INTERRUPTED"
            raise
        finally:
            out["registry"] = geo.registry_summary(cp)
            out["requests_used"] = cp.requests_used()
            cp.end_run(run_id, status, json.dumps(out.get("registry")))
        out["run_status"] = status
    return out


# ----------------------------------------------------------------- plan
def cmd_plan(ctx: Context, states: list[str], districts: list[str], agencies: list[str], explicit_pairs: list[str],
             start: str | None, end: str | None, include_unverified: bool, dry_run: bool,
             authorize_m3: bool = False) -> dict:
    if not dry_run:
        _gate(ctx, authorize_m3)
    col = ctx.cfg.collection
    if is_m3_profile(ctx.profile):
        # IR-3: historical bulk runs through the last complete month (IST) from 2020-01-01; an explicit later
        # end or an earlier start is refused, never clamped. The running month belongs to revisit rounds.
        try:
            seg = m3_time.collection_segments(_now(ctx), date.fromisoformat(start) if start else None,
                                              date.fromisoformat(end) if end else None)
        except m3_time.DatePolicyError as exc:
            raise Refused(f"IR-3: {exc}") from exc
        bulk = seg["segments"][0]
        s, e = date.fromisoformat(bulk["start"]), date.fromisoformat(bulk["end_inclusive"])
    else:
        s = date.fromisoformat(start) if start else ctx.cfg.start_date()
        e = min(date.fromisoformat(end), ctx.today) if end else ctx.cfg.end_date(ctx.today)
    explicit = []
    for spec in explicit_pairs:
        parts = [x.strip() for x in spec.split("|")]
        if len(parts) != 3 or not all(parts):
            raise PlanError(f"--pair must be 'State|District|Agency', got {spec!r}")
        explicit.append(Pair(*parts))

    # M2 correction (Codex defect 10): a name variant is suppressed only by a VERIFIED alias with archived
    # evidence. ``casefold_pair_dedup`` now only switches that verified-alias suppression on or off.
    aliases = AliasMap(ctx.cfg.request_aliases if col.get("casefold_pair_dedup", True) else [])
    variants: list[str] = []
    unverified: list[list[str]] = []
    unresolved: list[dict] = []

    def build(cp: Checkpoint | None) -> list:
        reg = geo.pairs(cp, include_unverified) if cp is not None else []
        # Revision 4 (Codex geographic whitespace finding): a registry spelling with surrounding whitespace is
        # never trimmed into another request. A VERIFIED alias may map it to a sendable spelling; otherwise it
        # is reported as unresolved coverage with its reason.
        if cp is not None and not explicit:
            fs = (states or col["state_filters"], districts or col["district_filters"], agencies or col["agency_filters"])
            for u in geo.unrepresentable_rows(cp, include_unverified):
                raw = (u["state_name_source"], u["district_name_source"], u["agency_name_source"])
                if not filter_pairs([Pair(*(x.strip() for x in raw))], *fs):
                    continue
                canon = aliases.request_key(*raw)
                entry = aliases.entry(*raw)
                if entry is not None and geo.representable(*canon):
                    if Pair(*canon) not in reg:
                        reg.append(Pair(*canon))
                    variants.append(f"{raw[0]!r}|{raw[1]!r}|{raw[2]!r} (district_id {u['district_id']}) -> "
                                    f"{'|'.join(canon)} (verified alias: {entry['scope']})")
                else:
                    unresolved.append({**u, "status": "UNRESOLVED", "reason": geo.UNRESOLVED_WHITESPACE_REASON})
        if explicit and cp is not None and not include_unverified:
            verified = set(geo.pairs(cp, False))
            unknown = [p for p in explicit if p not in verified]
            if unknown:
                raise PlanError(f"pairs not in the verified registry (run discover first): {unknown}")
        chosen = filter_pairs(explicit or reg, states or col["state_filters"], districts or col["district_filters"],
                              agencies or col["agency_filters"])
        if not chosen:
            raise PlanError("no (state, district, agency) pairs selected")
        chosen, dropped, groups = apply_verified_aliases(chosen, aliases)
        variants.extend(f"{d.state}|{d.district}|{d.agency} -> {k.state}|{k.district}|{k.agency} (verified alias: "
                        f"{aliases.entry(d.state, d.district, d.agency)['scope']})" for d, k in dropped)
        unverified.extend([f"{p.state}|{p.district}|{p.agency}" for p in g] for g in groups)
        return plan(chosen, ctx.cfg.dataset_code, s, e, int(col["window_months"]), int(col["page_size"]), ctx.today), chosen

    def notes(cp: Checkpoint | None) -> list:
        return geo.variant_notes(cp, include_unverified) if cp is not None else []

    if dry_run:
        cp = Checkpoint(ctx.profile.checkpoint_path, readonly=True) if ctx.profile.checkpoint_path.exists() else None
        try:
            windows, chosen = build(cp)
            reg_notes = notes(cp)
        finally:
            if cp:
                cp.close()
        return {"dry_run": True, "pairs": len(chosen), "windows": len(windows), "start": s.isoformat(),
                "end": e.isoformat(), "verified_alias_pairs_dropped": variants,
                "unverified_variant_groups_kept": unverified, "unresolved_geographic_variants": unresolved,
                "registry_variant_notes": reg_notes,
                "first": windows[0].__dict__ if windows else None}
    with _open(ctx) as cp:
        run_id = cp.start_run("plan", ctx.profile.name, ctx.cfg.config_version, ctx.cfg.sha256, CODE_VERSION,
                              {"pairs": [p.__dict__ for p in explicit], "states": states, "start": s.isoformat(),
                               "end": e.isoformat()})
        windows, chosen = build(cp)
        skipped = []
        # a verified alias of a request already planned earlier is not planned again
        existing = {(*aliases.request_key(r[0], r[1], r[2]), r[3], r[4], r[5]): r[6] for r in cp.con.execute(
            "SELECT state_name, district_name, agency_name, start_date, end_exclusive, page_size, window_id FROM windows")}
        keep = []
        for w in windows:
            other = existing.get((*aliases.request_key(w.state_name, w.district_name, w.agency_name), w.start_date,
                                  w.end_exclusive, w.page_size))
            (skipped.append(f"{w.window_id} (same request as {other} by verified alias)") if other and other != w.window_id
             else keep.append(w))
        windows = keep
        windows, overlap = _without_overlap(cp, windows, ctx.today, aliases)
        inserted = cp.register_windows(windows, run_id)
        cp.end_run(run_id, "COMPLETED", f"{inserted} new of {len(windows)} windows; "
                                        f"{len(variants)} verified-alias pair(s) dropped; {len(unverified)} unverified "
                                        f"variant group(s) kept; {len(unresolved)} unresolved source spelling(s) not "
                                        f"requested; {len(skipped)} window(s) skipped; "
                                        f"{len(overlap)} window(s) reduced to days not yet planned")
        return {"pairs": len(chosen), "windows_planned": len(windows), "windows_new": inserted,
                "windows_already_present": len(windows) - inserted, "start": s.isoformat(), "end": e.isoformat(),
                "verified_alias_pairs_dropped": variants, "unverified_variant_groups_kept": unverified,
                "unresolved_geographic_variants": unresolved,
                "windows_skipped_verified_alias": skipped, "windows_overlap_adjusted": overlap,
                "registry_variant_notes": notes(cp)}


def _without_overlap(cp: Checkpoint, windows: list[Window], today: date,
                     aliases: AliasMap | None = None) -> tuple[list[Window], list[str]]:
    """Drop the days of new windows that existing windows of the same request already cover.

    A plan made on a later date (or with a later end) produces a current-month window whose
    bounds differ from an earlier one, so its ID differs too, and the overlapping days would be
    requested twice. Each new window is reduced to the uncovered segments (a fully covered window
    is dropped). Existing windows are never changed. SPLIT parents are covered by their children.
    "The same request" means the exact names, or names joined by a VERIFIED alias, never a mere
    case-insensitive match.
    """
    amap = aliases or AliasMap()

    def key(state, district, agency, page_size):
        return (*amap.request_key(state, district, agency), page_size)

    covered: dict[tuple, list[tuple[date, date]]] = {}
    for r in cp.con.execute("SELECT window_id, state_name, district_name, agency_name, page_size, start_date, "
                            "end_exclusive FROM windows WHERE status <> 'SPLIT'"):
        covered.setdefault(key(r[1], r[2], r[3], r[4]), []).append(
            (date.fromisoformat(r[5]), date.fromisoformat(r[6])))
    existing_ids = {r[0] for r in cp.con.execute("SELECT window_id FROM windows")}
    out: list[Window] = []
    notes: list[str] = []
    for w in windows:
        if w.window_id in existing_ids:
            out.append(w)               # identical window: registration is a no-op
            continue
        s, e = date.fromisoformat(w.start_date), date.fromisoformat(w.end_exclusive)
        segments = [(s, e)]
        for cs, ce in sorted(covered.get(key(w.state_name, w.district_name, w.agency_name, w.page_size), [])):
            nxt = []
            for a, b in segments:
                if ce <= a or cs >= b:
                    nxt.append((a, b))
                    continue
                if a < cs:
                    nxt.append((a, cs))
                if ce < b:
                    nxt.append((ce, b))
            segments = nxt
        if segments == [(s, e)]:
            out.append(w)
            continue
        notes.append(f"{w.state_name}|{w.district_name}|{w.agency_name} {w.api_startdate}..{w.api_enddate}: "
                     f"already planned days removed; new segment(s) "
                     f"{[(a.isoformat(), (b - timedelta(days=1)).isoformat()) for a, b in segments] or 'none'}")
        out += [make_window(w.dataset_code, w.state_name, w.district_name, w.agency_name, a, b, w.page_size, today)
                for a, b in segments]
    return out, notes


# ----------------------------------------------------------------- start / resume / sample
def cmd_collect(ctx: Context, command: str, max_requests: int | None, filters: dict, limit_windows: int | None,
                dry_run: bool, authorize_m3: bool = False, requeue_failed: bool = False,
                revalidate: bool = False, clear_block: bool = False) -> dict:
    _gate(ctx, authorize_m3)
    m3 = is_m3_profile(ctx.profile)
    if m3 and not dry_run:
        # IR-1: refused before the checkpoint is opened (nothing written, nothing sent) unless an allowed
        # phase C/D decision is present, and the run selects only windows inside its authorized scope.
        probs = m3_decision_problems(ctx, ("C", "D"))
        wanted = list((filters or {}).get("window_ids") or [])
        if not probs and not wanted:
            probs.append("an M3 data run must select its authorized window IDs")
        if not probs and not set(wanted) <= set(ctx.m3_decision.authorized_window_ids):
            probs.append("selected windows lie outside the authorized manifest scope")
        if probs:
            raise Refused("IR-1: M3 data requests need an allowed phase C/D gate decision: " + "; ".join(probs))
    if not dry_run:
        refusal = legacy_acquisition_refusal(ctx)
        if refusal:
            raise Refused(refusal)                    # before the checkpoint is opened: nothing written
    if ctx.profile.request_budget is not None and max_requests is not None and max_requests > ctx.profile.request_budget:
        raise Refused(f"--max-requests {max_requests} exceeds the profile budget {ctx.profile.request_budget}")
    if dry_run:
        if not ctx.profile.checkpoint_path.exists():
            return {"dry_run": True, "runnable_windows": 0, "note": "no checkpoint yet; run plan first"}
        with Checkpoint(ctx.profile.checkpoint_path, readonly=True) as cp:
            ws = cp.runnable_windows(limit_windows, filters)
            return {"dry_run": True, "runnable_windows": len(ws), "requests_used": cp.requests_used(),
                    "request_budget": ctx.profile.request_budget,
                    "windows": [f"{w.state_name}|{w.district_name}|{w.agency_name}|{w.api_startdate}..{w.api_enddate}|{w.status}"
                                for w in ws[:50]]}
    out: dict = {"profile": ctx.profile.name, "command": command, "windows": []}
    run_args = {"max_requests": max_requests, "filters": filters, "limit_windows": limit_windows,
                "requeue_failed": requeue_failed, "revalidate": revalidate, "clear_block": clear_block}
    run_command = command
    if m3:
        # spending is attributed to the authorization through the run tag (m3_gate.ledger_usage)
        d = ctx.m3_decision
        run_command = d.run_tag
        run_args.update(command=command, authorization_id=d.authorization_id, record_sha256=d.record_sha256,
                        max_sendable=d.max_sendable, checkpoint_ceiling=d.checkpoint_ceiling, scope_id=d.scope_id,
                        filters={**filters, "window_ids": f"{len(filters.get('window_ids') or [])} authorized IDs"})
    with _open(ctx) as cp:
        run_id = cp.start_run(run_command, ctx.profile.name, ctx.cfg.config_version, ctx.cfg.sha256, CODE_VERSION,
                              run_args)
        out["run_id"] = run_id
        out["interrupted_runs_closed"] = cp.close_interrupted_runs(run_id)
        rec = startup_recovery(ctx, cp, run_id)       # ledger first: reservations, deadlines, stranded splits
        out["recovery"] = rec
        out["ledger_reconciled"] = sum(rec["ledger"].values())
        out["recovered"] = cp.recover_interrupted(run_id)
        out["revalidated"] = revalidate_windows(ctx, cp, run_id, deep=revalidate)
        if requeue_failed:
            out["requeued"] = cp.requeue(("FAILED", "REVIEW_REQUIRED"), run_id, "requeued by operator (--requeue-failed)")
        if clear_block:
            out["retry_block_cleared"] = clear_retry_block(cp, run_id)
        client = _client(ctx, cp, run_id, max_requests)
        ex = WindowExecutor(ctx.cfg, cp, client, ctx.archive(), run_id, ctx.today)
        status, note = None, ""
        done = 0
        tried: set[str] = set()   # a window is attempted at most once per invocation; retries wait for resume
        try:
            while limit_windows is None or done < limit_windows:
                batch = cp.runnable_windows(1, filters, tried)
                if not batch:
                    break
                w = batch[0]
                log.info("window %s %s|%s|%s %s..%s (%s)", w.window_id, w.state_name, w.district_name, w.agency_name,
                         w.api_startdate, w.api_enddate, w.status)
                tried.add(w.window_id)
                r = ex.run(w)
                out["windows"].append(r.__dict__)
                log.info("  -> %s %s", r.status, r.reason)
                if r.status != "SPLIT":
                    done += 1
            status = "FINISHED"
        except BudgetExhausted as exc:
            status, note = "BUDGET_EXHAUSTED", str(exc)
        except RetryBlocked as exc:
            status, note = "BLOCKED_OPERATOR_REVIEW", str(exc)
        except RetryDeferred as exc:
            status, note = "DEFERRED_RETRY_AFTER", str(exc)
            out["retry_not_before_utc"] = exc.not_before_utc
        except CircuitOpenError as exc:
            status, note = "CIRCUIT_OPEN", str(exc)
        except StopRun as exc:
            status, note = "STOPPED_BLOCKED", str(exc)
        except FatalLocalError as exc:
            status, note = "FATAL_LOCAL_ERROR", str(exc)
        except (sqlite3.Error, CheckpointError) as exc:   # a checkpoint update outside the client failed
            status, note = "FATAL_LOCAL_ERROR", f"checkpoint write failed: {type(exc).__name__}: {exc}"
        except OSError as exc:                            # e.g. reading an archived page failed
            status, note = "FATAL_LOCAL_ERROR", f"local I/O failed: {type(exc).__name__}: {exc}"
        except KeyboardInterrupt:
            status, note = "INTERRUPTED", "interrupted by operator"
        except Exception as exc:                          # never record an unexpected crash as COMPLETED
            status, note = "ERROR", f"unexpected {type(exc).__name__}: {exc}"
            log.exception("unexpected error in run %s", run_id)
            raise
        finally:
            if status is None:                            # SystemExit or another BaseException passed through
                status, note = "INTERRUPTED", "terminated abnormally before the run finished"
            # leave nothing IN_PROGRESS: pages already received are kept (PARTIAL), others return to PENDING
            try:
                out["after_stop"] = cp.recover_interrupted(run_id)
            except (CheckpointError, sqlite3.Error) as exc:
                note += f"; recovery failed (windows may be IN_PROGRESS until the next resume): {exc}"
                log.error("recovery after stop failed: %s", exc)
            out["requests_this_invocation"] = client.sent_this_invocation
            try:
                out["requests_used_total"] = cp.requests_used()
                out["window_status"] = cp.status_counts()
                out["outcome"] = scope_counts(cp, filters)
                if status == "FINISHED":
                    status, note = final_status(out["outcome"])
                cp.end_run(run_id, status, note)
            except (CheckpointError, sqlite3.Error) as exc:
                if status == "FINISHED":
                    status = "FATAL_LOCAL_ERROR"
                note += f"; run record not closed (closed as INTERRUPTED by the next run): {exc}"
                log.error("could not close run %s: %s", run_id, exc)
            if status != "COMPLETED":
                log.error("run %s ended: %s: %s", run_id, status, note)
        out["run_status"], out["note"] = status, note
    return out


def scope_counts(cp: Checkpoint, filters: dict | None) -> dict:
    """Window statuses within the run's scope (filters; selected window IDs include their split descendants)."""
    rows = cp.select_windows(filters or {}, include_descendants=True)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return counts


def final_status(counts: dict) -> tuple[str, str]:
    """COMPLETED only when nothing in scope is pending, failed, under review or blocked (Codex defect 8)."""
    failed = {s: counts[s] for s in FAILED_STATES if counts.get(s)}
    pending = {s: counts[s] for s in PENDING_STATES if counts.get(s)}
    if failed:
        return "FAILED_WORK_REMAINS", f"windows needing an operator: {failed}; still pending: {pending or 'none'}"
    if pending:
        return "PENDING_WORK_REMAINS", f"windows still to collect (run resume): {pending}"
    return "COMPLETED", ""


def revalidate_windows(ctx: Context, cp: Checkpoint, run_id: int, deep: bool) -> dict:
    """Check verified windows with the shared validator; broken evidence goes to REVIEW_REQUIRED.

    Every resume runs the structural check (attempt relationships, page order, terminal state,
    missing receipts). ``--revalidate`` adds the deep check (files, checksums, sidecars, re-parse).
    Nothing is deleted: a broken receipt is marked INVALID, an ARCHIVE_* error is recorded, and with
    ``--requeue-failed`` only the affected pages are fetched again.
    """
    empty_confirm = int(ctx.cfg.collection["empty_confirm_attempts"])
    archive = ctx.archive()
    checked = broken = 0
    rows = cp.con.execute("SELECT * FROM windows WHERE status IN ('VERIFIED_COMPLETE','VERIFIED_EMPTY')").fetchall()
    for w in rows:
        checked += 1
        found = window_issues(cp, archive, w, empty_confirm, deep=deep)
        if not found:
            continue
        broken += 1
        uids = {p["page"]: p["attempt_uid"] for p in cp.pages_of(w["window_id"]) if p["validation_status"] == "VALID"}
        with cp.tx() as c:
            for i in found:
                if i.page is not None and i.code not in ("TERMINAL_STATE",):
                    cp.invalidate_page(c, w["window_id"], i.page, i.code)
                cp.record_error(c, run_id, w["window_id"], uids.get(i.page), i.page,
                                f"ARCHIVE_{i.code}" if i.page is not None else f"EVIDENCE_{i.code}", i.detail, True)
            cp.set_status(c, w["window_id"], "REVIEW_REQUIRED", "evidence invalid: " + "; ".join(i.detail for i in found)[:400],
                          run_id, last_error_category="ARCHIVE_EVIDENCE_BROKEN",
                          last_error_detail="; ".join(f"{i.code}@{i.page}" for i in found)[:500])
    return {"checked": checked, "broken": broken, "deep": deep}


# ----------------------------------------------------------------- audit / verify
def cmd_verify(ctx: Context) -> dict:
    """Read-only. PASS only when the shared validator finds no issue (the status is computed last)."""
    if not ctx.profile.checkpoint_path.exists():
        return {"status": "FAIL", "issues": [f"no checkpoint at {ctx.profile.checkpoint_path}"]}
    with Checkpoint(ctx.profile.checkpoint_path, readonly=True) as cp:
        res = verify(cp, ctx.archive(), int(ctx.cfg.collection["empty_confirm_attempts"]), ctx.profile.request_budget)
        res["requests_used"], res["request_budget"] = cp.requests_used(), ctx.profile.request_budget
        res["status"] = "PASS" if not res["issues"] else "FAIL"
        return res


def cmd_audit(ctx: Context) -> dict:
    """Verify, then (only on PASS) normalise to derived outputs and write audit tables. Checkpoint read-only.

    M2 correction (Codex defect 8): a failed verification stops normalisation and export. Nothing in
    ``processed_dir`` is written, and the result says why.
    """
    if not ctx.profile.checkpoint_path.exists():
        raise Refused(f"no checkpoint at {ctx.profile.checkpoint_path}")
    out_dir = ctx.profile.audit_dir
    empty_confirm = int(ctx.cfg.collection["empty_confirm_attempts"])
    with Checkpoint(ctx.profile.checkpoint_path, readonly=True) as cp:
        ver = verify(cp, ctx.archive(), empty_confirm, ctx.profile.request_budget)
        if ver["status"] != "PASS":
            return {"status": "FAIL", "verify": ver,
                    "export": "REFUSED: verification failed; no derived observations or audit tables were written"}
        try:
            norm = normalise_profile(cp, ctx.archive(), ctx.profile.processed_dir, empty_confirm)
        except ExportRefused as exc:
            return {"status": "FAIL", "verify": ver, "export": f"REFUSED: {exc}"}
        aliases = AliasMap(ctx.cfg.request_aliases if ctx.cfg.collection.get("casefold_pair_dedup", True) else [])
        cov = coverage(cp, norm["rows"], aliases)
        tables = export_tables(cp, out_dir)
        write_csv(out_dir / "year_wise_coverage.csv", cov, COVERAGE_COLUMNS)
        reg = geo.registry_summary(cp)
        prov = provisional_windows(ctx, cp)
        # Revision 4: registry spellings that were never requested limit coverage; they are listed, never hidden
        unresolved = [{**u, "coverage": "UNRESOLVED", "reason": geo.UNRESOLVED_WHITESPACE_REASON}
                      for u in geo.unrepresentable_rows(cp)]
    result = {"status": "PASS", "verify": ver, "normalisation": norm["summary"], "registry": reg, "tables": tables,
              "coverage_rows": len(cov), "provisional_windows_to_revisit": prov,
              "unresolved_geographic_coverage": unresolved}
    (out_dir / "audit_summary.json").write_text(json.dumps(result, indent=1, sort_keys=True, default=str), encoding="utf-8")
    return result
