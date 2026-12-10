"""HTTP access to India-WRIS for evapotranspiration (adapted copy of the Level 2 client): one persistent HTTPS connection, pacing, bounded retries, evidence.

- One keep-alive ``http.client.HTTPSConnection`` (connection reuse; reconnects after any error).
- HTTPS only, host allow-list, port 443, redirects never followed (a 3xx is classified REDIRECT).
- Pacing: at least ``1 / requests_per_second`` seconds between request starts.
- Bounded retries for transient outcomes (408/425/429/5xx, network errors, application 429/503, corrupted
  transfers) with exponential backoff + jitter; ``Retry-After`` (seconds or HTTP date) is honoured up to
  ``max_retry_after_sec``.
- Every attempt's exact body is archived (gzip) with a JSON sidecar *before* it is classified, and recorded
  in the checkpoint's request ledger. Nothing is overwritten: each attempt has its own file name.
- Standard library only (urllib/http.client + the OS trust store, as the groundwater transport).
"""
from __future__ import annotations

import email.utils
import errno
import gzip
import hashlib
import http.client
import json
import os
import random
import shutil
import socket
import ssl
import time
import urllib.parse
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import et_contract as rc

SENSITIVE_HEADERS = {"set-cookie", "cookie", "authorization", "proxy-authorization", "x-api-key",
                     "x-auth-token", "www-authenticate"}


def _overload(http_status, api_status, retry_after) -> bool:
    """Overload signs (parallel mode): HTTP 429/5xx, application 429/503, or a Retry-After header. Called only for
    TRANSIENT outcomes, so the documented no-data envelopes (HTTP 500) never count."""
    return (retry_after is not None or (isinstance(http_status, int) and (http_status == 429 or http_status >= 500))
            or api_status in (429, 503, "429", "503"))


class HostNotAllowed(RuntimeError):
    pass


class DiskSpaceLow(RuntimeError):
    pass


class LiveNotPermitted(RuntimeError):
    """Raised before sending: the live gate (approval + groundwater guard) has not opened this transport."""


@dataclass(frozen=True)
class RawResponse:
    http_status: int | None
    headers: list[tuple[str, str]]
    body: bytes | None
    elapsed_ms: int
    error_kind: str | None = None
    error_detail: str | None = None


def build_url(base_url: str, path: str, query: dict[str, str] | None = None) -> str:
    url = base_url.rstrip("/") + urllib.parse.quote(path, safe="/")
    if query:
        url += "?" + urllib.parse.urlencode(query, quote_via=urllib.parse.quote)
    return url


def check_destination(url: str, allowed: set[str]) -> urllib.parse.SplitResult:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https":
        raise HostNotAllowed(f"scheme {parts.scheme!r} refused (HTTPS only)")
    if (parts.hostname or "").lower() not in allowed:
        raise HostNotAllowed(f"host {parts.hostname!r} not allowed")
    if parts.port not in (None, 443) or parts.username or parts.password:
        raise HostNotAllowed("non-default port or credentials in URL refused")
    return parts


class HttpsTransport:
    """A single reusable HTTPS connection. ``send`` never raises for network problems: it reports them."""

    def __init__(self, allowed_hosts: list[str], timeout: float) -> None:
        self.allowed = {h.lower() for h in allowed_hosts}
        self.timeout = timeout
        self.ctx = ssl.create_default_context()
        self.conn: http.client.HTTPSConnection | None = None
        self.host: str | None = None
        self.enabled = False            # opened only by the live gate in the collector

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            finally:
                self.conn = None

    def __call__(self, method: str, url: str, body: bytes | None, headers: dict[str, str]) -> RawResponse:
        if not self.enabled:
            raise LiveNotPermitted("live transport not enabled (approval or groundwater guard)")
        parts = check_destination(url, self.allowed)
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        if self.conn is None or self.host != parts.hostname:
            self.close()
            self.conn = http.client.HTTPSConnection(parts.hostname, 443, timeout=self.timeout, context=self.ctx)
            self.host = parts.hostname
        t0 = time.monotonic()
        try:
            self.conn.request(method, target, body=body, headers=headers)
            resp = self.conn.getresponse()
            data = resp.read()
            hdrs = list(resp.getheaders())
            if (resp.getheader("Connection") or "").lower() == "close":
                self.close()
            return RawResponse(resp.status, hdrs, data, int((time.monotonic() - t0) * 1000))
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            self.close()
            kind = ("TIMEOUT" if isinstance(exc, (socket.timeout, TimeoutError)) else
                    "DNS" if isinstance(exc, socket.gaierror) else
                    "TLS" if isinstance(exc, ssl.SSLError) else
                    "INCOMPLETE_READ" if isinstance(exc, http.client.IncompleteRead) else "CONNECTION")
            return RawResponse(None, [], None, int((time.monotonic() - t0) * 1000), kind, f"{type(exc).__name__}: {exc}")


