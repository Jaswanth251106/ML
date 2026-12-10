"""AquaViz groundwater level collector (India-WRIS) — command-line interface.

    .venv\\Scripts\\python.exe level1_groundwater\\collect_groundwater.py <command> [options]

Commands: status, discover, plan, sample, start, resume, audit, verify.  Run ``<command> -h`` for options.
The ``collection`` profile (nationwide, M3) is refused unless M3 is IN PROGRESS in config/project.json
and ``--authorize-m3`` is given. The ``sample`` profile is bounded by its request budget.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level1_groundwater.src import collector as col  # noqa: E402
from level1_groundwater.src.checkpoint import CheckpointError  # noqa: E402
from level1_groundwater.src.config import ConfigError, load_config  # noqa: E402
from level1_groundwater.src.request_planner import PlanError  # noqa: E402


def _common(p: argparse.ArgumentParser, default_profile: str = "sample") -> None:
    p.add_argument("--config", type=Path, default=None, help="groundwater config (default config/groundwater.json)")
    p.add_argument("--profile", default=default_profile, choices=["sample", "collection"])


def _filters(p: argparse.ArgumentParser) -> None:
    p.add_argument("--states", nargs="*", default=[], help="state/UT names as the source spells them")
    p.add_argument("--districts", nargs="*", default=[])
    p.add_argument("--agencies", nargs="*", default=[])


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="collect_groundwater", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)

    s = sub.add_parser("status", help="read-only progress report")
    _common(s)

    s = sub.add_parser("discover", help="discover states, districts and agencies from master endpoints")
    _common(s)
    s.add_argument("--states", nargs="*", default=[], help="fetch district lists only for these states")
    s.add_argument("--districts", nargs="*", default=[], help="fetch agency lists only for these districts")
    s.add_argument("--max-requests", type=int, default=None, help="request cap for this invocation")
    s.add_argument("--include-openapi", action="store_true", help="also archive the live OpenAPI document")
    s.add_argument("--import-legacy-registry", type=Path, default=None,
                   help="read-only import of the legacy pilot pair snapshot (marked LEGACY_UNVERIFIED)")
    s.add_argument("--authorize-m3", action="store_true")

    s = sub.add_parser("plan", help="create request windows in the checkpoint")
    _common(s)
    _filters(s)
    s.add_argument("--pair", action="append", default=[], help="explicit 'State|District|Agency' (repeatable)")
    s.add_argument("--start", default=None, help="YYYY-MM-DD (default: config start_date)")
    s.add_argument("--end", default=None, help="YYYY-MM-DD inclusive (default: config end_date, never after today)")
    s.add_argument("--include-unverified-registry", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--authorize-m3", action="store_true")

    for name, hlp in (("sample", "bounded M2 validation run (always the sample profile)"),
                      ("start", "run planned windows"), ("resume", "recover interrupted work and continue")):
        s = sub.add_parser(name, help=hlp)
        _common(s, "sample")
        _filters(s)
        s.add_argument("--window-ids", nargs="*", default=[])
        s.add_argument("--max-requests", type=int, default=None, help="request cap for this invocation")
        s.add_argument("--limit-windows", type=int, default=None)
        s.add_argument("--dry-run", action="store_true")
        s.add_argument("--authorize-m3", action="store_true")
        if name == "resume":
            s.add_argument("--requeue-failed", action="store_true", help="also retry FAILED and REVIEW_REQUIRED windows")
            s.add_argument("--revalidate", action="store_true",
                           help="re-check archived evidence of verified windows first; broken evidence -> REVIEW_REQUIRED")
            s.add_argument("--clear-retry-block", action="store_true",
                           help="operator: lift a retry block set for review (e.g. an unrepresentable Retry-After); "
                                "recorded in the run ledger")

    s = sub.add_parser("audit", help="verify, normalise to derived outputs and write audit tables")
    _common(s)
    s = sub.add_parser("verify", help="read-only integrity check of receipts, checksums and statuses")
    _common(s)
    return ap


def main(argv: list[str] | None = None, transport=None, sleep=None, today=None, project_config=None) -> int:
    args = build_parser().parse_args(argv)
    handler = None
    try:
        cfg = load_config(args.config)
        profile = "sample" if args.command == "sample" else args.profile
        ctx = col.Context(cfg, cfg.profile(profile), transport=transport, sleep=sleep, project_config=project_config)
        if today is not None:
            ctx.today = today
        if args.command not in ("status", "verify"):
            handler = col.setup_logging(ctx, args.command)
        c = args.command
        if c == "status":
            out = col.cmd_status(ctx)
        elif c == "discover":
            out = col.cmd_discover(ctx, args.states, args.districts, args.max_requests, args.include_openapi,
                                   args.import_legacy_registry, args.authorize_m3)
        elif c == "plan":
            out = col.cmd_plan(ctx, args.states, args.districts, args.agencies, args.pair, args.start, args.end,
                               args.include_unverified_registry, args.dry_run, args.authorize_m3)
        elif c in ("sample", "start", "resume"):
            filters = {"states": args.states, "districts": args.districts, "agencies": args.agencies,
                       "window_ids": args.window_ids}
            out = col.cmd_collect(ctx, c, args.max_requests, filters, args.limit_windows, args.dry_run,
                                  args.authorize_m3, getattr(args, "requeue_failed", False),
                                  getattr(args, "revalidate", False), getattr(args, "clear_retry_block", False))
        elif c == "audit":
            out = col.cmd_audit(ctx)
        else:
            out = col.cmd_verify(ctx)
    except col.Refused as exc:
        print(json.dumps({"refused": str(exc)}, indent=1))
        return col.EXIT_REFUSED
    except (ConfigError, PlanError, CheckpointError, ValueError) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, indent=1))
        return col.EXIT_ERROR
    except sqlite3.Error as exc:   # e.g. "database is locked" by a process outside the writer lock
        print(json.dumps({"error": f"checkpoint database error: {type(exc).__name__}: {exc}; nothing was "
                                   "marked complete, run 'resume' once the cause is fixed"}, indent=1))
        return col.EXIT_ERROR
    finally:
        col.close_logging(handler)
    print(json.dumps(out, indent=1, default=str))
    if args.command in ("verify", "audit"):     # a failed verification or a refused export is an error
        return col.EXIT_OK if out.get("status") == "PASS" else col.EXIT_ERROR
    if isinstance(out, dict) and out.get("run_status") is not None:
        return col.RUN_EXIT.get(out["run_status"], col.EXIT_STOPPED)
    return col.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
