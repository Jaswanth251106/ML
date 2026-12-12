"""NWDP bulk acquisition command line (groundwater level and rainfall).

    .venv\\Scripts\\python.exe -B level_nwdp_bulk\\collect_nwdp.py --discover
    .venv\\Scripts\\python.exe -B level_nwdp_bulk\\collect_nwdp.py --download --datasets groundwater rainfall [--priority 1]
           [--states "Tamil Nadu" ...] [--max-files N] [--max-gb X]
    .venv\\Scripts\\python.exe -B level_nwdp_bulk\\collect_nwdp.py --status
    .venv\\Scripts\\python.exe -B level_nwdp_bulk\\collect_nwdp.py --process [--datasets ...]
    .venv\\Scripts\\python.exe -B level_nwdp_bulk\\collect_nwdp.py --verify
    .venv\\Scripts\\python.exe -B level_nwdp_bulk\\collect_nwdp.py --coverage
    .venv\\Scripts\\python.exe -B level_nwdp_bulk\\collect_nwdp.py --compare-india-wris --states "Madhya Pradesh" ...
    .venv\\Scripts\\python.exe -B level_nwdp_bulk\\collect_nwdp.py --reports

Independent of the India-WRIS collectors. It reads their data only through read-only snapshots and never
writes to their checkpoints, configuration or raw stores.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from level_nwdp_bulk import catalogue, download                    # noqa: E402
from level_nwdp_bulk import checkpoint as ck                         # noqa: E402
from level_nwdp_bulk import settings                                 # noqa: E402

EXIT_OK, EXIT_ERROR, EXIT_PARTIAL, EXIT_LOCKED = 0, 1, 3, 4


def setup_log(cfg, name: str) -> Path:
    d = cfg.p("log_dir")
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{name}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.log"
    h = logging.FileHandler(path, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger("nwdp")
    root.addHandler(h)
    root.setLevel(logging.INFO)
    return path


def emit(obj) -> None:
    print(json.dumps(obj, indent=1, ensure_ascii=False, default=str))


def status(cfg) -> dict:
    p = cfg.p("checkpoint")
    if not p.exists():
        return {"checkpoint": "absent", "next": "--discover"}
    with ck.NwdpCheckpoint(p, readonly=True) as cp:
        snap = cp.con.execute("SELECT * FROM catalogue_snapshots ORDER BY snapshot_id DESC LIMIT 1").fetchone()
        sel = cp.rows("SELECT dataset_kind, priority, COUNT(*) n, SUM(size_declared) b FROM resources "
                      "WHERE selected=1 GROUP BY 1,2 ORDER BY 1,2")
        dls = cp.rows("SELECT r.dataset_kind, d.state, COUNT(*) n, SUM(COALESCE(d.final_size,0)) b "
                      "FROM downloads d JOIN resources r USING(resource_id) GROUP BY 1,2 ORDER BY 1,2")
        proc = cp.rows("SELECT state, COUNT(*) n, SUM(rows_normalized) rn, SUM(rows_quarantined) rq "
                       "FROM processing GROUP BY 1")
        return {
            "catalogue": dict(snap) if snap else None,
            "selected_resources": [{"dataset": r["dataset_kind"], "priority": r["priority"], "files": r["n"],
                                    "declared_gb": round((r["b"] or 0) / 1e9, 3)} for r in sel],
            "downloads": [{"dataset": r["dataset_kind"], "state": r["state"], "files": r["n"],
                           "gb": round(r["b"] / 1e9, 3)} for r in dls],
            "processing": [dict(r) for r in proc],
            "not_yet_downloaded": cp.one("SELECT COUNT(*) FROM resources r WHERE selected=1 AND NOT EXISTS "
                                         "(SELECT 1 FROM downloads d WHERE d.resource_id=r.resource_id "
                                         "AND d.state='COMPLETE')"),
        }


def main(argv=None, fetch=None) -> int:
    ap = argparse.ArgumentParser(prog="collect_nwdp", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    for flag in ("--discover", "--download", "--status", "--process", "--verify", "--coverage",
                 "--compare-india-wris", "--reports"):
        g.add_argument(flag, action="store_true")
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--datasets", nargs="+", default=["groundwater", "rainfall"], choices=["groundwater", "rainfall"])
    ap.add_argument("--priority", nargs="+", type=int, default=None, help="1 pilot/IMD, 2 other states, 3 period unknown")
    ap.add_argument("--states", nargs="+", default=None)
    ap.add_argument("--resource-ids", nargs="+", default=None)
    ap.add_argument("--max-files", type=int, default=None)
    ap.add_argument("--max-gb", type=float, default=None)
    ap.add_argument("--gw-start", type=str, default=None, help="Optional YYYY-MM-DD start date override for groundwater normalization")
    a = ap.parse_args(argv)
    cfg = settings.load(a.config)
    if a.status:
        emit(status(cfg))
        return EXIT_OK
    name = next(k for k in ("discover", "download", "process", "verify", "coverage", "compare_india_wris", "reports")
                if getattr(a, k))
    logp = setup_log(cfg, name)
    fetch = fetch or download.urllib_fetch(cfg)
    try:
        if a.discover:
            with ck.NwdpCheckpoint(cfg.p("checkpoint")) as cp:
                pk, blob, url = catalogue.fetch_catalogue(cfg, lambda u: download.fetch_bytes(fetch, u))
                emit({"discover": catalogue.store_snapshot(cp, cfg, pk, blob, url), "log": str(logp)})
            return EXIT_OK
        if a.download:
            with ck.NwdpCheckpoint(cfg.p("checkpoint")) as cp:
                out = download.run(cfg, cp, fetch, a.datasets, a.priority, a.states, a.max_files,
                                   int(a.max_gb * 1e9) if a.max_gb else None, a.resource_ids)
            out["log"] = str(logp)
            emit(out)
            return EXIT_OK if not out["stopped"] and set(out["outcomes"]) <= {"COMPLETE", "SKIPPED_UNCHANGED"} \
                else EXIT_PARTIAL
        from level_nwdp_bulk import pipeline                         # processing, coverage, comparison, reports
        return pipeline.dispatch(name, cfg, a, emit, logp)
    except ck.LockedError as e:
        emit({"error": f"another NWDP process holds the checkpoint lock: {e}"})
        return EXIT_LOCKED
    except KeyboardInterrupt:
        emit({"interrupted": True, "note": "resumable: run the same command again", "log": str(logp)})
        return 130


if __name__ == "__main__":
    sys.exit(main())
