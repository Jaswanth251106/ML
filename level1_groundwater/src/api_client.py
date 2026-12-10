"""India-WRIS client: every attempt is reserved in the ledger, rate-limited, archived and recorded.

Order for each HTTP attempt (M2 correction, Codex defect 1, durable request-budget accounting):

1. retry-deadline gate (persisted, source-wide), circuit breaker, rate limit;
2. destination check (HTTPS, allow-listed host, default port), so a refused URL charges nothing;
3. **reservation**: one committed SQLite transaction counts the ledger, refuses if the budget is
   reached, and inserts the attempt as RESERVED with a fresh attempt UID;
4. only then: send (the transport never follows redirects);
5. a retryable response (429/503, other transient, corrupted body): its server retry deadline
   (``Retry-After``) is committed in its own transaction **before** archival;
6. archive the exact bytes under the reserved UID;
7. **finalize**: one transaction records the outcome and any error rows.

A request is therefore never sent before it is durably charged. A crash at any later point
leaves the attempt RESERVED. The next writer start resolves it (``recovery.recover_ledger``)
from the archived sidecar, or marks it UNCERTAIN. Either way it stays charged: uncertain
requests are never refunded.

Retry deadlines: a server delay is committed as soon as the response is classified, so a crash
while archiving or finalizing cannot lose it. If that commit fails, the response is still archived
and recovery re-applies the deadline from the archived headers. If the process dies before the
response is classified, nothing about the server's delay is known: the attempt becomes UNCERTAIN
and the conservative ``network.uncertain_attempt_cooldown_sec`` applies. Every later attempt, in
this or any later invocation, checks the deadline first:
- a short remaining wait (at most ``network.max_inline_retry_wait_sec``) is slept;
- a longer one raises ``RetryDeferred`` without sending;
- a deadline that cannot be represented blocks the source until an operator clears it
  (``RetryBlocked``).
The deadline is source-wide on purpose, because a 429/503 limits the client, not one window.
"""
from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from . import CODE_VERSION, PARSER_VERSION
from . import api_contract as ac
from .checkpoint import BudgetLimitReached, Checkpoint, CheckpointError
from .response_archive import ArchivedAttempt, ArchiveWriteError, ResponseArchive
from .retry_policy import (INVALID, UNREPRESENTABLE, VALID, CircuitBreaker, CircuitOpenError, RateLimiter,
                           RetryConfig, compute_backoff_delay, format_deadline, interpret_retry_after,
                           parse_deadline, retry_after_from_headers)
from .retry_policy import utc_now as default_utc_clock
from .transport import HostNotAllowed, RawResponse, Request, build_url, check_destination, redact_headers

log = logging.getLogger("groundwater")

RETRY_NOT_BEFORE_KEY = "retry_not_before_utc"
RETRY_NOT_BEFORE_REASON_KEY = "retry_not_before_reason"
RETRY_OPERATOR_REVIEW_KEY = "retry_operator_review"            # set: no request until an operator clears it
RETRY_BLOCK_CLEARED_THROUGH_KEY = "retry_block_cleared_through_attempt_id"
DEFAULT_MAX_INLINE_RETRY_WAIT_SEC = 120.0
DEFAULT_UNCERTAIN_COOLDOWN_SEC = 900.0
OPERATOR_REVIEW = "OPERATOR_REVIEW"


class BudgetExhausted(RuntimeError):
    """The request budget (profile total or this invocation) is used up."""


class FatalLocalError(RuntimeError):
    """Disk or checkpoint write failed: stop the run, nothing is marked complete."""


class RetryDeferred(RuntimeError):
    """A server-requested retry deadline has not passed; nothing was sent. Stop and resume later."""

    def __init__(self, not_before_utc: str, reason: str) -> None:
        super().__init__(f"retry deferred until {not_before_utc} ({reason})")
        self.not_before_utc = not_before_utc
        self.reason = reason


class RetryBlocked(RetryDeferred):
    """The source is blocked for operator review (e.g. an unrepresentable Retry-After). Nothing is sent."""

    def __init__(self, reason: str) -> None:
        RuntimeError.__init__(self, f"requests blocked for operator review: {reason}")
        self.not_before_utc = OPERATOR_REVIEW
        self.reason = reason


