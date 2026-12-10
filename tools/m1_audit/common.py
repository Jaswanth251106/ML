"""Shared helpers for the M1 audit: paths, hashing, parsing and safe output (stdlib only)."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Iterable, Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config" / "m1_legacy_sources.json"
OUTPUT_DIR = PROJECT_ROOT / "data" / "audit" / "m1"
WORK_DIR = OUTPUT_DIR / "work"
TEMP_DIR = PROJECT_ROOT / "logs" / "m1_tmp"
START_2020 = "2020-01-01"
CHUNK = 4 * 1024 * 1024


class UnsafeWriteError(RuntimeError):
    """Raised when an output path is outside the project or inside a legacy root."""


def load_config(path: Path = CONFIG_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def legacy_roots(cfg: dict) -> dict[str, Path]:
    return {r["id"]: Path(r["path"]) for r in cfg["roots"]}


def _norm(p: Path) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def is_within(child: Path, parent: Path) -> bool:
    c, p = _norm(child), _norm(parent)
    return c == p or c.startswith(p.rstrip("\\/") + os.sep)


def ensure_output_path(path: Path, legacy: Iterable[Path] = (), root: Path = PROJECT_ROOT) -> Path:
    """Return ``path`` if it is a safe output location, else raise UnsafeWriteError."""
    path = Path(path)
    if not is_within(path, root):
        raise UnsafeWriteError(f"refusing to write outside the project root: {path}")
    for old in legacy:
        if is_within(path, old):
            raise UnsafeWriteError(f"refusing to write inside legacy root {old}: {path}")
    return path


# ----------------------------------------------------------------------------- hashing
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def tree_digest(entries: Iterable[tuple[str, str]]) -> str:
    """Order-independent digest of (relative path, sha256) pairs."""
    h = hashlib.sha256()
    for rel, sha in sorted(entries):
        h.update(f"{rel}\t{sha}\n".encode("utf-8"))
    return h.hexdigest()


def fp64(text: str) -> int:
    """64-bit fingerprint used for duplicate / overlap keys (not a security hash)."""
    return int.from_bytes(hashlib.blake2b(text.encode("utf-8", "surrogatepass"), digest_size=8).digest(), "big")


# ----------------------------------------------------------------------------- parsing
def parse_date(raw) -> str | None:
    """Return ISO 'YYYY-MM-DD' for 'dd-mm-YYYY HH:MM', 'YYYY-mm-ddTHH:MM:SS' or 'YYYY-mm-dd'."""
    if raw is None:
        return None
    s = str(raw).strip()
    if len(s) >= 10:
        if s[2] == "-" and s[5] == "-" and s[6:10].isdigit() and s[0:2].isdigit() and s[3:5].isdigit():
            return f"{s[6:10]}-{s[3:5]}-{s[0:2]}"
        if s[4] == "-" and s[7] == "-" and s[0:4].isdigit() and s[5:7].isdigit() and s[8:10].isdigit():
            return s[:10]
    if len(s) == 8 and s.isdigit():  # YYYYMMDD
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return None


def classify_value(raw) -> tuple[float | None, str]:
    """(value, reason). reason is 'finite', 'missing', 'non_numeric' or 'non_finite'."""
    if raw is None:
        return None, "missing"
    if isinstance(raw, bool):
        return None, "non_numeric"
    if isinstance(raw, (int, float)):
        v = float(raw)
        return (v, "finite") if math.isfinite(v) else (None, "non_finite")
    s = str(raw).strip()
    if s in ("", "-", "--", "NA", "N/A", "null", "None"):
        return None, "missing"
    try:
        v = float(s)
    except ValueError:
        return None, "non_numeric"
    return (v, "finite") if math.isfinite(v) else (None, "non_finite")


def coord_status(lat, lon) -> str:
    """'ok', 'missing', 'zero' or 'out_of_india_bbox'."""
    a, ra = classify_value(lat)
    b, rb = classify_value(lon)
    if ra != "finite" or rb != "finite":
        return "missing"
    if a == 0 and b == 0:
        return "zero"
    if not (6.0 <= a <= 37.5 and 68.0 <= b <= 97.5):
        return "out_of_india_bbox"
    return "ok"


def norm_name(s) -> str:
    """Normalisation used ONLY for reporting candidate matches, never for merging."""
    return " ".join("".join(ch if ch.isalnum() else " " for ch in str(s or "").upper()).split())


# ----------------------------------------------------------------------------- outputs
def write_csv(path: Path, columns: list[str], rows: Iterable[dict], legacy: Iterable[Path] = ()) -> int:
    ensure_output_path(path, legacy)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    n = 0
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="raise")
        w.writeheader()
        for row in rows:
            w.writerow({c: _cell(row.get(c)) for c in columns})
            n += 1
    os.replace(tmp, path)
    return n


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple, set)):
        return ";".join(str(x) for x in v)
    if isinstance(v, dict):
        return json.dumps(v, sort_keys=True, ensure_ascii=False)
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    return v


def write_json(path: Path, obj, legacy: Iterable[Path] = ()) -> None:
    ensure_output_path(path, legacy)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, path)


def read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


# ----------------------------------------------------------------------------- sqlite
class SqliteCopy:
    """Open a legacy SQLite database through a temporary copy.

    The original is never opened by sqlite3 (opening can create -wal/-shm/-journal
    files next to it). Its SHA-256 is recorded before and after copying.
    """

    def __init__(self, source: Path, temp_root: Path = TEMP_DIR):
        self.source = Path(source)
        self.temp_root = ensure_output_path(temp_root)
        self.dir: Path | None = None
        self.con: sqlite3.Connection | None = None
        self.sha_before = self.sha_after = None
        self.sidecars: list[str] = []

    def __enter__(self) -> "SqliteCopy":
        self.temp_root.mkdir(parents=True, exist_ok=True)
        self.dir = self.temp_root / f"db_{os.getpid()}_{fp64(str(self.source)):016x}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.sha_before = sha256_file(self.source)
        shutil.copy2(self.source, self.dir / self.source.name)
        for suffix in ("-wal", "-shm", "-journal"):
            side = Path(str(self.source) + suffix)
            if side.exists():
                self.sidecars.append(side.name)
                shutil.copy2(side, self.dir / side.name)
        self.sha_after = sha256_file(self.source)
        uri = f"file:{(self.dir / self.source.name).as_posix()}?mode=ro"
        self.con = sqlite3.connect(uri, uri=True)
        return self

    def __exit__(self, *exc) -> None:
        if self.con is not None:
            self.con.close()
        if self.dir is not None:
            shutil.rmtree(self.dir, ignore_errors=True)

    @property
    def unchanged(self) -> bool:
        return self.sha_before == self.sha_after


def iter_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            yield Path(dirpath) / name
