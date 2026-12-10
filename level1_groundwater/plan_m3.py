"""M3 offline planning dry run (nationwide groundwater). Read-only on the checkpoint; never sends a request.

    .venv\\Scripts\\python.exe level1_groundwater\\plan_m3.py [--checkpoint PATH] [--today YYYY-MM-DD]
        [--start YYYY-MM-DD] [--end YYYY-MM-DD] [--end-policy LAST_COMPLETE_MONTH|YESTERDAY|TODAY]
        [--authorizations FILE.json] [--out DIR]

Reads the checkpoint with SQLite ``immutable=1`` (no lock, journal or write), checks its SHA-256 before
and after, and writes five report files to ``--out`` (default docs/architecture/m3_planning/dry_run):
dry_run_summary.json, discovery_tasks.json, collection_manifest.json, coverage_matrix.json and
dry_run_report.md. The output folder must be inside the project and outside data/ (M3 has not started,
so it may not write collection or audit areas). Exit codes: 0 done, 2 refused or failed.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level1_groundwater.src import m3_gate as gate  # noqa: E402
from level1_groundwater.src import m3_planning as mp  # noqa: E402
from level1_groundwater.src.config import ConfigError, PROJECT_ROOT, ensure_writable, load_config  # noqa: E402

DEFAULT_OUT = Path("docs/architecture/m3_planning/dry_run")


def safe_output_dir(out: Path, project_root: Path | None = None) -> Path:
    """Inside the project, outside data/ and outside every read-only legacy folder.

    ``project_root`` defaults to the module's ``PROJECT_ROOT`` at call time, so tests can point it at a
    temporary folder: a regression would then write there, never into the real ``data/``.
    """
    project_root = PROJECT_ROOT if project_root is None else project_root
    target = out if out.is_absolute() else project_root / out
    target = ensure_writable(target, project_root)
    rel = target.resolve().relative_to(project_root.resolve())
    if rel.parts[:1] == ("data",):
        raise ConfigError(f"refusing to write planning output under data/ ({rel.as_posix()}): M3 has not started")
    return target


def render_report(run: mp.DryRun) -> str:
    s, m, c = run.summary, run.manifest, run.coverage
    lines = [
        "# M3 offline planning dry run", "",
        f"- Planning version: `{s['planning_version']}`",
        f"- Planning date (`--today`): {s['generated_for_today']}",
        f"- Checkpoint (read-only, `immutable=1`): `{s['checkpoint']}`",
        f"- Checkpoint SHA-256 before / after: `{s['checkpoint_sha256_before']}` / `{s['checkpoint_sha256_after']}`",
        f"- Network requests sent by this dry run: **{s['network_requests_sent']}**",
        f"- Requests already in this checkpoint's ledger: {s['requests_in_checkpoint_ledger']}", "",
        "## Coverage claim", "",
        f"**{s['claim']['claim']}**", ""]
    lines += [f"- {r}" for r in s["claim"]["blocking_reasons"][:40]]
    if len(s["claim"]["blocking_reasons"]) > 40:
        lines.append(f"- ... {len(s['claim']['blocking_reasons']) - 40} more (see dry_run_summary.json)")
    lines += ["", "## Discovery tasks", "", "| Task kind | Status | Count |", "|---|---|---|"]
    for kind, counts in s["discovery"]["tasks_by_kind_and_status"].items():
        for st, n in sorted(counts.items()):
            lines.append(f"| {kind} | {st} | {n} |")
    lines += ["", f"- Agency-list tasks not yet enumerable: {s['discovery']['agency_list_tasks_unknown']}",
              f"- State geography: {json.dumps(s['state_geography'], sort_keys=True)}",
              f"- District geography: {json.dumps(s['district_geography'], sort_keys=True)}",
              f"- Registry drift against the archived discovery responses: {s['registry_drift']['status']} "
              f"({s['registry_drift'].get('tasks_checked', 0)} task(s) checked)",
              f"- Phase A work queue: {json.dumps(s['phase_A_queue'], sort_keys=True)}", "",
              "## Collection manifest", "",
              f"- Range: {m['start']} .. {m['end']} (end policy {m['end_policy']}); {m['window_months']}-month windows, "
              f"page size {m['page_size']}",
              f"- Request triples: {m['triples']}; windows generated: {m['windows_generated_before_reduction']}; "
              f"manifest windows: {m['windows']} ({m['windows_from_plan']} from the plan, "
              f"{m['windows_existing_covering']} existing windows already covering part of the range); "
              f"to register: {m['windows_to_register']}; scope ID `{m['scope_id']}`",
              f"- Eligibility: {json.dumps(m['eligibility_counts'], sort_keys=True)}",
              f"- Reduced against days already planned (as `plan` does): {len(m['windows_overlap_adjusted'])}; "
              f"skipped by verified alias: {len(m['windows_skipped_verified_alias'])}",
              f"- Excluded, unknown geography (agency list not verified): {len(m['excluded_unknown_geography'])} district(s)",
              f"- Excluded, unresolved spellings: {len(m['excluded_unresolved_spellings'])}",
              f"- Unavailable (agency list confirmed empty): {len(m['unavailable_geography'])} district ID(s)",
              f"- Verified aliases applied: {len(m['verified_alias_dropped'])}; unverified variant groups kept: "
              f"{len(m['unverified_variant_groups_kept'])}",
              f"- Mode: {m['mode_scope']}", "",
              "## Triple-day coverage over the manifest range", "", "| Class | Triple-days |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(s["triple_days_by_class"].items())]
    est = s["collection_estimate"]
    lines += ["", "## Request estimate for the manifest (assumptions, not evidence)", "",
              f"- Minimum (one request per window): {est['minimum_requests']}",
              f"- Ceiling without splits ({est['windows']} windows x max pages): {est['ceiling_without_splits']}"]
    for name, sc in est["scenarios"].items():
        lines.append(f"- Scenario `{name}` (share empty {sc['share_empty']}, mean pages {sc['mean_pages_with_data']}): "
                     f"{sc['requests']} requests, about {sc['hours_at_rate_limit']} h at {est['requests_per_second']} req/s")
    b = s["discovery_budget_proposal"]
    pa = s["phase_A_requirement"]
    new = pa["in_a_new_m3_checkpoint"]
    lines += ["", "## Bounded live-discovery budget (proposal only)", "",
              f"- Phase A in a **new M3 checkpoint** (applies): {new['base_requests']} planned (1 state list + "
              f"{new['district_lists']} district lists) + {new['retry_allowance']} retries = cap **{new['cap']}**",
              f"- Phase A measured against this checkpoint's registry: base {b['phase_A_district_lists']['base_requests']}, "
              f"cap {b['phase_A_district_lists']['cap']} ({pa['note']})",
              f"- Phase B (agency lists known now): base {b['phase_B_agency_lists_known_now']['agency_lists']}, cap "
              f"{b['phase_B_agency_lists_known_now']['cap']}; {b['phase_B_agency_lists_known_now']['note']}",
              f"- Budget ledger: {json.dumps(s['budget_ledger'], default=str)}", "",
              "## Late-arrival revisit schedule", "", f"- {json.dumps(s['revisit'], sort_keys=True)}", ""]
    rc = s["reference_coverage"]
    lines += ["## States and UTs against the 36 of India (report only; never a mapping)", "",
              f"- Source lists {rc['source_listed']} of {rc['reference_total']}; exact name matches {rc['matched_exact']}; "
              f"matched only after '&' -> 'and': {[m['reference'] for m in rc['matched_normalised']]}",
              f"- UNRESOLVED (not shown by the source under a verified name): "
              f"{[u['reference'] for u in rc['unresolved_reference']]}",
              f"- Source entries without a reference match: "
              f"{[u['state_code'] + ' ' + u['source_name'] for u in rc['unmatched_source_entries']]}",
              f"- Unverified possible correspondences: "
              f"{[h['source'] + ' ~ ' + h['reference'] for h in rc['unverified_hints']]}", ""]
    g = s.get("live_gate", {})
    lines += ["## Live execution gate", "",
              f"- M2 integration in place: **{g.get('m2_gate_integration')}**; register: {json.dumps(g.get('register'))}",
              f"- Status: **{g.get('status')}**", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="plan_m3", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--checkpoint", type=Path, default=None, help="default: the sample profile checkpoint")
    ap.add_argument("--today", default=None, help="planning date YYYY-MM-DD (default: today)")
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    ap.add_argument("--end-policy", default="LAST_COMPLETE_MONTH", choices=mp.END_POLICIES)
    ap.add_argument("--authorizations", type=Path, default=None, help="JSON list of recorded budget authorizations")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    try:
        cfg = load_config(a.config) if a.config else load_config()
        sample = cfg.profile("sample").checkpoint_path
        checkpoint = a.checkpoint or sample
        raw_dir = next((p.raw_dir for p in cfg.profiles.values() if mp._same_file(p.checkpoint_path, checkpoint)), None)
        out = safe_output_dir(a.out)
        auths = json.loads(a.authorizations.read_text(encoding="utf-8")) if a.authorizations else []
        today = date.fromisoformat(a.today) if a.today else date.today()
        run = mp.dry_run(checkpoint, cfg, today, date.fromisoformat(a.start) if a.start else None,
                         date.fromisoformat(a.end) if a.end else None, a.end_policy, auths, [sample], raw_dir)
    except (ConfigError, mp.PlanningError, ValueError, OSError) as exc:
        print(json.dumps({"status": "REFUSED", "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    run.summary["live_gate"] = {
        "m2_gate_integration": gate.M2_GATE_INTEGRATION, "register": gate.register_path_is_absent_or_inactive(),
        "status": ("LIVE_EXECUTION_BLOCKED: " + gate.M2_INTEGRATION_BLOCK) if not gate.M2_GATE_INTEGRATION
        else "gate integrated; every invocation still needs an allowed decision"}
    out.mkdir(parents=True, exist_ok=True)
    files = {"dry_run_summary.json": run.summary, "discovery_tasks.json": run.tasks,
             "collection_manifest.json": run.manifest, "coverage_matrix.json": run.coverage}
    for name, obj in files.items():
        (out / name).write_text(json.dumps(obj, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    (out / "dry_run_report.md").write_text(render_report(run) + "\n", encoding="utf-8")
    print(json.dumps({"status": "DONE", "out": str(out), "claim": run.summary["claim"]["claim"],
                      "windows": run.manifest["windows"], "network_requests_sent": 0,
                      "checkpoint_unchanged": run.summary["checkpoint_sha256_before"] == run.summary["checkpoint_sha256_after"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
