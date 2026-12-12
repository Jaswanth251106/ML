"""Resumable India-WRIS Evapotranspiration collector for remaining States/UTs.

Keeps the verified 5-state M5 checkpoint (``data/checkpoints/evapotranspiration.sqlite``) untouched by
using ``config/et_remaining.json`` and ``config/et_remaining_queue.json`` with an isolated checkpoint,
raw store, partition directory, audit directory, and log directory.

Usage (from E:\\classification):
    .venv\\Scripts\\python.exe -B level3_evapotranspiration\\collect_remaining.py --states Chandigarh Goa Puducherry
    .venv\\Scripts\\python.exe -B level3_evapotranspiration\\collect_remaining.py --discover-only
    .venv\\Scripts\\python.exe -B level3_evapotranspiration\\collect_remaining.py
    .venv\\Scripts\\python.exe -B level3_evapotranspiration\\collect_remaining.py --status
    .venv\\Scripts\\python.exe -B level3_evapotranspiration\\collect_remaining.py --export
"""
from __future__ import annotations

import argparse
import csv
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
from level3_evapotranspiration.collect_et import EXIT, predecessor_blockers  # noqa: E402
from level3_evapotranspiration.src import et_checkpoint as ck  # noqa: E402
from level3_evapotranspiration.src import et_collector as col  # noqa: E402
from level3_evapotranspiration.src import et_contract as ec  # noqa: E402
from level3_evapotranspiration.src import et_coverage as cov  # noqa: E402
from level3_evapotranspiration.src import et_discovery as disc  # noqa: E402
from level3_evapotranspiration.src.et_client import DiskSpaceLow, EtClient, HttpsTransport  # noqa: E402
from level3_evapotranspiration.src.et_config import load_config, load_queue  # noqa: E402
from level3_evapotranspiration.src.et_guard import EtLock, LockBusy  # noqa: E402

DEFAULT_CFG = Path("config/et_remaining.json")
DEFAULT_QUEUE = Path("config/et_remaining_queue.json")


class _LocalPacer:
    """Rate limiter honoring config requests_per_second when running sequentially."""

    def __init__(self, rps: float, stop_check) -> None:
        self.interval = 1.0 / max(rps, 1e-6)
        self.stop_check = stop_check
        self._last = 0.0

    def acquire(self) -> None:
        if self.stop_check():
            raise PacerStopRequested("STOP file found or interrupt requested")
        wait = self.interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()


def _ensure_year_calibration(cfg, cp: ck.Checkpoint, client: EtClient, logger: logging.Logger) -> None:
    """Verify Chennai 2024 calendar-year window once on this isolated checkpoint."""
    if cp.get_meta("window_policy"):
        return
    cal = cfg.raw["calibration"]
    for label, (s, e), pol in (
        ("year", cal["year_window"], col.POLICY_YEAR),
        ("short", cal["short_window"], col.POLICY_MONTH),
    ):
        q = ec.data_params(cal["state"], cal["district"], cal["agency"], s, e, 0, int(cfg.collection["page_size"]))
        res = client.call(
            kind="calibration",
            path=cfg.source["data_endpoint"],
            query=q,
            rel_dir=f"calibration/{label}",
            task_id=f"calibration:{label}",
            page=0,
        )
        k = res.cls.kind
        if k == ec.OK and col.known_values_present(res.cls.records, cal["known_values"]):
            note = f"{label} window {s}..{e} returned the known values (evidence {res.raw_path})"
            cp.set_meta("window_policy", pol)
            cp.set_meta("window_policy_evidence", note)
            logger.info("calibration %s: %s", pol, note)
            return
        if ec.is_retryable(res.cls) or k == ec.API_ERROR:
            raise col.StopRun(col.STOPPED_SOURCE_UNAVAILABLE, f"calibration failed ({k}: {res.cls.detail})")
    raise col.StopRun(col.BLOCKED_CONTRACT, "calibration did not reproduce the archived Chennai ET values")


