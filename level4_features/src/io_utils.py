"""Shared I/O for M8: atomic writes, hashing, table output (Parquet via pyarrow, else gzip CSV), partition readers.

All inputs are opened read-only. Outputs are written to a temporary name and renamed into place, so an
interrupted build never leaves a half-written file under a final name.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
from typing import Iterable, Iterator

try:                                                   # available in the isolated .venv_geo only
    import pyarrow as pa
    import pyarrow.parquet as pq
    HAVE_PARQUET = True
except ImportError:                                    # pragma: no cover - documented fallback
    HAVE_PARQUET = False


def sha256_file(p: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for b in iter(lambda: fh.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def write_json(path: Path, obj) -> None:
    atomic_write_text(path, json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=False, default=str) + "\n")


def write_csv(path: Path, rows: list[dict], cols: list[str] | None = None) -> None:
    cols = cols or (list(dict.fromkeys(k for r in rows for k in r)) if rows else ["no_rows"])
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
    atomic_write_text(path, buf.getvalue())


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _arrow_type(values: list):
    kinds = {type(v) for v in values if v is not None}
    if kinds <= {bool}:
        return pa.bool_()
    if kinds <= {int}:
        return pa.int64()
    if kinds <= {int, float}:
        return pa.float64()
    return pa.string()


def write_table(path: Path, rows: list[dict], cols: list[str], meta: dict) -> Path:
    """Parquet (with the metadata dict stored in the file) or, without pyarrow, gzip CSV plus a .meta.json.
    Columns are typed from the values: numbers stay numeric, missing values stay null (never zero)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if HAVE_PARQUET:
        arrays, fields = [], []
        for c in cols:
            vals = [r.get(c) for r in rows]
            t = _arrow_type(vals)
            if t == pa.string():
                vals = [None if v is None else str(v) for v in vals]
            elif t == pa.float64():
                vals = [None if v is None else float(v) for v in vals]
            arrays.append(pa.array(vals, type=t))
            fields.append(pa.field(c, t))
        schema = pa.schema(fields, metadata={b"aquaviz_m8": json.dumps(meta, default=str).encode()})
        table = pa.Table.from_arrays(arrays, schema=schema)
        tmp = path.with_name(path.name + ".part")
        pq.write_table(table, tmp, compression="zstd")
        os.replace(tmp, path)
        return path
    alt = path.with_suffix(".csv.gz")
    tmp = alt.with_name(alt.name + ".part")
    with gzip.open(tmp, "wt", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
    os.replace(tmp, alt)
    write_json(alt.with_name(alt.name + ".meta.json"), meta)
    return alt


def read_table(path: Path) -> list[dict]:
    if path.suffix == ".parquet":
        return pq.read_table(path).to_pylist()
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def table_meta(path: Path) -> dict:
    if path.suffix == ".parquet":
        md = pq.read_schema(path).metadata or {}
        return json.loads(md.get(b"aquaviz_m8", b"{}"))
    return json.loads(path.with_name(path.name + ".meta.json").read_text(encoding="utf-8"))


def iter_csv_rows(path: Path) -> Iterator[dict]:
    """Stream a (possibly large) CSV partition row by row."""
    with path.open(encoding="utf-8", newline="") as fh:
        yield from csv.DictReader(fh)


def iter_jsonl_gz(path: Path) -> Iterator[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def partition_files(root: Path, pattern: str) -> list[tuple[str, str, Path]]:
    """[(state slug, year, file)] for root/state=<S>/year=<Y>/<pattern>, sorted (deterministic)."""
    out = []
    if not root.is_dir():
        return out
    for p in sorted(root.glob(f"state=*/year=*/{pattern}")):
        out.append((p.parent.parent.name.split("=", 1)[1], p.parent.name.split("=", 1)[1], p))
    return out


def slug(s: str) -> str:
    import re
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")


def chunked(it: Iterable, n: int):
    buf = []
    for x in it:
        buf.append(x)
        if len(buf) >= n:
            yield buf
            buf = []
    if buf:
        yield buf
