"""AquaViz Level 3: resumable four-state India-WRIS evapotranspiration collector (one command).

    .venv\\Scripts\\python.exe -B level3_evapotranspiration\\collect_et.py --queue config\\et_four_state_queue.json
        run, or resume after any interruption (completed windows and pages are never requested again)
    ... --status                progress from the checkpoint; sends no request
    ... --check-predecessors    groundwater finished? rainfall finished? (read-only); sends no request
    ... --export                rebuild partitions + coverage + summary offline; sends no request
    ... --wait-for-predecessors wait (read-only polling every 5 min) until groundwater and rainfall have finished
    ... --max-requests N        stop cleanly after N HTTP attempts
    ... --contract-probe        ONE ET data request (Chennai / NRSC VIC MODEL, the archived calibration window)
                                through the approval, the parallel source-safety gate, the shared pacer and the
                                ET lock; checks the answer against the archived values; at most once per checkpoint

Live requests are sent only when (1) the queue's ``live_collection_approval.approved`` is true (one approval for
the whole scope), (2) no groundwater runner is active and (3) rainfall collection has FINISHED and is not
running (order Groundwater -> Rainfall -> ET). ``--allow-concurrent-groundwater`` / ``--allow-before-rainfall``
override (2) / (3) only on the user's explicit choice. Stop safely: create ``logs/et_collection/STOP`` or press
Ctrl+C once; the same command resumes.

Parallel mode (``--parallel``, chosen explicitly): instead of waiting for groundwater and rainfall, the run
needs the operator's acceptance of ``config/collection_parallel.json`` (recorded in the queue) and the read-only
source-safety gate; every request then also takes a slot from the India-WRIS pacer shared with the rainfall
collector. Approval, the single-writer lock, disk reserve, the Chennai calibration, contract checks and retries
are unchanged.

Exit codes: 0 finished; 2 not approved / config error; 3 a predecessor is active or unfinished; 4 source
contract blocked; 5 stopped (source unavailable, auth, disk, request limit, operator); 6 ET collector already
running; 8 parallel source-safety gate refused or withdrew permission (resumable); 130 interrupted.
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

from level3_evapotranspiration.src import et_checkpoint as ck  # noqa: E402
from level3_evapotranspiration.src import et_collector as col  # noqa: E402
from level3_evapotranspiration.src import et_contract as ec  # noqa: E402
from level3_evapotranspiration.src import et_coverage as cov  # noqa: E402
from level3_evapotranspiration.src.et_client import DiskSpaceLow, EtClient, HttpsTransport  # noqa: E402
from level3_evapotranspiration.src.et_config import ConfigError, load_config, load_queue  # noqa: E402
from level3_evapotranspiration.src.et_guard import EtLock, LockBusy, groundwater_activity, python_command_lines, \
    rainfall_state  # noqa: E402

EXIT = {"QUEUE_FINISHED": 0, "NOT_APPROVED": 2, "PREDECESSOR": 3, col.BLOCKED_CONTRACT: 4, "LOCKED": 6,
        "SOURCE_SAFETY": 8, "STOPPED_SOURCE_SAFETY": 8, "INTERRUPTED": 130}
WAIT_POLL_S = 300


def predecessor_blockers(cfg, *, allow_gw: bool = False, allow_rf: bool = False, verbose: bool = False) -> list[str]:
    procs = python_command_lines()
    gw_active, gw_notes = groundwater_activity(cfg.root, cfg.guard, procs=procs)
    rf_state, rf_notes = rainfall_state(cfg.root, cfg.guard, procs=procs)
    if verbose:
        print("GROUNDWATER: " + ("ACTIVE" if gw_active else "NOT ACTIVE (finished or idle)"))
        for x in gw_active:
            print("  active: " + x)
        for x in gw_notes:
            print("  note:   " + x)
        print(f"RAINFALL: {rf_state}")
        for x in rf_notes:
            print("  " + x)
    out = []
    if gw_active and not allow_gw:
        out.append("groundwater collection is active")
    if rf_state == "ACTIVE" and not allow_rf:
        out.append("rainfall collection is running")
    elif rf_state != "FINISHED" and not allow_rf:
        out.append("rainfall collection has not finished")
    if verbose:
        print("ET MAY START: " + ("YES" if not out else "NO - " + "; ".join(out)))
    return out


def cmd_status(cfg, queue) -> int:
    cp_path = cfg.path("checkpoint_path")
    if not cp_path.exists():
        print(f"No ET checkpoint yet ({cp_path.relative_to(cfg.root)}): ET collection has not started.")
        print(f"Live approval in {queue.path.name}: {'GIVEN' if queue.approved else 'NOT GIVEN'}")
        predecessor_blockers(cfg, verbose=True)
        return 0
    cp = ck.Checkpoint(cp_path, read_only=True)
    try:
        prog = {}
        if queue.progress_file.exists():
            try:
                prog = json.loads(queue.progress_file.read_text(encoding="utf-8"))
            except ValueError:
                prog = {}
        last = cp.conn.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()
        process = prog.get("process_status", "UNKNOWN")
        doc = {"title": "AQUAVIZ - LEVEL 3 EVAPOTRANSPIRATION COLLECTION: " + ", ".join(queue.states),
               "updated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "process_status": f"{process} (last run {last['run_id']} {last['status']})" if last else process,
               "period": {"start": queue.start.isoformat(), "end": queue.end.isoformat()},
               "current": prog.get("current"), **cov.snapshot(cp, queue, int(cfg.collection["max_window_attempts"]))}
        print(cov.format_status(doc))
    finally:
        cp.close()
    return 0


def cmd_export(cfg, queue) -> int:
    cp_path = cfg.path("checkpoint_path")
    if not cp_path.exists():
        print("No ET checkpoint: nothing to export.")
        return 0
    lock = EtLock(cfg.path("log_dir") / "collector.lock")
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
        print(f"REFUSED (no request sent): live ET collection is not approved. After groundwater and rainfall have "
              f"finished, set live_collection_approval.approved=true (with approved_by/approved_on) in {queue.path}. "
              f"Scope: {queue.approval.get('scope')}")
        return EXIT["NOT_APPROVED"]
    if args.parallel:
        gate = sg.evaluate(cfg.root, "et", queue.path)
        if not gate["ok"]:
            print("REFUSED (no request sent): parallel source-safety gate: " + "; ".join(gate["reasons"]))
            return EXIT["SOURCE_SAFETY"]
        print(f"parallel mode: source-safety gate passed; {gate.get('basis')}", flush=True)
    while not args.parallel:                     # sequential mode: wait for predecessors (parallel mode: the gate)
        blockers = predecessor_blockers(cfg, allow_gw=args.allow_concurrent_groundwater,
                                        allow_rf=args.allow_before_rainfall)
        if not blockers:
            break
        if not args.wait_for_predecessors:
            predecessor_blockers(cfg, allow_gw=args.allow_concurrent_groundwater, allow_rf=args.allow_before_rainfall,
                                 verbose=True)
            print("REFUSED (no request sent): " + "; ".join(blockers) + ". Order: groundwater -> rainfall -> ET.")
            return EXIT["PREDECESSOR"]
        print(f"{datetime.now():%Y-%m-%d %H:%M} waiting: {'; '.join(blockers)}", flush=True)
        time.sleep(WAIT_POLL_S)

    log_dir = cfg.path("log_dir")
    log_dir.mkdir(parents=True, exist_ok=True)
    lock = EtLock(log_dir / "collector.lock")
    try:
        lock.acquire()
    except LockBusy as exc:
        print(f"REFUSED: {exc}")
        return EXIT["LOCKED"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    logger = logging.getLogger("et")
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
    transport.enabled = True                       # gates passed: approval given, predecessors finished
    pacer = sg.make_pacer(cfg.root, "et", queue.path, stop_check=stop_requested, log=logger.info) \
        if args.parallel else None
    client = EtClient(cfg, cp, transport, cfg.path("raw_dir"), run_id=run_id, max_requests=args.max_requests,
                      stop_check=stop_requested, shared_pacer=pacer)
    max_att = int(cfg.collection["max_window_attempts"])
    last = {"t": 0.0}
    collector = None

    def progress(update: dict, force: bool = False) -> None:
        if not force and time.monotonic() - last["t"] < 10:
            return
        last["t"] = time.monotonic()
        cov.write_progress(queue.progress_file, cp, queue, max_att,
                           process_status=update.get("process_status", "RUNNING"),
                           current=collector.current if collector else None, run_id=run_id,
                           requests_this_run=client.stats.transmitted)

    collector = col.Collector(cfg, queue, cp, client, sleeper=time.sleep, stop_requested=stop_requested,
                              on_progress=progress)
    logger.info("ET run %d started: states %s, %s..%s, checkpoint %s", run_id, queue.states, queue.start, queue.end,
                cfg.storage["checkpoint_path"])
    outcome, detail = "INTERRUPTED", ""
    try:
        outcome = collector.run()
    except col.StopRun as exc:
        outcome, detail = exc.outcome, exc.detail
    except SourceSafetyStop as exc:               # parallel mode: the gate withdrew permission; resumable
        outcome, detail = "STOPPED_SOURCE_SAFETY", str(exc)
    except PacerStopRequested as exc:
        outcome, detail = col.STOPPED_BY_OPERATOR, str(exc)
    except DiskSpaceLow as exc:
        done = cp.scalar("SELECT COUNT(*) FROM windows WHERE status IN ('COMPLETE','CONFIRMED_EMPTY','SPLIT')")
        left = cp.scalar("SELECT COUNT(*) FROM windows WHERE status IN ('PENDING','PARTIAL','FAILED')")
        reqs = cp.scalar("SELECT COUNT(*) FROM requests")
        body = cp.scalar("SELECT SUM(body_bytes) FROM requests")
        outcome = "STOPPED_DISK_SPACE"
        detail = (f"{exc}. So far {reqs} requests, {body / 1024 ** 2:.1f} MiB of response bodies (stored gzip-compressed "
                  f"plus ~1 KiB metadata each); {done} windows finished, {left} left. Free at least "
                  f"{cfg.storage.get('min_free_gib')} GiB (reserve) plus about {max(1, left) * 0.05:.1f} MiB per "
                  f"remaining window, then run the same command")
    except KeyboardInterrupt:
        outcome, detail = "INTERRUPTED", "aborted by a second Ctrl+C; checkpoint is consistent"
    finally:
        transport.close()
        try:
            progress({"process_status": "FINISHED" if outcome == "QUEUE_FINISHED" else outcome}, force=True)
            cp.end_run(run_id, outcome)
        finally:
            if outcome == col.STOPPED_BY_OPERATOR and stop_file.exists():
                stop_file.rename(stop_file.with_name(f"STOP.honoured_{stamp}"))
    logger.info("run %d ended: %s %s (requests this run %d)", run_id, outcome, detail, client.stats.transmitted)
    if outcome == "QUEUE_FINISHED":
        try:
            s = cov.export(cp, cfg, queue, max_att)
            logger.info("export: %d partition files, %d rows; complete=%s; unresolved items %d",
                        s["partitions"]["files"], s["partitions"]["rows_written"], s["complete"], s["unresolved_items"])
        except DiskSpaceLow as exc:
            logger.error("export stopped: %s", exc)
    cp.close()
    lock.release()
    return EXIT.get(outcome, 5)


def cmd_contract_probe(cfg, queue) -> int:
    """One request that confirms the ET data endpoint's contract. Recorded in the ET checkpoint's request ledger and
    meta ``endpoint_identity_probe``; never repeated automatically; no window or discovery state is changed."""
    if not queue.approved:
        print("REFUSED (no request sent): live ET collection is not approved.")
        return EXIT["NOT_APPROVED"]
    gate = sg.evaluate(cfg.root, "et", queue.path)
    if not gate["ok"]:
        print("REFUSED (no request sent): parallel source-safety gate: " + "; ".join(gate["reasons"]))
        return EXIT["SOURCE_SAFETY"]
    log_dir = cfg.path("log_dir")
    log_dir.mkdir(parents=True, exist_ok=True)
    lock = EtLock(log_dir / "collector.lock")
    try:
        lock.acquire()
    except LockBusy as exc:
        print(f"REFUSED: {exc}")
        return EXIT["LOCKED"]
    cp = ck.Checkpoint(cfg.path("checkpoint_path"))
    try:
        prev = cp.get_meta(col.PROBE_META)
        if prev:
            print("Contract probe already performed for this checkpoint; no request sent. Recorded result:")
            print(json.dumps(json.loads(prev), indent=1, ensure_ascii=False))
            return 0 if json.loads(prev).get("verdict") == "VERIFIED" else EXIT[col.BLOCKED_CONTRACT]
        cal = cfg.raw["calibration"]
        stop_file = log_dir / "STOP"
        run_id = cp.start_run(os.getpid(), "contract probe: one ET data request (Chennai / NRSC VIC MODEL, archived "
                                           "calibration window)")
        transport = HttpsTransport(cfg.source["allowed_hosts"], float(cfg.network["request_timeout_sec"]))
        transport.enabled = True                     # gates passed: approval, parallel gate, ET lock
        pacer = sg.make_pacer(cfg.root, "et", queue.path, stop_check=stop_file.exists, log=print)
        client = EtClient(cfg, cp, transport, cfg.path("raw_dir"), run_id=run_id, max_requests=1,
                          stop_check=lambda: True, shared_pacer=pacer)          # exactly one attempt, no retry
        verdict = None
        try:
            q = ec.data_params(cal["state"], cal["district"], cal["agency"], cal["short_window"][0],
                               cal["short_window"][1], 0, int(cfg.collection["page_size"]))
            res = client.call(kind="contract_probe", path=cfg.source["data_endpoint"], query=q,
                              rel_dir="contract_probe", task_id="contract_probe", page=0)
            verdict = col.evaluate_probe(res.cls.kind, res.cls.records, cal, http_status=res.raw.http_status,
                                         raw_path=res.raw_path, url=res.url)
        except (SourceSafetyStop, PacerStopRequested, DiskSpaceLow) as exc:
            print(f"probe not sent: {exc}")
        finally:
            transport.close()
        if verdict is None:
            cp.end_run(run_id, "CONTRACT_PROBE_NOT_SENT")
            return EXIT["SOURCE_SAFETY"]
        verdict["probed_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cp.set_meta(col.PROBE_META, json.dumps(verdict, ensure_ascii=False))
        cp.end_run(run_id, "CONTRACT_PROBE_" + verdict["verdict"])
        print(json.dumps(verdict, indent=1, ensure_ascii=False))
        return 0 if verdict["verdict"] == "VERIFIED" else EXIT[col.BLOCKED_CONTRACT]
    finally:
        cp.close()
        lock.release()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--queue", default="config/et_four_state_queue.json")
    ap.add_argument("--config", default=None, help="default config/et.json")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--status", action="store_true")
    g.add_argument("--check-predecessors", action="store_true")
    g.add_argument("--export", action="store_true")
    g.add_argument("--contract-probe", action="store_true",
                   help="one ET data request confirming the endpoint contract (needs approval + parallel gate)")
    ap.add_argument("--wait-for-predecessors", action="store_true")
    ap.add_argument("--allow-concurrent-groundwater", action="store_true",
                    help="user's explicit choice to run while groundwater is active")
    ap.add_argument("--allow-before-rainfall", action="store_true",
                    help="user's explicit choice to run before rainfall has finished")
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
    if args.check_predecessors:
        return EXIT["PREDECESSOR"] if predecessor_blockers(cfg, verbose=True) else 0
    if args.export:
        return cmd_export(cfg, queue)
    if args.contract_probe:
        return cmd_contract_probe(cfg, queue)
    return cmd_run(cfg, queue, args)


if __name__ == "__main__":
    sys.exit(main())
