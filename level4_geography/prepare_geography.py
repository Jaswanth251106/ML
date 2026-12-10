"""M7 geographic reference preparation (four states). Independent of the environmental collectors.

  .venv\\Scripts\\python.exe -B level4_geography\\prepare_geography.py              # acquire (resumes) + build
  .venv\\Scripts\\python.exe -B level4_geography\\prepare_geography.py --steps build  # offline rebuild
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from level4_geography.src.georef_registry import GeoRegistry  # noqa: E402
from level4_geography.src import official_boundary_sources as sources  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(ROOT / "config" / "geography_four_state_config.json"))
    ap.add_argument("--steps", nargs="+", default=["acquire", "build"], choices=["acquire", "build"])
    a = ap.parse_args(argv)
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    st = cfg["storage"]
    log_dir = ROOT / st["log_dir"]
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[
        logging.FileHandler(log_dir / f"run_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout)])
    log = logging.getLogger("m7").info
    raw = ROOT / st["raw_dir"]
    reg = GeoRegistry(ROOT / st["checkpoint"])
    try:
        if "acquire" in a.steps:
            f = sources.Fetcher(cfg["network"], reg, raw, log)
            lgd = sources.collect_lgd(f, cfg)
            codes = {s["stateNameEnglish"].strip().upper(): s["stateCode"] for s in lgd["states"]}
            for layer in cfg["boundary_layers"]:
                for s in cfg["states"]:
                    sources.collect_boundary_layer(f, layer, s, codes[s["name"].upper()],
                                                   cfg["boundary_query"]["ids_per_request"])
            log("acquire: done")
        if "build" in a.steps:
            from level4_geography.src.build import build_all
            summary = build_all(cfg, ROOT, reg, log)
            log("build: " + json.dumps(summary["totals"]))
    finally:
        reg.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
