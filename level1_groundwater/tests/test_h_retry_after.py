"""Test group H: Retry-After handling, retry deadlines and bounded retries (M2 remediation, Problem 1).

All time is simulated with ``FakeClock``: nothing sleeps for real and nothing touches the network.
"""
import email.utils
import json
import math
import random
import unittest
from datetime import date, timedelta

from level1_groundwater.src import api_contract as ac
from level1_groundwater.src import collector as col
from level1_groundwater.src.api_client import RETRY_NOT_BEFORE_KEY, WrisClient
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.retry_policy import (MAX_RETRY_AFTER_SEC, RetryConfig, compute_backoff_delay,
                                                 format_deadline, parse_deadline, parse_retry_after)
from level1_groundwater.src.transport import RawResponse

from .fakes import NO_DATA, FakeClock, data_calls, series
from .helpers import KEY, CollectorMixin

T0 = FakeClock.START
LIMITED = b'{"statusCode":429,"message":"Too Many Requests"}'


def limited(status=429, retry_after=None, body=LIMITED):
    headers = [("Content-Type", "application/json")]
    if retry_after is not None:
        headers.append(("Retry-After", retry_after))
    return RawResponse(status, headers, body, 5)


class ParseRetryAfterTests(unittest.TestCase):
    """Pure parsing and delay computation (no checkpoint, no clock beyond an explicit ``now``)."""

    def test_600_is_returned_exactly_and_never_capped(self):
        self.assertEqual(parse_retry_after("600"), 600.0)
        cfg = RetryConfig(max_delay_sec=90.0)       # the legacy cap was 2 * 90 = 180 s
        for attempt in range(6):
            self.assertGreaterEqual(compute_backoff_delay(attempt, cfg, "600", random.Random(attempt)), 600.0)
        self.assertEqual(compute_backoff_delay(0, RetryConfig(max_delay_sec=90.0, jitter_ratio=0.0), "600"), 600.0)

    def test_180_is_returned_exactly(self):
        self.assertEqual(parse_retry_after("180"), 180.0)
        self.assertEqual(compute_backoff_delay(0, RetryConfig(base_delay_sec=2.0, jitter_ratio=0.0), "180"), 180.0)

    def test_zero_means_no_extra_delay(self):
        self.assertEqual(parse_retry_after("0"), 0.0)
        cfg = RetryConfig(base_delay_sec=2.0, jitter_ratio=0.0)
        self.assertEqual(compute_backoff_delay(0, cfg, "0"), 2.0)    # ordinary backoff only

    def test_http_date_future_past_and_naive(self):
        later = email.utils.format_datetime(T0 + timedelta(seconds=300), usegmt=True)
        self.assertEqual(parse_retry_after(later, now=T0), 300.0)
        earlier = email.utils.format_datetime(T0 - timedelta(seconds=300), usegmt=True)
        self.assertEqual(parse_retry_after(earlier, now=T0), 0.0)
        self.assertEqual(parse_retry_after("Wed, 02 Dec 2026 10:10:00 GMT", now=T0), 600.0)

    def test_invalid_values_are_ignored_not_guessed(self):
        # M2 correction (Codex defect 2): str(MAX_RETRY_AFTER_SEC + 1) was on this list. A large but
        # well-formed delay is not invalid; ignoring it would shorten the server's delay. It moved to
        # test_large_numeric_values_are_honoured_not_ignored below.
        for bad in ("soon", "-5", "+5", "1.5", "600s", "6 00", "0x10", "Thu, 99 Foo 2026 25:00:00 GMT",
                    "NaN", "inf"):
            with self.subTest(value=bad):
                self.assertIsNone(parse_retry_after(bad, now=T0))
        cfg = RetryConfig(base_delay_sec=2.0, jitter_ratio=0.0)
        self.assertEqual(compute_backoff_delay(0, cfg, "soon"), 2.0)

    def test_large_numeric_values_are_honoured_not_ignored(self):
        self.assertEqual(parse_retry_after(str(MAX_RETRY_AFTER_SEC + 1), now=T0), float(MAX_RETRY_AFTER_SEC + 1))
        self.assertEqual(parse_retry_after("9" * 30, now=T0), math.inf)   # beyond datetime: operator review

    def test_missing_values(self):
        for missing in (None, "", "   "):
            self.assertIsNone(parse_retry_after(missing))
        self.assertLessEqual(compute_backoff_delay(10, RetryConfig(max_delay_sec=90.0, jitter_ratio=0.25), None),
                             90.0 * 1.25)

    def test_rate_limits_are_transient_never_empty(self):
        no_data = json.dumps(NO_DATA).encode()
        for status in (429, 503):
            with self.subTest(status=status):
                self.assertEqual(ac.classify(status, no_data).kind, ac.TRANSIENT)
                self.assertEqual(ac.classify(status, LIMITED).kind, ac.TRANSIENT)

    def test_deadline_format_is_utc_z(self):
        stamp = format_deadline(T0 + timedelta(seconds=600))
        self.assertEqual(stamp, "2026-12-02T10:10:00.000000Z")
        self.assertEqual(parse_deadline(stamp), T0 + timedelta(seconds=600))


