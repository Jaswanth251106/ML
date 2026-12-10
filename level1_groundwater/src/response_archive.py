"""Immutable raw-response archive: the exact response bytes plus a metadata sidecar per attempt.

Every HTTP attempt (data and discovery, success or failure) gets ``<uid>.meta.json``; attempts that
returned a body also get ``<uid>.body`` holding the bytes exactly as received. Files are written to a
temporary name, flushed to disk and hard-linked into place, so an existing file is never overwritten
and a crash never leaves a half-written archive file under its final name.

Replaces the legacy ``raw_writer`` (M1 component C07), which stored re-serialised JSON, kept no
headers and wrote with ``overwrite_existing=True``.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .transport import RawResponse, Request, redact_headers


class ArchiveWriteError(OSError):
    """The archive could not be written (disk full, permissions, existing file).

    ``partial`` describes a body file that was already written when a later write (the metadata
    sidecar) failed, so the attempt ledger can still reference and checksum it.
    """

    partial: dict | None = None


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_immutable(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` atomically; refuse if ``path`` already exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise ArchiveWriteError(errno_exists(), f"immutable archive file already exists: {path}")
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, path)          # fails if path exists: never overwrites
        except FileExistsError as exc:
            raise ArchiveWriteError(errno_exists(), f"immutable archive file already exists: {path}") from exc
    except OSError as exc:
        if isinstance(exc, ArchiveWriteError):
            raise
        raise ArchiveWriteError(getattr(exc, "errno", None) or 0, f"cannot write {path}: {exc}") from exc
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def errno_exists() -> int:
    import errno
    return errno.EEXIST


@dataclass(frozen=True)
class ArchivedAttempt:
    uid: str
    meta_path: Path           # absolute
    meta_rel: str             # relative to the archive root (posix)
    meta_sha256: str
    body_path: Path | None
    body_rel: str | None
    body_sha256: str | None
    body_bytes: int | None
    requested_utc: str


class ResponseArchive:
    def __init__(self, root: Path, source_name: str, dataset_code: str, code_version: str) -> None:
        self.root = Path(root)
        self.source_name = source_name
        self.dataset_code = dataset_code
        self.code_version = code_version

    def _dir(self, kind: str, window_id: str | None) -> Path:
        return self.root / "responses" / kind / (window_id or "_none")

    def paths_for(self, kind: str, window_id: str | None, uid: str) -> tuple[Path, Path]:
        """(body path, metadata path) where ``store`` puts attempt ``uid``."""
        d = self._dir(kind, window_id)
        return d / f"{uid}.body", d / f"{uid}.meta.json"

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    @staticmethod
    def new_uid(now: datetime | None = None) -> str:
        return (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%S") + "_" + uuid.uuid4().hex[:12]

    def store(self, *, kind: str, window_id: str | None, page: int | None, request: Request,
              response: RawResponse, requested_utc: str, uid: str | None = None,
              received_utc: str | None = None) -> ArchivedAttempt:
        """Archive one attempt. ``uid`` is the attempt reserved in the ledger before sending (M2 correction)."""
        uid = uid or self.new_uid()
        d = self._dir(kind, window_id)
        body_path = body_rel = body_sha = None
        body_len = None
        if response.body is not None:
            body_path = d / f"{uid}.body"
            write_immutable(body_path, response.body)
            body_sha, body_len = sha256_bytes(response.body), len(response.body)
            body_rel = body_path.relative_to(self.root).as_posix()
        meta = {
            # -2 adds received_utc and the ledger-reserved attempt uid; -1 sidecars stay valid as they are
            "archive_format": "aquaviz-gw-raw-2",
            "received_utc": received_utc,
            "source": self.source_name,
            "dataset_code": self.dataset_code,
            "attempt_uid": uid,
            "kind": kind,
            "window_id": window_id,
            "page": page,
            "request": {"method": request.method, "url": request.url, "query": request.query,
                        "json_body": request.json_body,
                        "headers": dict(redact_headers(list(request.headers.items())))},
            "requested_utc": requested_utc,
            "elapsed_ms": response.elapsed_ms,
            "http_status": response.http_status,
            "response_headers": redact_headers(response.headers),
            "final_url": response.final_url,
            "error_kind": response.error_kind,
            "error_detail": response.error_detail,
            "body_file": body_rel,
            "body_sha256": body_sha,
            "body_bytes": body_len,
            "collector_version": self.code_version,
        }
        meta_bytes = (json.dumps(meta, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
        meta_path = d / f"{uid}.meta.json"
        try:
            write_immutable(meta_path, meta_bytes)
        except ArchiveWriteError as exc:
            if body_rel is not None:
                exc.partial = {"body_rel": body_rel, "body_sha256": body_sha, "body_bytes": body_len}
            raise
        return ArchivedAttempt(uid, meta_path, meta_path.relative_to(self.root).as_posix(), sha256_bytes(meta_bytes),
                               body_path, body_rel, body_sha, body_len, requested_utc)

    def resolve(self, rel: str) -> Path:
        return self.root / Path(rel)

    def verify(self, rel: str | None, expected_sha256: str | None) -> str:
        """'OK', 'MISSING' or 'CHECKSUM_MISMATCH' for one archived file."""
        if rel is None:
            return "OK" if expected_sha256 is None else "MISSING"
        p = self.resolve(rel)
        if not p.is_file():
            return "MISSING"
        return "OK" if sha256_file(p) == expected_sha256 else "CHECKSUM_MISMATCH"

    def read_body(self, rel: str) -> bytes:
        return self.resolve(rel).read_bytes()

    def all_files(self) -> list[Path]:
        base = self.root / "responses"
        return sorted(p for p in base.rglob("*") if p.is_file() and not p.name.endswith(".tmp")) if base.exists() else []
