"""M8 environmental fusion and feature engineering - command line.

Run with the isolated geo environment (shapely + pyarrow), never the collectors' .venv:
    .\\.venv_geo\\Scripts\\python.exe -B level4_features\\build_features.py --validate-offline
    .\\.venv_geo\\Scripts\\python.exe -B level4_features\\build_features.py --status
    .\\.venv_geo\\Scripts\\python.exe -B level4_features\\build_features.py --check-readiness
    .\\.venv_geo\\Scripts\\python.exe -B level4_features\\build_features.py --build
    .\\.venv_geo\\Scripts\\python.exe -B level4_features\\build_features.py --resume
    .\\.venv_geo\\Scripts\\python.exe -B level4_features\\build_features.py --build --exploratory-snapshot <dir>

--status and --check-readiness are read-only (they write nothing except, for --check-readiness, the readiness
report under data/audit/m8). --build refuses to run while any blocking readiness gate fails and prints the exact
blockers. --resume continues an interrupted build from data/processed/ml_features/_work/work_state.json
(unchanged partitions are skipped; a partition's outputs are replaced, never duplicated).
The collectors, their checkpoints, queues, authorizations, MILESTONES.md and config/project.json are never touched.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level4_features.src import fixtures, pipeline                        # noqa: E402
from level4_features.src.io_utils import write_json                                  # noqa: E402
from level4_features.src.source_inventory import SOURCES, verify_snapshot           # noqa: E402

CONFIG = ROOT / "config" / "m8_feature_config.json"


def load_cfg() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def _logger(log_dir: Path, name: str) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    lg = logging.getLogger(f"m8.{name}")
    lg.setLevel(logging.INFO)
    lg.handlers.clear()
    fh = logging.FileHandler(log_dir / f"m8_{name}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.log",
                             encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    lg.addHandler(fh)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(logging.Formatter("%(message)s"))
    lg.addHandler(sh)
    return lg


def validate_offline(cfg: dict) -> int:
    """Mode 1: synthetic fixtures -> full pipeline twice (verified and default semantics) + interrupted/resume."""
    off = ROOT / cfg["paths"]["offline_root"]
    pipeline.reset_offline_tree(off)
    results = {}
    for name, verified in (("verified_semantics", True), ("default_semantics", False)):
        root = off / name
        c = fixtures.offline_config(cfg, verified)
        info = fixtures.build_fixture_tree(root, c)
        log = _logger(root / c["paths"]["log_dir"], f"offline_{name}")
        log.info("SYNTHETIC offline validation (%s): %s", name, info)
        s = pipeline.run_build(root, c, mode="offline", log=log)
        results[name] = {"status": s["status"], "datasets_written": sorted(s["datasets_written"]),
                         "datasets_not_written": s["datasets_not_written"], "dataset_rows": s["dataset_rows"],
                         "partitions": s["partitions"]}
    # interrupted build then resume (scenario 20)
    root = off / "interrupted_resume"
    c = fixtures.offline_config(cfg, True)
    fixtures.build_fixture_tree(root, c)
    log = _logger(root / c["paths"]["log_dir"], "offline_resume")
    try:
        pipeline.run_build(root, c, mode="offline", log=log, fail_after=3)
        interrupted = False
    except pipeline.InterruptedBuild as e:
        interrupted = str(e)
    s = pipeline.run_build(root, c, mode="offline", log=log)
    results["interrupted_resume"] = {"interrupted": interrupted, "resume_partitions": s["partitions"],
                                     "dataset_rows": s["dataset_rows"]}
    write_json(off / "OFFLINE_VALIDATION_SUMMARY_SYNTHETIC.json",
               {"synthetic": True, "note": "synthetic fixtures only; not real data; no model trained",
                "results": results})
    print(json.dumps(results, indent=1))
    return 0


def status(cfg: dict) -> int:
    """Read-only view of sources, work state and outputs."""
    from level4_features.src.source_inventory import source_status
    out = {"sources": {}}
    for s in SOURCES:
        st = source_status(ROOT, cfg, s, check_schema=False)
        out["sources"][s] = {k: st[k] for k in ("partition_files", "states", "years", "writer_activity", "blockers")}
    wp = ROOT / cfg["paths"]["work_dir"] / "work_state.json"
    if wp.is_file():
        w = json.loads(wp.read_text(encoding="utf-8"))
        out["work_state"] = {"partitions_processed": len(w.get("partitions", {})),
                             "pipeline_version": w.get("pipeline_version")}
    else:
        out["work_state"] = "none (no real build started)"
    sp = ROOT / cfg["paths"]["audit_dir"] / "m8_final_summary.json"
    out["last_real_summary"] = (json.loads(sp.read_text(encoding="utf-8"))["status"] if sp.is_file() else "none")
    op = ROOT / cfg["paths"]["offline_root"] / "OFFLINE_VALIDATION_SUMMARY_SYNTHETIC.json"
    out["offline_validation"] = "present" if op.is_file() else "not run"
    print(json.dumps(out, indent=1))
    return 0


def check_readiness(cfg: dict, write: bool = True) -> dict:
    r = pipeline.check_readiness(ROOT, cfg)
    if write:
        write_json(ROOT / cfg["paths"]["audit_dir"] / "readiness_report.json", r)
    slim = {"ready_for_final_build": r["ready_for_final_build"], "blockers": r["blockers"],
            "non_blocking": [f"{g['gate']}: {g['detail']}" for g in r["gates"] if not g["blocking"] and not g["passed"]]}
    print(json.dumps(slim, indent=1))
    return r


def build(cfg: dict, resume: bool, snapshot: str | None) -> int:
    log = _logger(ROOT / cfg["paths"]["log_dir"], "build")
    if snapshot:
        snap = Path(snapshot).resolve()
        ok, probs = verify_snapshot(snap)
        if not ok:
            log.error("snapshot not verified: %s", probs[:20])
            return 2
        pdirs = {s: snap / s for s in SOURCES}
        out = ROOT / cfg["paths"]["out_root"] / "_exploratory_snapshot" / snap.name
        s = pipeline.run_build(ROOT, cfg, pdirs=pdirs, out_root=out, audit_dir=out / "_audit", work=out / "_work",
                               mode="exploratory_snapshot", log=log)
        log.info("EXPLORATORY snapshot build (not final): %s", s["status"])
        return 0
    wp = ROOT / cfg["paths"]["work_dir"] / "work_state.json"
    if resume and not wp.is_file():
        log.error("--resume: no work state at %s; use --build", wp)
        return 2
    r = check_readiness(cfg)
    if r["blockers"]:
        log.error("BUILD REFUSED: %d blocking readiness gate(s) failed:", len(r["blockers"]))
        for b in r["blockers"]:
            log.error("  - %s", b)
        return 2
    s = pipeline.run_build(ROOT, cfg, mode="real", readiness=r, log=log)
    log.info("M8 build finished: %s", s["status"])
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--validate-offline", action="store_true")
    g.add_argument("--status", action="store_true")
    g.add_argument("--check-readiness", action="store_true")
    g.add_argument("--build", action="store_true")
    g.add_argument("--resume", action="store_true")
    ap.add_argument("--exploratory-snapshot", help="verified read-only snapshot directory (with --build)")
    a = ap.parse_args(argv)
    cfg = load_cfg()
    if a.validate_offline:
        return validate_offline(cfg)
    if a.status:
        return status(cfg)
    if a.check_readiness:
        check_readiness(cfg)
        return 0
    return build(cfg, resume=a.resume, snapshot=a.exploratory_snapshot)


if __name__ == "__main__":
    sys.exit(main())
