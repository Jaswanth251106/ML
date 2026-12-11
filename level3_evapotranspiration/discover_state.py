"""Add ONE state to the ET verified registry: probe its candidate districts (one request each, a second only for
districts with no data in the first window), write the state's own registry and report, then append its rows to
``et_source_registry.csv`` (backup first; refuses if the state already has rows). Existing rows are never changed.

    .venv\\Scripts\\python.exe -B level3_evapotranspiration\\discover_state.py --state Kerala --parallel
Needs the ET queue approval and the parallel source-safety gate; requests share the India-WRIS pacer.
"""
from __future__ import annotations

import argparse
import csv
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from collection_parallel import source_gate as sg  # noqa: E402
from level3_evapotranspiration.src import et_discovery as disc  # noqa: E402
from level3_evapotranspiration.src.et_client import HttpsTransport  # noqa: E402
from level3_evapotranspiration.src.et_config import load_config, load_queue  # noqa: E402
from level3_evapotranspiration.src.et_guard import EtLock, LockBusy  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", required=True)
    ap.add_argument("--queue", default="config/et_four_state_queue.json")
    ap.add_argument("--parallel", action="store_true", required=True)
    a = ap.parse_args(argv)
    cfg, queue = load_config(), load_queue(Path(a.queue))
    if a.state not in queue.states:
        print(f"REFUSED: {a.state} is not in the queue's states")
        return 2
    if not queue.approved:
        print("REFUSED (no request sent): ET collection is not approved")
        return 2
    reg = ROOT / "data/processed/evapotranspiration/et_source_registry.csv"
    with reg.open(encoding="utf-8", newline="") as f:
        existing = list(csv.DictReader(f))
    if any(r["state"] == a.state for r in existing):
        print(f"REFUSED: the registry already has rows for {a.state}")
        return 2
    gate = sg.evaluate(cfg.root, "et", queue.path)
    if not gate["ok"]:
        print("REFUSED (no request sent): parallel source-safety gate: " + "; ".join(gate["reasons"]))
        return 8
    lock = EtLock(cfg.path("log_dir") / "collector.lock")
    try:
        lock.acquire()
    except LockBusy as exc:
        print(f"REFUSED: {exc}")
        return 6
    try:
        pacer = sg.make_pacer(cfg.root, "et", queue.path, log=print)
        transport = HttpsTransport(cfg.source["allowed_hosts"], float(cfg.network["request_timeout_sec"]))
        transport.enabled = True
        slug = a.state.lower().replace(" ", "_")
        own_reg = ROOT / f"data/processed/evapotranspiration/et_source_registry_{slug}.csv"
        own_rep = ROOT / f"data/audit/m5/et_source_discovery_report_{slug}.json"
        try:
            rows, report = disc.run_discovery(ROOT, pacer, transport, states=[a.state], registry_path=own_reg,
                                              report_path=own_rep)
        finally:
            transport.close()
        ok = [r for r in rows if r["may_proceed"] == "true"]
        print(f"{a.state}: {len(rows)} candidates, {len(ok)} verified with ET data")
        if not ok:
            print("No verified district: the main registry was NOT changed.")
            return 4
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        shutil.copy2(reg, reg.with_name(f"et_source_registry.before_{slug}_{stamp}.csv.bak"))
        tmp = reg.with_suffix(".csv.tmp")
        with tmp.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=disc.REGISTRY_COLUMNS)
            w.writeheader()
            w.writerows(existing + rows)
        tmp.replace(reg)
        print(f"appended {len(rows)} rows to {reg.name}; own registry {own_reg.name}")
        return 0
    finally:
        lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
