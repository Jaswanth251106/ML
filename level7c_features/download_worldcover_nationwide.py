"""Download ESA WorldCover 10m tiles (2020 v100 and 2021 v200) for all 36 States/UTs of India.

Delegates HTTP transport, host allowlisting, pacing, atomic `.part` writes, SHA-256 verification,
existing-file skipping, and manifest logging to `level7c_features.static_download.fetch_file`.

Run with `.venv` or `.venv_geo`:
    .venv_geo\\Scripts\\python.exe -B -u -m level7c_features.download_worldcover_nationwide
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from level7c_features import static_download

ROOT = Path(__file__).resolve().parents[1]
NATIONWIDE_PLAN = ROOT / "config" / "worldcover_nationwide_plan.json"
VINTAGES = (
    ("2020", "ESA_WORLDCOVER_2020_V100", "v100_2020"),
    ("2021", "ESA_WORLDCOVER_2021_V200", "v200_2021"),
)


def load_tiles() -> list[str]:
    plan = json.loads(NATIONWIDE_PLAN.read_text(encoding="utf-8"))
    tiles = plan.get("scope", {}).get("worldcover_tiles", [])
    if not tiles:
        raise SystemExit(f"No worldcover_tiles in {NATIONWIDE_PLAN}")
    return list(tiles)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--vintages", default="2020,2021", help="Comma-separated vintages from 2020,2021")
    ap.add_argument("--tiles", default="", help="Optional comma-separated tile subset")
    args = ap.parse_args(argv)

    plan_tiles = load_tiles()
    if args.tiles:
        req_tiles = [t.strip() for t in args.tiles.split(",") if t.strip()]
        unknown = sorted(set(req_tiles) - set(plan_tiles))
        if unknown:
            raise SystemExit(f"Tiles outside nationwide plan: {unknown}")
        tiles = req_tiles
    else:
        tiles = plan_tiles

    selected = {v.strip() for v in args.vintages.split(",") if v.strip()}
    src_cfg = json.loads(NATIONWIDE_PLAN.read_text(encoding="utf-8"))["sources"]

    archived = 0
    skipped = 0
    not_at_source = 0
    failed = 0

    for vintage, source_key, sub_dir in VINTAGES:
        if vintage not in selected:
            continue
        url_pattern = src_cfg[source_key]["url_pattern"]
        print(f"=== Vintage {vintage} ({source_key}): {len(tiles)} tiles ===", flush=True)
        for idx, tile in enumerate(tiles, start=1):
            url = url_pattern.format(tile=tile)
            filename = url.rsplit("/", 1)[-1]
            dest = static_download.RAW / "worldcover" / sub_dir / filename
            if dest.exists():
                skipped += 1
                print(f"[{idx}/{len(tiles)}] {vintage} {tile}: EXISTS ({dest.stat().st_size:,} bytes)", flush=True)
                continue
            try:
                rec = static_download.fetch_file(url, source_key, dest)
                status = rec.get("status", "ARCHIVED")
                if status == "ARCHIVED":
                    archived += 1
                else:
                    skipped += 1
                print(
                    f"[{idx}/{len(tiles)}] {vintage} {tile}: {status} "
                    f"({rec['bytes']:,} bytes, sha256={rec['sha256'][:12]})",
                    flush=True,
                )
            except OSError as exc:
                code = getattr(exc, "code", None)
                if code == 404:
                    not_at_source += 1
                    static_download._log(
                        {"source": source_key, "url": url, "status": "NOT_AVAILABLE_AT_SOURCE", "http_status": 404}
                    )
                    print(f"[{idx}/{len(tiles)}] {vintage} {tile}: NOT_AVAILABLE_AT_SOURCE (404)", flush=True)
                else:
                    failed += 1
                    print(f"[{idx}/{len(tiles)}] {vintage} {tile}: ERROR ({exc!r})", flush=True)

    print(
        f"DONE: archived={archived}, skipped_existing={skipped}, not_available_404={not_at_source}, failed={failed}",
        flush=True,
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