@dataclass
class AttemptResult:
    cls: ac.Classified
    archived: ArchivedAttempt | None
    response: RawResponse
    attempts_made: int
    deferred: bool = False                 # retries stopped early to honour a long delay
    retry_not_before: str | None = None    # persisted deadline (UTC) in force after this result, if any
    attempt_uid: str | None = None


def stamp(dt: datetime) -> str:
    return format_deadline(dt)


def deadline_in_tx(cp: Checkpoint, c: sqlite3.Connection, not_before: datetime, reason: str, run_id: int | None,
                   window_id: str | None, page: int | None, attempt_uid: str | None) -> str:
    """Store the source-wide deadline inside transaction ``c``, keeping a later existing one."""
    row = c.execute("SELECT value FROM meta WHERE key=?", (RETRY_NOT_BEFORE_KEY,)).fetchone()
    if row is not None:
        try:
            existing = parse_deadline(row[0])
        except ValueError:
            existing = None
        if existing is not None and existing >= not_before:
            cp.record_error(c, run_id, window_id, attempt_uid, page, "RETRY_DEADLINE",
                            f"{reason}; existing later deadline {row[0]} kept", True)
            return row[0]
    value = stamp(not_before)
    c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (RETRY_NOT_BEFORE_KEY, value))
    c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (RETRY_NOT_BEFORE_REASON_KEY, reason))
    cp.record_error(c, run_id, window_id, attempt_uid, page, "RETRY_DEADLINE", f"{reason}; no request before {value}",
                    True)
    return value


def block_in_tx(cp: Checkpoint, c: sqlite3.Connection, reason: str, run_id: int | None, window_id: str | None,
                page: int | None, attempt_uid: str | None) -> None:
    c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (RETRY_OPERATOR_REVIEW_KEY, reason))
    cp.record_error(c, run_id, window_id, attempt_uid, page, "RETRY_OPERATOR_REVIEW", reason, False)


def apply_retry_after(cp: Checkpoint, c: sqlite3.Connection, headers: list, http_status: int | None, received: datetime,
                      run_id: int | None, window_id: str | None, page: int | None, attempt_uid: str | None) -> str | None:
    """Persist what a retryable response's Retry-After demands; returns the deadline stamp if one was set."""
    header = retry_after_from_headers(headers)
    ra = interpret_retry_after(header, received)
    if ra.status == VALID and ra.seconds and ra.seconds > 0:
        return deadline_in_tx(cp, c, ra.not_before, f"HTTP {http_status} Retry-After: {ra.raw} ({ra.seconds:.0f} s)",
                              run_id, window_id, page, attempt_uid)
    if ra.status == UNREPRESENTABLE:
        block_in_tx(cp, c, f"HTTP {http_status} Retry-After: {str(ra.raw)[:80]} cannot be represented as a deadline; "
                           "an operator must review before any further request", run_id, window_id, page, attempt_uid)
    elif ra.status == INVALID:
        cp.record_error(c, run_id, window_id, attempt_uid, page, "RETRY_AFTER_INVALID",
                        f"ignored invalid Retry-After {str(ra.raw)[:80]!r}; ordinary backoff applies", True)
        log.warning("ignoring invalid Retry-After %r (attempt %s)", ra.raw, attempt_uid)
    return None