@dataclass
class CallResult:
    cls: rc.Classified
    raw: RawResponse
    request_id: int
    raw_path: str | None
    body_sha256: str | None
    attempts: int
    url: str


@dataclass
class ClientStats:
    transmitted: int = 0
    last_success_utc: str | None = None
    last_request_utc: str | None = None
    by_outcome: dict = field(default_factory=dict)


def retry_after_seconds(headers: list[tuple[str, str]], now: datetime | None = None) -> float | None:
    for k, v in headers:
        if k.lower() == "retry-after":
            v = v.strip()
            if v.isdigit():
                return float(v)
            try:
                dt = email.utils.parsedate_to_datetime(v)
            except (TypeError, ValueError):
                return None
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return max(0.0, (dt - (now or datetime.now(timezone.utc))).total_seconds())
    return None


class EtClient:
    def __init__(self, cfg, checkpoint, transport: Callable[..., RawResponse], raw_dir: Path, *,
                 run_id: int | None = None, sleeper: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, max_requests: int | None = None,
                 stop_check: Callable[[], bool] | None = None, shared_pacer=None) -> None:
        self.cfg, self.cp, self.transport, self.raw_dir = cfg, checkpoint, transport, Path(raw_dir)
        self.run_id, self.sleep, self.clock = run_id, sleeper, clock
        net = cfg.network
        self.min_interval = 1.0 / float(net["requests_per_second"])
        self.max_attempts = int(net["max_attempts_per_request"])
        self.backoff_base, self.backoff_max = float(net["backoff_base_sec"]), float(net["backoff_max_sec"])
        self.max_retry_after, self.jitter = float(net["max_retry_after_sec"]), float(net["jitter_ratio"])
        self.timeout = float(net["request_timeout_sec"])
        self.min_free = float(cfg.storage.get("min_free_gib", 3.0)) * 1024 ** 3
        self.headers = {"Accept": "application/json", "User-Agent": net["user_agent"]}
        self.allowed = {h.lower() for h in cfg.source["allowed_hosts"]}
        self.max_requests = max_requests
        self.stop_check = stop_check or (lambda: False)
        self.stats = ClientStats()
        self._last_start: float | None = None
        # Parallel mode only (collection_parallel.shared_pacer): one India-WRIS budget shared with the other new
        # collector, plus a source-wide overload cool-down. None = unchanged sequential behaviour.
        self.shared_pacer = shared_pacer

    class BudgetReached(RuntimeError):
        pass

    def _pace(self) -> None:
        if self._last_start is not None:
            wait = self.min_interval - (self.clock() - self._last_start)
            if wait > 0:
                self.sleep(wait)
        if self.shared_pacer is not None:
            self.shared_pacer.acquire()
        self._last_start = self.clock()

    def _check_disk(self) -> None:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(self.raw_dir).free
        if free < self.min_free:
            raise DiskSpaceLow(f"only {free / 1024 ** 3:.2f} GiB free at {self.raw_dir}; "
                               f"{self.min_free / 1024 ** 3:.1f} GiB reserve required")

    def _archive(self, rel_dir: str, stem: str, body: bytes | None, meta: dict) -> tuple[str | None, str | None]:
        """Write body.gz + meta.json atomically (temp file, fsync, rename). Returns (relative path, sha256)."""
        self._check_disk()
        d = self.raw_dir / rel_dir
        d.mkdir(parents=True, exist_ok=True)
        sha = hashlib.sha256(body).hexdigest() if body is not None else None
        meta = dict(meta, body_sha256=sha, body_bytes=None if body is None else len(body))
        paths = []
        try:
            if body is not None:
                paths.append((d / f"{stem}.json.gz", gzip.compress(body, compresslevel=6, mtime=0)))
            paths.append((d / f"{stem}.meta.json", json.dumps(meta, indent=1, sort_keys=True,
                                                               ensure_ascii=False).encode("utf-8")))
            for p, data in paths:
                tmp = p.with_name(p.name + ".part")
                with open(tmp, "wb") as fh:
                    fh.write(data)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, p)
        except OSError as exc:
            if exc.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)) or getattr(exc, "winerror", None) in (39, 112):
                raise DiskSpaceLow(f"disk full while archiving {d}: {exc}") from exc
            raise
        rel = (d / f"{stem}.json.gz").relative_to(self.raw_dir).as_posix() if body is not None else None
        return rel, sha

    def call(self, *, kind: str, path: str, rel_dir: str, query: dict | None = None, json_body: dict | None = None,
             task_id: str | None = None, window_id: str | None = None, page: int | None = None) -> CallResult:
        """One logical request with bounded retries. Returns the last attempt's classification."""
        url = build_url(self.cfg.source["base_url"], path, query)
        check_destination(url, self.allowed)
        body = None if json_body is None else json.dumps(json_body, separators=(",", ":")).encode("utf-8")
        headers = dict(self.headers)
        if body is not None:
            headers["Content-Type"] = "application/json"
        attempt = 0
        while True:
            if self.max_requests is not None and self.stats.transmitted >= self.max_requests:
                raise EtClient.BudgetReached(f"--max-requests {self.max_requests} reached")
            attempt += 1
            self._check_disk()
            self._pace()
            requested = datetime.now(timezone.utc)
            self.stats.transmitted += 1
            self.stats.last_request_utc = requested.isoformat(timespec="seconds")
            raw = self.transport("POST", url, body, headers)
            cls = rc.classify(raw.http_status, raw.body,
                              None if raw.error_kind is None else f"{raw.error_kind}: {raw.error_detail}")
            stem = f"{'p%04d_' % page if page is not None else ''}{requested.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:10]}"
            meta = {"archive_format": "aquaviz-et-raw-1", "kind": kind, "task_id": task_id,
                    "window_id": window_id, "page": page, "attempt": attempt,
                    "request": {"method": "POST", "url": url, "query": query or {}, "json_body": json_body,
                                "headers": headers},
                    "requested_utc": requested.isoformat(), "http_status": raw.http_status,
                    "response_headers": [(k, "[REDACTED]" if k.lower() in SENSITIVE_HEADERS else v)
                                         for k, v in raw.headers],
                    "elapsed_ms": raw.elapsed_ms, "error_kind": raw.error_kind, "error_detail": raw.error_detail,
                    "classification": cls.kind}
            rel, sha = self._archive(rel_dir, stem, raw.body, meta)
            rid = self.cp.record_request(
                run_id=self.run_id, kind=kind, task_id=task_id, window_id=window_id, page=page, attempt=attempt,
                method="POST", url=url, json_body=None if json_body is None else json.dumps(json_body, sort_keys=True),
                http_status=raw.http_status, outcome=cls.kind, api_status=cls.api_status_code,
                api_message=cls.api_message, detail=cls.detail, elapsed_ms=raw.elapsed_ms, body_sha256=sha,
                body_bytes=None if raw.body is None else len(raw.body), raw_path=rel,
                requested_utc=requested.isoformat(timespec="seconds"))
            self.stats.by_outcome[cls.kind] = self.stats.by_outcome.get(cls.kind, 0) + 1
            if cls.kind in (rc.OK, *rc.NO_DATA_KINDS):
                self.stats.last_success_utc = requested.isoformat(timespec="seconds")
            if self.shared_pacer is not None:
                ra_seen = retry_after_seconds(raw.headers)
                if cls.kind == rc.TRANSIENT and _overload(raw.http_status, cls.api_status_code, ra_seen):
                    self.shared_pacer.report_overload(f"{kind} HTTP {raw.http_status} api {cls.api_status_code}: "
                                                      f"{cls.detail}"[:200], ra_seen)
                elif cls.kind in (rc.OK, *rc.NO_DATA_KINDS):
                    self.shared_pacer.report_ok()
            if not rc.is_retryable(cls) or attempt >= self.max_attempts or self.stop_check():
                return CallResult(cls, raw, rid, rel, sha, attempt, url)
            wait = min(self.backoff_max, self.backoff_base * 2 ** (attempt - 1))
            wait *= 1 + random.uniform(-self.jitter, self.jitter)
            ra = retry_after_seconds(raw.headers)
            if ra is not None:
                wait = max(wait, min(ra, self.max_retry_after))
            self.sleep(max(0.0, wait))
