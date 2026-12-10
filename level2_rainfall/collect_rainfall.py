"""AquaViz Level 2: resumable four-state India-WRIS rainfall collector (one command).

    .venv\\Scripts\\python.exe -B level2_rainfall\\collect_rainfall.py --queue config\\rainfall_four_state_queue.json
        run, or resume after any interruption (the checkpoint decides what is left)
    ... --status               progress from the checkpoint; sends no request
    ... --check-groundwater    is the groundwater runner still active? (read-only); sends no request
    ... --export               rebuild partitions + coverage + summary offline; sends no request
    ... --wait-for-groundwater wait (read-only polling every 5 min) until groundwater has finished, then run
    ... --max-requests N       stop cleanly after N HTTP attempts (optional bounded run)

Live requests are sent only when (1) the queue's ``live_collection_approval.approved`` is true (one approval
for the whole scope) and (2) no groundwater runner is active (``--allow-concurrent-groundwater`` overrides (2)
only on the user's explicit choice). Stop safely: create ``logs/rainfall_collection/STOP`` or press Ctrl+C once;
the current page is finished and saved, the checkpoint stays consistent, and the same command resumes.

Parallel mode (``--parallel``, chosen explicitly): instead of waiting for groundwater, the run needs the
operator's acceptance of ``config/collection_parallel.json`` (recorded in the queue) and the read-only
source-safety gate; every request then also takes a slot from the India-WRIS pacer shared with the ET collector.
Approval, the single-writer lock, disk reserve, contract checks and retries are unchanged.

Exit codes: 0 finished; 2 not approved; 3 groundwater active; 4 source contract blocked; 5 stopped (source
unavailable, auth, disk, request limit, operator); 6 rainfall collector already running; 8 parallel source-safety
gate refused or withdrew permission (resumable); 130 interrupted.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from collection_parallel import source_gate as sg  # noqa: E402
from collection_parallel.shared_pacer import PacerStopRequested, SourceSafetyStop  # noqa: E402

from level2_rainfall.src import rainfall_checkpoint as ck  # noqa: E402
from level2_rainfall.src import rainfall_collector as rcol  # noqa: E402
from level2_rainfall.src import rainfall_coverage as cov  # noqa: E402
from level2_rainfall.src.rainfall_client import DiskSpaceLow, HttpsTransport, RainfallClient  # noqa: E402
from level2_rainfall.src.rainfall_config import ConfigError, load_config, load_queue  # noqa: E402
from level2_rainfall.src.rainfall_guard import LockBusy, RainfallLock, groundwater_activity  # noqa: E402

EXIT = {"QUEUE_FINISHED": 0, "NOT_APPROVED": 2, "GROUNDWATER_ACTIVE": 3, rcol.BLOCKED_CONTRACT: 4,
        "LOCKED": 6, "SOURCE_SAFETY": 8, "STOPPED_SOURCE_SAFETY": 8, "INTERRUPTED": 130}
WAIT_POLL_S = 300


def _dir_bytes(p: Path) -> int:
    total = 0
    for dirpath, _, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, f))
            except OSError:
                pass
    return total


def check_groundwater(cfg, verbose: bool = True) -> list[str]:
    reasons, notes = groundwater_activity(cfg.root, cfg.guard)
    if verbose:
        print("GROUNDWATER: " + ("ACTIVE - do not start rainfall yet" if reasons else "NOT ACTIVE (finished or idle)"))
        for r in reasons:
            print("  active: " + r)
        for n in notes:
            print("  note:   " + n)
    return reasons


def cmd_status(cfg, queue) -> int:
    cp_path = cfg.path("checkpoint_path")
    if not cp_path.exists():
        print(f"No rainfall checkpoint yet ({cp_path.relative_to(cfg.root)}): collection has not started.")
        print(f"Live approval in {queue.path.name}: {'GIVEN' if queue.approved else 'NOT GIVEN'}")
        check_groundwater(cfg)
        return 0
    cp = ck.Checkpoint(cp_path, read_only=True)
    try:
        process = "UNKNOWN"
        if queue.progress_file.exists():
            try:
                process = json.loads(queue.progress_file.read_text(encoding="utf-8")).get("process_status", process)
            except ValueError:
                pass
        last = cp.conn.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()
        doc = {"title": "AQUAVIZ - LEVEL 2 RAINFALL COLLECTION: " + ", ".join(queue.states),
               "updated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "process_status": f"{process} (last run {last['run_id']} {last['status']})" if last else process,
               "period": {"start": queue.start.isoformat(), "end": queue.end.isoformat()},
               "current": json.loads(queue.progress_file.read_text(encoding="utf-8")).get("current")
               if queue.progress_file.exists() else None,
               **cov.snapshot(cp, queue, int(cfg.collection["max_window_attempts"]))}
        print(cov.format_status(doc))
    finally:
        cp.close()
    return 0


def cmd_export(cfg, queue) -> int:
    cp_path = cfg.path("checkpoint_path")
    if not cp_path.exists():
        print("No rainfall checkpoint: nothing to export.")
        return 0
    lock = RainfallLock(cfg.path("log_dir") / "collector.lock")
    try:
        lock.acquire()
    except LockBusy as exc:
        print(f"REFUSED: {exc}")
        return EXIT["LOCKED"]
    try:
        cp = ck.Checkpoint(cp_path, read_only=True)
        try:
            s = cov.export(cp, cfg, queue, int(cfg.collection["max_window_attempts"]))
        finally:
            cp.close()
    finally:
        lock.release()
    print(json.dumps({k: s[k] for k in ("states", "partitions", "complete", "unresolved_items")}, indent=1,
                     ensure_ascii=False))
    return 0


def cmd_run(cfg, queue, args) -> int:
    if not queue.approved:
        print(f"REFUSED (no request sent): live rainfall collection is not approved. Set "
              f"live_collection_approval.approved=true (with approved_by/approved_on) in {queue.path} once the "
              f"groundwater runner has finished. Scope: {queue.approval.get('scope')}")
        return EXIT["NOT_APPROVED"]
    if args.parallel:
        gate = sg.evaluate(cfg.root, "rainfall", queue.path)
        if not gate["ok"]:
            print("REFUSED (no request sent): parallel source-safety gate: " + "; ".join(gate["reasons"]))
            return EXIT["SOURCE_SAFETY"]
        print(f"parallel mode: source-safety gate passed; {gate.get('basis')}", flush=True)
    while not args.parallel:                     # sequential mode: wait for groundwater (parallel mode: the gate)
        active = [] if args.allow_concurrent_groundwater else check_groundwater(cfg, verbose=False)
        if not active:
            break
        if not args.wait_for_groundwater:
            check_groundwater(cfg)
            print("REFUSED (no request sent): groundwater collection is still active. Re-run after it finishes, or "
                  "use --wait-for-groundwater.")
            return EXIT["GROUNDWATER_ACTIVE"]
        print(f"{datetime.now():%Y-%m-%d %H:%M} waiting for groundwater to finish: {active[0]}", flush=True)
        time.sleep(WAIT_POLL_S)

    log_dir = cfg.path("log_dir")
    log_dir.mkdir(parents=True, exist_ok=True)
    lock = RainfallLock(log_dir / "collector.lock")
    try:
        lock.acquire()
    except LockBusy as exc:
        print(f"REFUSED: {exc}")
        return EXIT["LOCKED"]

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    logger = logging.getLogger("rainfall")
    logger.setLevel(logging.INFO)
    fh = logging.FileHandler(log_dir / f"run_{stamp}.log", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
    logger.addHandler(fh)
    logger.addHandler(sh)

    stop_file = log_dir / "STOP"
    interrupted = {"n": 0}

    def on_sigint(signum, frame):
        interrupted["n"] += 1
        if interrupted["n"] > 1:
            raise KeyboardInterrupt
        logger.warning("Ctrl+C: finishing the current request, then stopping (press again to abort at once)")

    signal.signal(signal.SIGINT, on_sigint)

    def stop_requested() -> bool:
        return interrupted["n"] > 0 or stop_file.exists()

    cp = ck.Checkpoint(cfg.path("checkpoint_path"))
    run_id = cp.start_run(os.getpid(), f"queue={queue.path.name} end={queue.end} approved_by="
                                       f"{queue.approval.get('approved_by')}")
    transport = HttpsTransport(cfg.source["allowed_hosts"], float(cfg.network["request_timeout_sec"]))
    transport.enabled = True                     # gates passed: approval given, groundwater not active
    pacer = sg.make_pacer(cfg.root, "rainfall", queue.path, stop_check=stop_requested, log=logger.info) \
        if args.parallel else None
    client = RainfallClient(cfg, cp, transport, cfg.path("raw_dir"), run_id=run_id,
                            max_requests=args.max_requests, stop_check=stop_requested, shared_pacer=pacer)
    max_att = int(cfg.collection["max_window_attempts"])
    last_write = {"t": 0.0}
    collector = None

    def progress(update: dict, force: bool = False) -> None:
        if not force and time.monotonic() - last_write["t"] < 10:
            return
        last_write["t"] = time.monotonic()
        cov.write_progress(queue.progress_file, cp, queue, max_att, process_status=update.get("process_status",
                           "RUNNING"), current=collector.current if collector else None, run_id=run_id,
                           requests_this_run=client.stats.transmitted)

    collector = rcol.Collector(cfg, queue, cp, client, sleeper=time.sleep, stop_requested=stop_requested,
                               on_progress=progress)
    logger.info("rainfall run %d started: states %s, %s..%s, checkpoint %s", run_id, queue.states, queue.start,
                queue.end, cfg.storage["checkpoint_path"])
    outcome, detail = "INTERRUPTED", ""
    try:
        outcome = collector.run()
    except rcol.StopRun as exc:
        outcome, detail = exc.outcome, exc.detail
    except SourceSafetyStop as exc:               # parallel mode: the gate withdrew permission; resumable
        outcome, detail = "STOPPED_SOURCE_SAFETY", str(exc)
    except PacerStopRequested as exc:
        outcome, detail = rcol.STOPPED_BY_OPERATOR, str(exc)
    except DiskSpaceLow as exc:
        raw = cfg.path("raw_dir")
        used = _dir_bytes(raw) if raw.exists() else 0
        done = cp.scalar("SELECT COUNT(*) FROM windows WHERE status IN ('COMPLETE','CONFIRMED_EMPTY','SPLIT')")
        left = cp.scalar("SELECT COUNT(*) FROM windows WHERE status IN ('PENDING','PARTIAL','FAILED')")
        need = (used / done * left) if done else None
        outcome = "STOPPED_DISK_SPACE"
        detail = (f"{exc}. Raw archive so far {used / 1024 ** 3:.2f} GiB for {done} finished windows; {left} windows "
                  f"left; estimated further raw storage "
                  f"{'unknown' if need is None else f'{need / 1024 ** 3:.2f} GiB'} plus the "
                  f"{cfg.storage.get('min_free_gib')} GiB reserve and about the same again for partitions")
    except KeyboardInterrupt:
        outcome, detail = "INTERRUPTED", "aborted by a second Ctrl+C; checkpoint is consistent"
    finally:
        transport.close()
        status = "FINISHED" if outcome == "QUEUE_FINISHED" else outcome
        try:
            progress({"process_status": status}, force=True)
            cp.end_run(run_id, outcome)
        finally:
            if outcome == rcol.STOPPED_BY_OPERATOR and stop_file.exists():
                stop_file.rename(stop_file.with_name(f"STOP.honoured_{stamp}"))
    logger.info("run %d ended: %s %s (requests this run %d)", run_id, outcome, detail, client.stats.transmitted)
    if outcome == "QUEUE_FINISHED":
        try:
            s = cov.export(cp, cfg, queue, max_att)
            logger.info("export: %d partition files, %d rows; complete=%s; unresolved items %d",
                        s["partitions"]["files"], s["partitions"]["rows_written"], s["complete"],
                        s["unresolved_items"])
        except DiskSpaceLow as exc:
            logger.error("export stopped: %s", exc)
    cp.close()
    lock.release()
    return EXIT.get(outcome, 5)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--queue", default="config/rainfall_four_state_queue.json")
    ap.add_argument("--config", default=None, help="default config/rainfall.json")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--status", action="store_true")
    g.add_argument("--check-groundwater", action="store_true")
    g.add_argument("--export", action="store_true")
    ap.add_argument("--wait-for-groundwater", action="store_true")
    ap.add_argument("--allow-concurrent-groundwater", action="store_true",
                    help="user's explicit choice to run while groundwater is active (combined load!)")
    ap.add_argument("--max-requests", type=int, default=None)
    ap.add_argument("--parallel", action="store_true",
                    help="run alongside the other collectors: needs the accepted parallel traffic policy and the "
                         "source-safety gate instead of the predecessor order; requests share one India-WRIS pacer")
    args = ap.parse_args(argv)
    try:
        cfg = load_config(Path(args.config) if args.config else None)
        queue = load_queue(Path(args.queue))
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}")
        return 2
    if args.status:
        return cmd_status(cfg, queue)
    if args.check_groundwater:
        return EXIT["GROUNDWATER_ACTIVE"] if check_groundwater(cfg) else 0
    if args.export:
        return cmd_export(cfg, queue)
    return cmd_run(cfg, queue, args)


if __name__ == "__main__":
    sys.exit(main())