class WrisClient:
    def __init__(self, cfg, checkpoint: Checkpoint, archive: ResponseArchive, transport: Callable[[Request], RawResponse],
                 profile_budget: int | None, invocation_budget: int | None, run_id: int | None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 utc_clock: Callable[[], datetime] = default_utc_clock) -> None:
        net = cfg.network
        self.cfg = cfg
        self.cp = checkpoint
        self.archive = archive
        self.transport = transport
        self.profile_budget = profile_budget
        self.invocation_budget = invocation_budget
        self.run_id = run_id
        self.sleep = sleep
        self.utc_clock = utc_clock
        self.allowed_hosts = {h.lower() for h in cfg.source["allowed_hosts"]}
        self.max_inline_wait = float(net.get("max_inline_retry_wait_sec", DEFAULT_MAX_INLINE_RETRY_WAIT_SEC))
        self.sent_this_invocation = 0      # attempts reserved (and therefore possibly sent) in this invocation
        self.retry = RetryConfig(max_retries=int(net["max_retries"]), base_delay_sec=float(net["backoff_base_sec"]),
                                 max_delay_sec=float(net["backoff_max_sec"]), jitter_ratio=float(net.get("jitter_ratio", 0.25)),
                                 requests_per_second=float(net["requests_per_second"]),
                                 circuit_breaker_threshold=int(net["circuit_breaker_threshold"]),
                                 circuit_breaker_cooldown_sec=float(net["circuit_breaker_cooldown_sec"]))
        self.rate = RateLimiter(self.retry.requests_per_second, clock=clock, sleep=sleep)
        self.breaker = CircuitBreaker(self.retry.circuit_breaker_threshold, self.retry.circuit_breaker_cooldown_sec, clock=clock)
        self.timeout = float(net["request_timeout_sec"])
        self.headers = {"User-Agent": net.get("user_agent", "AquaViz-collector"), "Accept": "application/json"}

    # ----- budget
    def remaining(self) -> int | None:
        rem = []
        if self.profile_budget is not None:
            rem.append(self.profile_budget - self.cp.requests_used())
        if self.invocation_budget is not None:
            rem.append(self.invocation_budget - self.sent_this_invocation)
        return None if not rem else max(0, min(rem))

    def _check_budget(self) -> None:
        r = self.remaining()
        if r is not None and r <= 0:
            raise BudgetExhausted(f"request budget exhausted (profile used {self.cp.requests_used()}"
                                  f"/{self.profile_budget}, this invocation {self.sent_this_invocation}"
                                  f"/{self.invocation_budget})")

    def _ledger_limit(self) -> int | None:
        """The ledger size that must not be reached before this reservation (checked inside the transaction)."""
        limits = []
        if self.profile_budget is not None:
            limits.append(self.profile_budget)
        if self.invocation_budget is not None:
            limits.append(self.cp.requests_used() + max(0, self.invocation_budget - self.sent_this_invocation))
        return min(limits) if limits else None

    # ----- retry deadline (persisted in the checkpoint, honoured across invocations)
    def retry_not_before(self) -> datetime | None:
        value = self.cp.meta(RETRY_NOT_BEFORE_KEY)
        if not value:
            return None
        try:
            return parse_deadline(value)
        except ValueError as exc:
            raise FatalLocalError(f"unreadable retry deadline {value!r} in checkpoint meta") from exc

    def operator_block(self) -> str | None:
        return self.cp.meta(RETRY_OPERATOR_REVIEW_KEY) or None

    def pending_deferral(self) -> RetryDeferred | None:
        """A RetryDeferred if a block is set or the deadline is further away than the inline-wait limit."""
        block = self.operator_block()
        if block:
            return RetryBlocked(block)
        nb = self.retry_not_before()
        if nb is None:
            return None
        remaining = (nb - self.utc_clock()).total_seconds()
        if remaining > self.max_inline_wait:
            return RetryDeferred(stamp(nb), self.cp.meta(RETRY_NOT_BEFORE_REASON_KEY) or "")
        return None

    def check_retry_deadline(self) -> None:
        """Never send before a persisted deadline: wait a short remainder, defer a long one, stop if blocked."""
        block = self.operator_block()
        if block:
            raise RetryBlocked(block)
        nb = self.retry_not_before()
        if nb is None:
            return
        remaining = (nb - self.utc_clock()).total_seconds()
        if remaining <= 0:
            return
        if remaining > self.max_inline_wait:
            raise RetryDeferred(stamp(nb), self.cp.meta(RETRY_NOT_BEFORE_REASON_KEY) or "")
        log.info("waiting %.1f s for retry deadline %s", remaining, stamp(nb))
        self.sleep(remaining)   # time.sleep waits at least the requested time

    def _persist_deadline(self, not_before: datetime, reason: str, window_id: str | None, page: int | None,
                          attempt_uid: str | None) -> str:
        """Store the deadline (keeping a later existing one) and an error row, in one transaction."""
        try:
            with self.cp.tx() as c:
                value = deadline_in_tx(self.cp, c, not_before, reason, self.run_id, window_id, page, attempt_uid)
        except (sqlite3.Error, CheckpointError) as exc:
            raise FatalLocalError(f"could not persist retry deadline: {exc}") from exc
        log.warning("retry deadline %s in force (%s)", value, reason)
        return value

    # ----- one attempt
    def attempt(self, *, kind: str, window_id: str | None, page: int | None, method: str, path: str,
                query: dict | None = None, json_body: dict | None = None,
                classifier: Callable = ac.classify) -> AttemptResult:
        self.check_retry_deadline()
        self._check_budget()
        self.breaker.check()
        self.rate.wait()
        url = build_url(self.cfg.source["base_url"], path, query)
        try:
            check_destination(url, self.allowed_hosts)     # refused before anything is charged or sent
        except HostNotAllowed as exc:
            raise FatalLocalError(f"refused by destination policy: {exc}") from exc
        req = Request(method=method, url=url, query=dict(query or {}), json_body=json_body, headers=self.headers,
                      timeout=self.timeout)
        reserved = self.utc_clock()
        uid = ResponseArchive.new_uid(reserved)
        reserved_s = stamp(reserved)
        try:
            self.cp.reserve_attempt(
                self._ledger_limit(), attempt_uid=uid, run_id=self.run_id, source_id=self.cfg.raw["dataset_id"],
                kind=kind, window_id=window_id, page=page, method=method, url=url,
                query_json=json.dumps(query or {}, sort_keys=True),
                json_body=None if json_body is None else json.dumps(json_body, sort_keys=True),
                requested_utc=reserved_s, parser_version=PARSER_VERSION)
        except BudgetLimitReached as exc:
            raise BudgetExhausted(f"request budget exhausted: {exc}") from exc
        except (sqlite3.Error, CheckpointError) as exc:
            raise FatalLocalError(f"could not reserve the attempt in the ledger; nothing was sent: {exc}") from exc
        self.sent_this_invocation += 1
        # ---- send (only after the reservation is committed)
        try:
            resp = self.transport(req)
        except HostNotAllowed as exc:   # the transport refused before sending; the reservation stays charged
            resp = RawResponse(None, [], None, 0, "HOST_NOT_ALLOWED", str(exc))
        except Exception as exc:        # unexpected transport failure: the request may have left
            resp = RawResponse(None, [], None, 0, "TRANSPORT_EXCEPTION", f"{type(exc).__name__}: {exc}")
        received = self.utc_clock()
        net_err = None if resp.error_kind is None else f"{resp.error_kind}: {resp.error_detail}"
        cls = classifier(resp.http_status, resp.body, net_err)
        archived = None
        archive_error = None
        partial: dict = {}

        def store():
            return self.archive.store(kind=kind, window_id=window_id, page=page, request=req, response=resp,
                                      requested_utc=reserved_s, uid=uid, received_utc=stamp(received))
        # ---- the server's delay is committed first: a crash while archiving cannot lose it (Codex defect 2)
        deadline = None
        if ac.is_retryable(cls):
            try:
                with self.cp.tx() as c:
                    deadline = apply_retry_after(self.cp, c, resp.headers, resp.http_status, received, self.run_id,
                                                 window_id, page, uid)
            except (sqlite3.Error, CheckpointError) as exc:
                with contextlib.suppress(ArchiveWriteError):   # keep the raw response; recovery re-reads its header
                    store()
                raise FatalLocalError(f"could not persist the retry deadline of attempt {uid} (it stays RESERVED and "
                                      f"charged; recovery re-applies Retry-After from the archive): {exc}") from exc
        try:
            archived = store()
        except ArchiveWriteError as exc:
            archive_error = str(exc)
            partial = getattr(exc, "partial", None) or {}   # a body already written before the failure
        try:
            with self.cp.tx() as c:
                self.cp.finalize_attempt(
                    c, uid, elapsed_ms=resp.elapsed_ms, http_status=resp.http_status, error_kind=resp.error_kind,
                    api_status_code=cls.api_status_code, api_message=cls.api_message, classification=cls.kind,
                    record_count=len(cls.records) if cls.records is not None else None,
                    body_rel=archived.body_rel if archived else partial.get("body_rel"),
                    body_sha256=archived.body_sha256 if archived else partial.get("body_sha256"),
                    body_bytes=archived.body_bytes if archived else partial.get("body_bytes"),
                    meta_rel=archived.meta_rel if archived else "ARCHIVE_WRITE_FAILED",
                    meta_sha256=archived.meta_sha256 if archived else "",
                    response_headers_json=json.dumps(redact_headers(resp.headers)))
                if archive_error:
                    self.cp.record_error(c, self.run_id, window_id, uid, page, "DISK_WRITE", archive_error, True)
                if resp.error_kind == "HOST_NOT_ALLOWED":
                    self.cp.record_error(c, self.run_id, window_id, uid, page, "DESTINATION_REFUSED",
                                         resp.error_detail or "", False)
        except (sqlite3.Error, CheckpointError) as exc:
            raise FatalLocalError(f"checkpoint write failed after a request was sent ({kind} window={window_id} "
                                  f"page={page}; attempt {uid} stays RESERVED and charged; archive "
                                  f"{'written' if archived else 'not written'}): {exc}") from exc
        if deadline:
            log.warning("retry deadline %s set by attempt %s", deadline, uid)
        if archive_error:
            raise FatalLocalError(f"raw archive write failed ({kind} window={window_id} page={page}): {archive_error}")
        if resp.error_kind == "HOST_NOT_ALLOWED":
            raise FatalLocalError(f"destination refused: {resp.error_detail}")
        if cls.kind == ac.TRANSIENT:
            self.breaker.record_failure()
        else:
            self.breaker.record_success()
        return AttemptResult(cls, archived, resp, 1, attempt_uid=uid)

    # ----- with retries
    def fetch(self, *, kind: str, window_id: str | None, page: int | None, method: str, path: str,
              query: dict | None = None, json_body: dict | None = None,
              classifier: Callable = ac.classify) -> AttemptResult:
        """Retry transient failures and corrupted (invalid UTF-8/JSON) bodies; at most ``max_retries`` retries.

        The wait before a retry is ``max(backoff, time left until the persisted deadline)``. The
        deadline was committed together with the response, so even an interrupted or exhausted
        sequence cannot be resumed early. A wait above the inline limit returns the result with
        ``deferred=True`` instead of sleeping.
        """
        made = 0
        n = 0
        while True:
            res = self.attempt(kind=kind, window_id=window_id, page=page, method=method, path=path, query=query,
                               json_body=json_body, classifier=classifier)
            made += 1
            res.attempts_made = made
            if not ac.is_retryable(res.cls):
                return res
            res.retry_not_before = self.cp.meta(RETRY_NOT_BEFORE_KEY)
            if self.operator_block():
                res.deferred = True
                return res
            if n >= self.retry.max_retries:
                return res
            now = self.utc_clock()
            nb = self.retry_not_before()
            server_wait = max(0.0, (nb - now).total_seconds()) if nb else 0.0
            delay = max(compute_backoff_delay(n, self.retry, now=now), server_wait)
            if delay > self.max_inline_wait:
                if server_wait <= self.max_inline_wait:      # only the backoff is long: make it durable too
                    res.retry_not_before = self._persist_deadline(
                        now + timedelta(seconds=delay), f"backoff {delay:.0f} s after {res.cls.detail}",
                        window_id, page, res.attempt_uid)
                res.deferred = True
                return res
            self.sleep(delay)
            n += 1

    # ----- endpoints
    def data_page(self, w, page: int) -> AttemptResult:
        q = ac.data_params(w.state_name, w.district_name, w.agency_name, w.api_startdate, w.api_enddate, page,
                           w.page_size, bool(self.cfg.collection.get("download_flag", False)))
        return self.fetch(kind="data", window_id=w.window_id, page=page, method=self.cfg.source["data_method"],
                          path=self.cfg.source["data_endpoint"], query=q)

    def master(self, which: str, payload: dict) -> AttemptResult:
        return self.fetch(kind=f"master_{which}", window_id=None, page=None, method="POST",
                          path=self.cfg.source["master_endpoints"][which], json_body=payload)

    def openapi(self) -> AttemptResult:
        return self.fetch(kind="openapi", window_id=None, page=None, method="GET", path=self.cfg.source["openapi_endpoint"],
                          classifier=ac.classify_openapi)


__all__ = ["WrisClient", "BudgetExhausted", "FatalLocalError", "RetryDeferred", "RetryBlocked", "CircuitOpenError",
           "CODE_VERSION"]
