"""Nationwide M7 extension: official unit types, acquisition (LGD + Bharat Maps) and the identity/geometry registry.

    .venv\\Scripts\\python.exe -B level4_geography\\collect_nationwide_geography.py --steps unit_types acquire
    .venv\\Scripts\\python.exe -B level4_geography\\collect_nationwide_geography.py --steps build      (offline)

Config: config/geography_nationwide_config.json. One process at a time (PID lock in the log folder).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level4_labels.nationwide.states import match_state  # noqa: E402
from level4_labels.verification.checks import TextCache  # noqa: E402
from level4_geography.nationwide import unit_types as UT  # noqa: E402

CFG = ROOT / "config" / "geography_nationwide_config.json"


def pid_alive(pid: int) -> bool:
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259
    except Exception:                                           # pragma: no cover
        return True


def official_unit_types(root: Path, cfg: dict) -> tuple[dict, list[dict]]:
    tc = TextCache(root)
    types, rows = {}, []
    for yr, doc in cfg["unit_type_sources"].items():
        m, ev = UT.parse(tc.pages(doc) or [], match_state)
        types[int(yr)] = m
        for st, t in sorted(m.items()):
            rows.append({"assessment_year": yr, "state": st, "official_unit_type": t, "source_document": doc,
                         "source_page": ev["page"], "evidence": "National Compilation note under the state-wise "
                         "categorization table (unit type list)"})
    return types, rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--steps", nargs="+", default=["unit_types", "acquire", "build"],
                    choices=["unit_types", "acquire", "build"])
    ap.add_argument("--max-requests", type=int, default=None)
    a = ap.parse_args(argv)
    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    logd = ROOT / cfg["storage"]["log_dir"]
    logd.mkdir(parents=True, exist_ok=True)
    lock = logd / "collect_nationwide_geography.lock"
    if lock.is_file():
        try:
            pid = int(lock.read_text().strip() or 0)
        except ValueError:
            pid = 0
        if pid and pid != os.getpid() and pid_alive(pid):
            print(f"another run is active (PID {pid}); refusing", file=sys.stderr)
            return 6
    lock.write_text(str(os.getpid()))
    logf = open(logd / f"run_{time.strftime('%Y%m%dT%H%M%S')}.log", "a", encoding="utf-8")

    def log(m):
        line = f"{time.strftime('%H:%M:%S')} {m}"
        print(line, flush=True)
        logf.write(line + "\n")
        logf.flush()
    try:
        aud = ROOT / cfg["storage"]["audit_dir"]
        aud.mkdir(parents=True, exist_ok=True)
        types, rows = official_unit_types(ROOT, cfg)
        if "unit_types" in a.steps:
            with open(aud / "official_unit_types.csv", "w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
                w.writeheader()
                w.writerows(rows)
            log(f"official unit types: {len(rows)} state-years")
        if "acquire" in a.steps:
            from level4_geography.nationwide import acquire
            s = acquire.run(ROOT, cfg, types, log, a.max_requests)
            (aud / "acquisition_summary.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
            log("acquisition finished")
        if "build" in a.steps:
            from level4_geography.nationwide import build
            s = build.run(ROOT, cfg, types, log)
            log(f"build finished: {json.dumps(s)[:600]}")
    finally:
        lock.unlink(missing_ok=True)
        logf.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
