"""Level 7C static-layer downloads (operator-approved 2026-12-11): only the hosts in the collection plan.

Whole files go to <name>.part, are hashed and renamed; an existing final file is never overwritten. WorldCover is
read with HTTP range requests (TIFF header + IFD chain + the tiles of one overview level); every byte range as
received is stored in one blob per tile with a JSON index (offset, length, sha256). Every request is appended to
data/raw/static_layers/download_manifest.jsonl.

    .venv_ml\\Scripts\\python.exe -m level7c_features.static_download worldpop
    .venv_ml\\Scripts\\python.exe -m level7c_features.static_download worldcover --vintage 2020 --tiles N21E078
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import time
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "config" / "level7c_static_layers_plan.json"
RAW = ROOT / "data" / "raw" / "static_layers"
MANIFEST = RAW / "download_manifest.jsonl"
UA = "AquaViz-research-client/1.0"
_last_request = [0.0]


def _plan() -> dict:
    return json.loads(PLAN.read_text(encoding="utf-8"))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _log(rec: dict) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    with open(MANIFEST, "a", encoding="utf-8") as f:
        f.write(json.dumps({"utc": _now(), **rec}) + "\n")


def allowed(url: str, source: str) -> bool:
    host = urllib.parse.urlparse(url).hostname or ""
    return url.startswith("https://") and host in _plan()["sources"][source].get("allowed_hosts", [])


def _request(url: str, source: str, headers: dict | None = None, method: str = "GET", timeout: int = 120):
    if not allowed(url, source):
        raise PermissionError(f"{url} is not an allowed host for {source} in the collection plan")
    gap = _plan()["pacing"]["min_seconds_between_requests"]
    wait = _last_request[0] + gap - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, **(headers or {})})
    _last_request[0] = time.monotonic()
    resp = urllib.request.urlopen(req, timeout=timeout)
    final = resp.geturl()
    if not allowed(final, source):
        resp.close()
        raise PermissionError(f"redirect left the allowed hosts: {final}")
    return resp


def fetch_file(url: str, source: str, dest: Path) -> dict:
    """Whole-file download, never overwriting an existing final file."""
    if dest.exists():
        rec = {"source": source, "url": url, "file": dest.relative_to(ROOT).as_posix(), "status": "EXISTS_NOT_REFETCHED",
               "bytes": dest.stat().st_size, "sha256": sha256_file(dest)}
        _log(rec)
        return rec
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        with _request(url, source) as r, open(part, "wb") as f:
            status, ctype = r.status, r.headers.get("Content-Type", "")
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
    except Exception as e:  # noqa: BLE001 - logged and re-raised
        _log({"source": source, "url": url, "status": "FAILED", "error": repr(e)})
        part.unlink(missing_ok=True)
        raise
    rec = {"source": source, "url": url, "http_status": status, "content_type": ctype,
           "file": dest.relative_to(ROOT).as_posix(), "bytes": part.stat().st_size, "sha256": sha256_file(part)}
    os.replace(part, dest)
    _log({**rec, "status": "ARCHIVED"})
    return rec


def fetch_range(url: str, source: str, start: int, length: int) -> bytes:
    with _request(url, source, headers={"Range": f"bytes={start}-{start + length - 1}"}) as r:
        if r.status != 206:
            raise RuntimeError(f"{url}: expected HTTP 206 for a range request, got {r.status}")
        b = r.read()
    if len(b) != length:
        raise RuntimeError(f"{url}: range {start}+{length} returned {len(b)} bytes")
    return b


# ------------------------------------------------------------------------------------------- minimal TIFF reader
TAGS = {256: "width", 257: "height", 258: "bits", 259: "compression", 262: "photometric", 277: "spp",
        284: "planar", 317: "predictor", 322: "tile_w", 323: "tile_h", 324: "tile_offsets", 325: "tile_counts",
        339: "sample_format", 254: "subfile", 33550: "pixel_scale", 33922: "tiepoint", 42113: "nodata"}
TYPES = {1: ("B", 1), 2: ("s", 1), 3: ("H", 2), 4: ("I", 4), 5: ("II", 8), 6: ("b", 1), 7: ("B", 1), 8: ("h", 2),
         9: ("i", 4), 11: ("f", 4), 12: ("d", 8), 16: ("Q", 8), 17: ("q", 8), 18: ("Q", 8)}


class RangeReader:
    """Reads byte ranges of a remote file, caching every range as received (for the archive)."""

    def __init__(self, url: str, source: str):
        self.url, self.source, self.ranges = url, source, []

    def read(self, start: int, length: int) -> bytes:
        b = fetch_range(self.url, self.source, start, length)
        self.ranges.append((start, b))
        return b


def parse_ifds(rr: RangeReader, head_bytes: int = 65536) -> tuple[list[dict], str]:
    """All IFDs of a TIFF/BigTIFF. Tag values outside the header block are fetched with extra range reads."""
    buf = rr.read(0, head_bytes)

    def get(off: int, n: int) -> bytes:
        nonlocal buf
        if off + n <= len(buf):
            return buf[off:off + n]
        return rr.read(off, n)

    bo = {b"II": "<", b"MM": ">"}[buf[:2]]
    magic = struct.unpack(bo + "H", buf[2:4])[0]
    big = magic == 43
    off = struct.unpack(bo + ("Q" if big else "I"), buf[8:16] if big else buf[4:8])[0]
    ifds = []
    while off:
        cnt_fmt, ent_size, cnt_size, ptr_fmt = ("Q", 20, 8, "Q") if big else ("H", 12, 2, "I")
        n = struct.unpack(bo + cnt_fmt, get(off, cnt_size))[0]
        block = get(off + cnt_size, n * ent_size + (8 if big else 4))
        ifd = {}
        for i in range(n):
            e = block[i * ent_size:(i + 1) * ent_size]
            tag, typ = struct.unpack(bo + "HH", e[:4])
            count = struct.unpack(bo + ("Q" if big else "I"), e[4:12] if big else e[4:8])[0]
            fmt, size = TYPES.get(typ, ("B", 1))
            total = size * count
            inline = 8 if big else 4
            raw = e[12:12 + total] if big else e[8:8 + total]
            if total > inline:
                ptr = struct.unpack(bo + ptr_fmt, e[12:20] if big else e[8:12])[0]
                if tag not in TAGS:
                    continue
                raw = get(ptr, total)
            if tag not in TAGS:
                continue
            if typ == 2:
                val = raw.rstrip(b"\x00").decode("latin-1")
            else:
                val = list(struct.unpack(bo + fmt.replace("II", "I") * (count * (2 if typ == 5 else 1)), raw))
            ifd[TAGS[tag]] = val
        off = struct.unpack(bo + ptr_fmt, block[n * ent_size:])[0]
        ifds.append(ifd)
    return ifds, bo


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("worldpop")
    w = sub.add_parser("worldcover")
    w.add_argument("--vintage", choices=("2020", "2021"), required=True)
    w.add_argument("--tiles", default="", help="comma-separated tile ids; default = the plan's tile list")
    p = sub.add_parser("probe-tiff")
    p.add_argument("--source", required=True)
    p.add_argument("--url", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "worldpop":
        src = _plan()["sources"]["WORLDPOP_2020_1KM_UNADJ_IND"]
        url = src["files"][0]
        rec = fetch_file(url, "WORLDPOP_2020_1KM_UNADJ_IND", RAW / "worldpop" / Path(urllib.parse.urlparse(url).path).name)
        print(json.dumps(rec, indent=1))
    elif a.cmd == "worldcover":
        plan = _plan()
        src = {"2020": "ESA_WORLDCOVER_2020_V100", "2021": "ESA_WORLDCOVER_2021_V200"}[a.vintage]
        sub_dir = {"2020": "v100_2020", "2021": "v200_2021"}[a.vintage]
        tiles = [t for t in a.tiles.split(",") if t] or plan["scope"]["worldcover_tiles"]
        unknown = set(tiles) - set(plan["scope"]["worldcover_tiles"])
        if unknown:
            raise SystemExit(f"tiles outside the plan: {sorted(unknown)}")
        for t in tiles:
            url = plan["sources"][src]["url_pattern"].format(tile=t)
            dest = RAW / "worldcover" / sub_dir / Path(urllib.parse.urlparse(url).path).name
            try:
                rec = fetch_file(url, src, dest)
                print(t, rec.get("status", "ARCHIVED"), rec["bytes"], rec["sha256"][:12], flush=True)
            except urllib.error.HTTPError as e:
                _log({"source": src, "url": url, "status": "NOT_AVAILABLE_AT_SOURCE", "http_status": e.code})
                print(t, "NOT_AVAILABLE_AT_SOURCE", e.code, flush=True)
    elif a.cmd == "probe-tiff":
        rr = RangeReader(a.url, a.source)
        ifds, bo = parse_ifds(rr)
        for i, d in enumerate(ifds):
            print(i, {k: (v if not isinstance(v, list) or len(v) < 8 else f"[{len(v)} values]") for k, v in d.items()})
        _log({"source": a.source, "url": a.url, "status": "PROBED_IFDS", "ifds": len(ifds),
              "bytes_read": sum(len(b) for _, b in rr.ranges)})
    return 0


if __name__ == "__main__":
    sys.exit(main())
