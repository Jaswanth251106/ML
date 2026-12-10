"""Rate limiting, exponential backoff with jitter, Retry-After parsing and a circuit breaker.

Provenance: copied from the legacy pilot collector
``E:\\classification model\\level1_groundwater\\src\\retry_policy.py`` (M1 component C03,
file read in place from the Recycle Bin copy, see data/audit/m2/existing_collector_reuse.md).
M1 later reclassified C03 as REUSABLE WITH MODIFICATION because it shortens Retry-After.

Changes from the legacy file:
- The clock and sleep functions are injectable, so tests run without real waiting.
- M2 remediation (2026-12-02): a valid Retry-After is **never shortened**. The legacy cap
  ``min(retry_after, 2 * max_delay_sec)`` turned ``Retry-After: 600`` into 180 s. Retry-After
  now follows RFC 9110: a non-negative integer number of seconds, or an HTTP-date measured
  against an injectable UTC clock. Anything else is invalid and ignored, so normal backoff
  applies. Long delays are not slept through in-process; the client persists a retry deadline
  and stops (see ``api_client.RetryDeferred``).
- M2 correction (Codex review): every ``delay-seconds`` value is valid, however large. Codex
  found that a large valid value was discarded, so ordinary short backoff applied. A delay whose
  deadline cannot be represented (past year 9999) is UNREPRESENTABLE. The client then blocks the
  source for operator review; it never falls back to a short retry.
"""
from __future__ import annotations

import email.utils
import math
import random
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

# Kept for reference (earlier versions treated larger values as invalid). Values above it are
# now valid and honoured exactly; only an unrepresentable deadline needs operator review.
MAX_RETRY_AFTER_SEC = 10 * 365 * 86400
_DELTA_SECONDS = re.compile(r"^[0-9]+$")

ABSENT, INVALID, VALID, UNREPRESENTABLE = "ABSENT", "INVALID", "VALID", "UNREPRESENTABLE"


@dataclass(frozen=True)
class RetryAfter:
    status: str                         # ABSENT | INVALID | VALID | UNREPRESENTABLE
    raw: Optional[str] = None
    seconds: Optional[float] = None     # VALID only (>= 0)
    not_before: Optional[datetime] = None   # VALID only: now + seconds, or the HTTP-date itself