class RetryDeadlineCollectorTests(CollectorMixin, unittest.TestCase):
    page_size = 10

    def setup_window(self, overrides=None):
        self.clock = FakeClock()
        self.make({KEY: series(5, date(2024, 1, 3))}, overrides=overrides, clock=self.clock)
        self.plan()

    def deadline(self):
        with self.cp() as cp:
            v = cp.meta(RETRY_NOT_BEFORE_KEY)
        return None if v is None else parse_deadline(v)

    def window(self):
        return self.windows()[0]

    # 1 + 9: Retry-After 600 defers, persists the exact deadline and is not eligible before it
    def test_retry_after_600_defers_with_exact_persisted_deadline(self):
        self.setup_window()
        self.fake.push(limited(429, "600"))
        out = self.collect()
        self.assertEqual(out["run_status"], "DEFERRED_RETRY_AFTER")
        self.assertEqual(len(data_calls(self.fake)), 1)               # no early retry in this invocation
        sent = self.fake.sent_at[0]
        self.assertEqual(self.deadline(), sent + timedelta(seconds=600))
        self.assertEqual(out["retry_not_before_utc"], format_deadline(sent + timedelta(seconds=600)))
        self.assertFalse([s for s in self.clock.slept if s >= 1])     # never slept 180 s (or any part of 600)
        w = self.window()
        self.assertEqual((w["status"], w["last_error_category"]), ("RETRY_PENDING", "HTTP_429"))
        self.assertIn("retry not before 2026-12-02T10:10:00", w["last_error_detail"])
        with self.cp() as cp:
            errs = [tuple(r) for r in cp.con.execute("SELECT category, detail FROM errors WHERE category='RETRY_DEADLINE'")]
            reopened = Checkpoint(self.ctx.profile.checkpoint_path, readonly=True)
            self.assertEqual(reopened.meta(RETRY_NOT_BEFORE_KEY), "2026-12-02T10:10:00.000000Z")
            reopened.close()
        self.assertEqual(len(errs), 1)
        self.assertIn("Retry-After: 600 (600 s)", errs[0][1])
        self.assertEqual(col.cmd_status(self.ctx)["retry_not_before_utc"], "2026-12-02T10:10:00.000000Z")

    # 10: resume before the deadline sends nothing; 11: resume after it retries
    def test_resume_before_deadline_sends_nothing_after_deadline_retries(self):
        self.setup_window()
        self.fake.push(limited(429, "600"))
        self.collect()
        deadline = self.deadline()
        for seconds_before in (599, 420, 300, 121):     # each remaining wait exceeds the 120 s inline limit
            self.clock.set(deadline - timedelta(seconds=seconds_before))
            out = self.collect(command="resume")
            self.assertEqual(out["run_status"], "DEFERRED_RETRY_AFTER", seconds_before)
            self.assertEqual(out["requests_this_invocation"], 0)
        self.assertEqual(len(data_calls(self.fake)), 1)
        w = self.window()
        self.assertEqual((w["status"], w["attempt_count"]), ("RETRY_PENDING", 1))   # deferral does not use retries
        self.clock.set(deadline + timedelta(seconds=1))
        out = self.collect(command="resume")
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertEqual(self.window()["status"], "VERIFIED_COMPLETE")
        self.assertTrue(all(t >= deadline for t in self.fake.sent_at[1:]))

    def test_short_remaining_wait_is_slept_exactly_then_sent(self):
        self.setup_window()
        self.fake.push(limited(429, "600"))
        self.collect()
        deadline = self.deadline()
        self.clock.set(deadline - timedelta(seconds=90))            # remaining 90 s <= inline limit 120 s
        out = self.collect(command="resume")
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertIn(90.0, self.clock.slept)
        self.assertGreaterEqual(self.fake.sent_at[1], deadline)    # never earlier than the server asked

    # 2: Retry-After 180 is honoured in full (deferred with the default limit, slept when allowed)
    def test_retry_after_180_deferred_with_default_inline_limit(self):
        self.setup_window()
        self.fake.push(limited(503, "180"))
        out = self.collect()
        self.assertEqual(out["run_status"], "DEFERRED_RETRY_AFTER")
        self.assertEqual(self.deadline(), self.fake.sent_at[0] + timedelta(seconds=180))

    def test_retry_after_180_slept_in_full_when_inline_limit_allows(self):
        self.setup_window({"network": {"max_inline_retry_wait_sec": 300}})
        self.fake.push(limited(503, "180"))
        out = self.collect()
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertIn(180.0, self.clock.slept)                      # exactly the server delay, not 2 x 90
        self.assertGreaterEqual(self.fake.sent_at[1] - self.fake.sent_at[0], timedelta(seconds=180))

    def test_retry_after_600_slept_in_full_never_180(self):
        """The reported defect: the legacy cap turned 600 s into 180 s (2 x backoff_max_sec 90)."""
        self.setup_window({"network": {"max_inline_retry_wait_sec": 900}})
        self.fake.push(limited(429, "600"))
        out = self.collect()
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertNotIn(180.0, self.clock.slept)
        self.assertIn(600.0, self.clock.slept)
        self.assertGreaterEqual(self.fake.sent_at[1] - self.fake.sent_at[0], timedelta(seconds=600))

    # 3: Retry-After 0
    def test_retry_after_zero_retries_after_normal_backoff(self):
        self.setup_window()
        self.fake.push(limited(503, "0"))
        out = self.collect()
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertIsNone(self.deadline())                          # nothing to wait for, nothing persisted
        self.assertEqual(len(data_calls(self.fake)), 2)
        self.assertLess(max(self.clock.slept), 3.0)                 # backoff only (base 0.01 s in tests)

    # 4: HTTP-date
    def test_retry_after_http_date(self):
        self.setup_window()
        when = T0 + timedelta(seconds=300)
        self.fake.push(limited(503, email.utils.format_datetime(when, usegmt=True)))
        out = self.collect()
        self.assertEqual(out["run_status"], "DEFERRED_RETRY_AFTER")
        self.assertEqual(self.deadline(), when)
        self.clock.set(when - timedelta(seconds=200))
        self.assertEqual(self.collect(command="resume")["requests_this_invocation"], 0)
        self.clock.set(when)
        self.assertEqual(self.collect(command="resume")["run_status"], "COMPLETED")

    # 5: invalid Retry-After
    def test_invalid_retry_after_ignored_and_logged(self):
        self.setup_window()
        self.fake.push(limited(503, "soon"))
        with self.assertLogs("groundwater", "WARNING") as logs:
            out = self.collect()
        self.assertTrue(any("invalid Retry-After 'soon'" in m for m in logs.output))
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertIsNone(self.deadline())
        self.assertEqual(len(data_calls(self.fake)), 2)

    # 6: missing Retry-After
    def test_missing_retry_after_uses_bounded_backoff(self):
        self.setup_window({"network": {"backoff_base_sec": 2.0, "jitter_ratio": 0.0}})
        self.fake.push(limited(503, None))
        out = self.collect()
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertIsNone(self.deadline())
        self.assertIn(2.0, self.clock.slept)

    # 7: HTTP 429 is never VERIFIED_EMPTY, not even with a "no data" body or during empty confirmation
    def test_429_never_verified_empty(self):
        self.setup_window()
        nodata_429 = limited(429, "1", body=json.dumps(NO_DATA).encode())
        self.fake.push(*[nodata_429] * 4)
        self.collect()
        w = self.window()
        self.assertEqual((w["status"], w["last_error_category"]), ("RETRY_PENDING", "HTTP_429"))
        with self.cp() as cp:
            self.assertEqual(cp.pages_of(w["window_id"]), [])
            self.assertEqual(cp.con.execute("SELECT COUNT(*) FROM attempts WHERE classification='EMPTY'").fetchone()[0], 0)

    def test_429_during_empty_confirmation_prevents_verified_empty(self):
        self.clock = FakeClock()
        self.make({}, clock=self.clock)                 # the window really has no data
        self.plan()
        self.fake.push(NO_DATA, *[limited(429, None)] * 4)
        self.collect()
        w = self.window()
        self.assertEqual(w["status"], "RETRY_PENDING")
        self.assertNotEqual(w["status"], "VERIFIED_EMPTY")
        self.collect(command="resume")                  # source recovered: two clean confirmations
        self.assertEqual(self.window()["status"], "VERIFIED_EMPTY")

    # 8: HTTP 503 with a short Retry-After is honoured in-process
    def test_503_short_retry_after_honoured_inline(self):
        self.setup_window()
        self.fake.push(limited(503, "30"))
        out = self.collect()
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertGreaterEqual(self.fake.sent_at[1] - self.fake.sent_at[0], timedelta(seconds=30))
        self.assertEqual(self.deadline(), self.fake.sent_at[0] + timedelta(seconds=30))   # persisted, now passed

    # 9: persistence survives an interruption during the wait
    def test_deadline_persisted_before_waiting_survives_interrupt(self):
        self.setup_window({"network": {"max_inline_retry_wait_sec": 30}})
        self.fake.push(limited(503, "25"))
        real_sleep = self.clock.sleep

        def interrupted(seconds):
            if seconds >= 20:
                raise KeyboardInterrupt
            real_sleep(seconds)
        self.ctx.sleep = interrupted
        out = self.collect()
        self.assertEqual(out["run_status"], "INTERRUPTED")
        deadline = self.deadline()
        self.assertEqual(deadline, self.fake.sent_at[0] + timedelta(seconds=25))
        self.ctx.sleep = real_sleep
        self.collect(command="resume")                  # 25 s left: waited out, then sent
        self.assertGreaterEqual(self.fake.sent_at[1], deadline)

    def test_later_deadline_is_never_replaced_by_an_earlier_one(self):
        self.setup_window()
        with Checkpoint(self.ctx.profile.checkpoint_path, profile="sample") as cp:
            client = WrisClient(self.ws.cfg, cp, self.ctx.archive(), self.fake, 30, None, None,
                                sleep=self.clock.sleep, clock=self.clock.monotonic, utc_clock=self.clock.utcnow)
            late = client._persist_deadline(T0 + timedelta(seconds=600), "first", None, None, None)
            kept = client._persist_deadline(T0 + timedelta(seconds=60), "second", None, None, None)
            self.assertEqual((late, kept), ("2026-12-02T10:10:00.000000Z", "2026-12-02T10:10:00.000000Z"))
            self.assertEqual(cp.meta("retry_not_before_reason"), "first")

    def test_deadline_blocks_discovery_too(self):
        self.setup_window()
        self.fake.push(limited(429, "600"))
        self.collect()
        n = len(self.fake.calls)
        out = col.cmd_discover(self.ctx, ["Tamil Nadu"], [], None)
        self.assertEqual(out["run_status"], "DEFERRED_RETRY_AFTER")
        self.assertEqual(len(self.fake.calls), n)

    # 12: retry exhaustion is bounded per invocation and per window
    def test_retry_exhaustion_is_bounded(self):
        self.setup_window()
        failing = limited(503, None)
        per_invocation = 1 + self.ws.cfg.network["max_retries"]
        limit = self.ws.cfg.network["retry_limit_per_window"]
        for i in range(1, limit + 1):
            self.fake.push(*[failing] * per_invocation)
            self.collect(command="resume" if i > 1 else "sample")
            self.assertEqual(len(data_calls(self.fake)), i * per_invocation)
            self.assertEqual(self.window()["status"], "FAILED" if i == limit else "RETRY_PENDING")
        out = self.collect(command="resume")               # FAILED is not retried without --requeue-failed
        self.assertEqual(out["requests_this_invocation"], 0)
        self.assertEqual(len(data_calls(self.fake)), limit * per_invocation)

    def test_exhausted_retries_still_leave_deadline_for_next_invocation(self):
        self.setup_window()
        self.fake.push(*[limited(503, "30")] * 4)
        out = self.collect()
        # M2 correction (Codex defect 8): this run ended normally but left the window RETRY_PENDING;
        # it used to be reported COMPLETED. It is now PENDING_WORK_REMAINS (exit code 3).
        self.assertEqual(out["run_status"], "PENDING_WORK_REMAINS")
        self.assertEqual(col.RUN_EXIT[out["run_status"]], col.EXIT_STOPPED)
        self.assertEqual(self.window()["status"], "RETRY_PENDING")
        deadline = self.deadline()
        self.assertEqual(deadline, self.fake.sent_at[-1] + timedelta(seconds=30))
        self.collect(command="resume")                      # starts immediately: waits until the deadline
        self.assertGreaterEqual(self.fake.sent_at[4], deadline)
        self.assertEqual(self.window()["status"], "VERIFIED_COMPLETE")


if __name__ == "__main__":
    unittest.main()