def _discover_missing_states(
    cfg,
    queue_states: list[str],
    transport: HttpsTransport,
    pacer,
    logger: logging.Logger,
) -> Path:
    """Discover ET districts state-by-state and persist each state immediately into et_remaining_registry.csv."""
    reg_rel = cfg.source.get("verified_registry_path", "data/processed/evapotranspiration/et_remaining_registry.csv")
    reg_path = (ROOT / reg_rel).resolve()
    existing: list[dict] = []
    if reg_path.is_file():
        with reg_path.open(encoding="utf-8", newline="") as f:
            existing = list(csv.DictReader(f))
    done_states = {(r.get("state") or "").strip() for r in existing}
    missing = [s for s in queue_states if s not in done_states]
    if not missing:
        return reg_path

    logger.info("Running ET district discovery for %d state(s): %s", len(missing), missing)
    tmp_reg = reg_path.with_name("et_remaining_registry.partial.csv")
    rep_path = cfg.path("coverage_dir") / "et_source_discovery_report.json"
    reg_path.parent.mkdir(parents=True, exist_ok=True)

    for st in missing:
        new_rows, _report = disc.run_discovery(
            ROOT,
            pacer,
            transport,
            states=[st],
            registry_path=tmp_reg,
            report_path=rep_path,
            log=logger.info,
        )
        existing.extend(new_rows)
        tmp = reg_path.with_suffix(".csv.tmp")
        with tmp.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=disc.REGISTRY_COLUMNS)
            w.writeheader()
            w.writerows(existing)
        tmp.replace(reg_path)
        if tmp_reg.exists():
            tmp_reg.unlink()
    return reg_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(DEFAULT_CFG))
    ap.add_argument("--queue", default=str(DEFAULT_QUEUE))
    ap.add_argument("--states", nargs="+", default=None, help="subset of queue states to run in this pass")
    ap.add_argument("--discover-only", action="store_true", help="only run district discovery into the registry")
    ap.add_argument("--max-requests", type=int, default=None)
    ap.add_argument("--parallel", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--export", action="store_true")
    args = ap.parse_args(argv)

    cfg = load_config(Path(args.config))
    queue = load_queue(Path(args.queue))
    if args.states:
        unknown = [s for s in args.states if s not in queue.states]
        if unknown:
            print(f"REFUSED: unknown states not in queue: {unknown}")
            return 2
        queue.states = list(args.states)

    if args.status:
        from level3_evapotranspiration.collect_et import cmd_status
        return cmd_status(cfg, queue)
    if args.export:
        from level3_evapotranspiration.collect_et import cmd_export
        return cmd_export(cfg, queue)
    if not queue.approved:
        print("REFUSED (no request sent): live collection not approved in queue.")
        return EXIT["NOT_APPROVED"]

    if args.parallel:
        gate = sg.evaluate(cfg.root, "et", queue.path)
        if not gate["ok"]:
            print("REFUSED: parallel source-safety gate: " + "; ".join(gate["reasons"]))
            return EXIT["SOURCE_SAFETY"]
    else:
        blockers = predecessor_blockers(cfg, verbose=False)
        if blockers:
            print("REFUSED: " + "; ".join(blockers))
            return EXIT["PREDECESSOR"]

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
    logger.handlers.clear()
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
        logger.warning("Ctrl+C: finishing current request, then stopping")

    signal.signal(signal.SIGINT, on_sigint)
    stop_requested = lambda: interrupted["n"] > 0 or stop_file.exists()

    cp = ck.Checkpoint(cfg.path("checkpoint_path"))
    run_id = cp.start_run(os.getpid(), f"remaining queue={queue.path.name} states={len(queue.states)}")
    transport = HttpsTransport(cfg.source["allowed_hosts"], float(cfg.network["request_timeout_sec"]))
    transport.enabled = True
    pacer = (
        sg.make_pacer(cfg.root, "et", queue.path, stop_check=stop_requested, log=logger.info)
        if args.parallel
        else _LocalPacer(float(cfg.network["requests_per_second"]), stop_requested)
    )
    client = EtClient(
        cfg,
        cp,
        transport,
        cfg.path("raw_dir"),
        run_id=run_id,
        max_requests=args.max_requests,
        stop_check=stop_requested,
        shared_pacer=pacer if args.parallel else None,
    )
    max_att = int(cfg.collection["max_window_attempts"])
    last = {"t": 0.0}
    collector = None

    def progress(update: dict, force: bool = False) -> None:
        if not force and time.monotonic() - last["t"] < 10:
            return
        last["t"] = time.monotonic()
        cov.write_progress(
            queue.progress_file,
            cp,
            queue,
            max_att,
            process_status=update.get("process_status", "RUNNING"),
            current=collector.current if collector else None,
            run_id=run_id,
            requests_this_run=client.stats.transmitted,
        )

    outcome, detail = "INTERRUPTED", ""
    try:
        _ensure_year_calibration(cfg, cp, client, logger)
        if args.discover_only:
            _discover_missing_states(cfg, queue.states, transport, pacer, logger)
            outcome = "DISCOVERY_FINISHED"
        else:
            if not cp.get_meta("catalogue_status"):
                cp.set_meta(
                    "catalogue_status",
                    json.dumps(
                        {
                            "et_dataset_code": None,
                            "status": "NOT_LISTED",
                            "evidence": "data/raw/evapotranspiration/collection/discovery/catalogue/20261204T053856_d7d85938ae.json.gz",
                        }
                    ),
                )
            cp.set_meta("discovery_mode", "VERIFIED_SOURCE_REGISTRY")
            collector = col.Collector(
                cfg,
                queue,
                cp,
                client,
                sleeper=time.sleep,
                stop_requested=stop_requested,
                on_progress=progress,
            )
            for st in queue.states:
                _discover_missing_states(cfg, [st], transport, pacer, logger)
                if not cp.scalar("SELECT COUNT(*) FROM units WHERE state=?", (st,)):
                    collector._discover_from_registry(add_states={st})
                collector.plan()
                collector.collect()
                progress({"process_status": "COLLECTING"}, force=True)
            if cp.scalar("SELECT COUNT(*) FROM windows WHERE status='FAILED' AND attempts < ?", (max_att,)):
                collector.collect()
            outcome = col.QUEUE_FINISHED
    except col.StopRun as exc:
        outcome, detail = exc.outcome, exc.detail
    except (SourceSafetyStop, PacerStopRequested) as exc:
        outcome, detail = col.STOPPED_BY_OPERATOR, str(exc)
    except DiskSpaceLow as exc:
        outcome, detail = "STOPPED_DISK_SPACE", str(exc)
    except KeyboardInterrupt:
        outcome, detail = "INTERRUPTED", "aborted by second Ctrl+C"
    finally:
        transport.close()
        try:
            progress({"process_status": "FINISHED" if outcome == col.QUEUE_FINISHED else outcome}, force=True)
            cp.end_run(run_id, outcome)
        finally:
            if outcome == col.STOPPED_BY_OPERATOR and stop_file.exists():
                stop_file.rename(stop_file.with_name(f"STOP.honoured_{stamp}"))

    logger.info("run %d ended: %s %s (requests this run %d)", run_id, outcome, detail, client.stats.transmitted)
    if outcome == col.QUEUE_FINISHED:
        s = cov.export(cp, cfg, queue, max_att)
        logger.info(
            "export: %d partition files, %d rows; complete=%s; unresolved=%d",
            s["partitions"]["files"],
            s["partitions"]["rows_written"],
            s["complete"],
            s["unresolved_items"],
        )
    cp.close()
    lock.release()
    return 0 if outcome in (col.QUEUE_FINISHED, "DISCOVERY_FINISHED") else EXIT.get(outcome, 5)


if __name__ == "__main__":
    sys.exit(main())