def interpret_retry_after(header_value: Optional[str], now: datetime) -> RetryAfter:
    """Full interpretation of one Retry-After value against ``now`` (UTC)."""
    if header_value is None or not str(header_value).strip():
        return RetryAfter(ABSENT, header_value)
    raw = str(header_value).strip()
    if _DELTA_SECONDS.match(raw):
        n = int(raw)
        try:
            nb = now + timedelta(seconds=n)
        except OverflowError:
            return RetryAfter(UNREPRESENTABLE, raw)
        return RetryAfter(VALID, raw, float(n), nb)
    try:
        dt = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError, OverflowError):
        return RetryAfter(INVALID, raw)
    if dt is None:
        return RetryAfter(INVALID, raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    delay = max(0.0, (dt - now).total_seconds())
    return RetryAfter(VALID, raw, delay, max(dt, now))
DEADLINE_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_deadline(dt: datetime) -> str:
    """UTC timestamp used for persisted retry deadlines (always ...Z, microsecond precision)."""
    return dt.astimezone(timezone.utc).strftime(DEADLINE_FORMAT)


def parse_deadline(text: str) -> datetime:
    return datetime.strptime(text, DEADLINE_FORMAT).replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class RetryConfig:
    max_retries: int = 3
    base_delay_sec: float = 2.0
    max_delay_sec: float = 90.0
    jitter_ratio: float = 0.25
    requests_per_second: float = 0.5
    circuit_breaker_threshold: int = 6
    circuit_breaker_cooldown_sec: float = 120.0


class CircuitOpenError(RuntimeError):
    """Raised when the circuit breaker trips due to consecutive upstream failures."""


class RateLimiter:
    """Interval rate limiter for conservative request pacing."""

    def __init__(self, requests_per_second: float, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._min_interval = 1.0 / requests_per_second if requests_per_second > 0 else 0.0
        self._lock = threading.Lock()
        self._next_allowed = 0.0
        self._clock, self._sleep = clock, sleep

    def wait(self) -> float:
        if self._min_interval <= 0:
            return 0.0
        with self._lock:
            now = self._clock()
            if now < self._next_allowed:
                sleep_for = self._next_allowed - now
                self._next_allowed += self._min_interval
            else:
                sleep_for = 0.0
                self._next_allowed = now + self._min_interval
        if sleep_for > 0:
            self._sleep(sleep_for)
        return sleep_for


class CircuitBreaker:
    """Trips when consecutive transient upstream failures reach the threshold."""

    def __init__(self, threshold: int, cooldown_sec: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._threshold = max(1, threshold)
        self._cooldown_sec = max(1.0, cooldown_sec)
        self._lock = threading.Lock()
        self._consecutive_failures = 0
        self._opened_until = 0.0
        self._clock = clock

    def check(self) -> None:
        with self._lock:
            now = self._clock()
            if self._opened_until > now:
                remaining = self._opened_until - now
                raise CircuitOpenError(
                    f"Circuit breaker open after {self._consecutive_failures} consecutive failures; "
                    f"cooldown remaining {remaining:.1f}s")
            if self._opened_until > 0 and now >= self._opened_until:
                self._opened_until = 0.0  # half-open: one more failure re-opens
                self._consecutive_failures = max(0, self._threshold - 1)

    def record_success(self) -> None:
        with self._lock:
            self._consecutive_failures = 0
            self._opened_until = 0.0

    def record_failure(self) -> bool:
        with self._lock:
            self._consecutive_failures += 1
            if self._consecutive_failures >= self._threshold:
                self._opened_until = self._clock() + self._cooldown_sec
                return True
            return False

    @property
    def consecutive_failures(self) -> int:
        with self._lock:
            return self._consecutive_failures


def parse_retry_after(header_value: Optional[str], now: Optional[datetime] = None) -> Optional[float]:
    """Parse an HTTP Retry-After value into a delay in seconds, or None if missing or invalid.

    Valid forms (RFC 9110 section 10.2.3): ``delay-seconds`` (1*DIGIT, e.g. ``600``, ``0``, of any
    size) or an HTTP-date (e.g. ``Wed, 02 Dec 2026 10:00:00 GMT``); a date in the past gives 0.
    Signed, fractional or otherwise malformed values are invalid (None). A valid value is returned
    exactly and never capped; one whose deadline cannot be represented returns ``math.inf`` (the
    client blocks for operator review, see ``interpret_retry_after``).
    """
    r = interpret_retry_after(header_value, now or utc_now())
    if r.status == VALID:
        return r.seconds
    if r.status == UNREPRESENTABLE:
        return math.inf
    return None


def retry_after_from_headers(headers: list[tuple[str, str]]) -> Optional[str]:
    """The last Retry-After header value (case-insensitive name), or None."""
    value = None
    for k, v in headers or []:
        if k.lower() == "retry-after":
            value = v
    return value


def compute_backoff_delay(attempt: int, config: RetryConfig, retry_after_header: Optional[str] = None,
                          rng: Optional[random.Random] = None, now: Optional[datetime] = None) -> float:
    """Exponential backoff with jitter, but never shorter than a valid Retry-After.

    The backoff part is bounded by ``max_delay_sec``; a server-requested delay is not. Callers
    decide whether to sleep or to defer (see ``api_client.WrisClient.fetch``).
    """
    rand = rng or random
    capped = min(config.max_delay_sec, config.base_delay_sec * (2 ** max(0, attempt)))
    delay = max(0.1, capped + capped * config.jitter_ratio * rand.uniform(-1.0, 1.0))
    retry_after = parse_retry_after(retry_after_header, now)
    if retry_after is not None:
        delay = max(delay, retry_after)
    return delay


def deadline_after(now: datetime, delay_sec: float) -> datetime:
    return now + timedelta(seconds=delay_sec)
