"""K. Retry deadlines across failures and restarts (M2 correction, Codex defect 2).

Codex found that a server delay could be shortened or bypassed: a restart re-sent before the
deadline when the deadline row was lost, and some values were treated as invalid. Every test
here drives ``cmd_collect`` with ``FakeClock`` and asserts the **actual time of the next
transmission** (``FakeWris.sent_at``) against the deadline the server asked for:

- values 0, 180, 600, large numeric, HTTP-date, missing, invalid; for HTTP 429, HTTP 503 and
  an application-level 429 inside HTTP 200;
- a value that cannot be represented as a deadline: operator review, no request until cleared;
- a crash during archival, during the ledger update and during deadline persistence;
- restarts before and after the deadline.
"""
from __future__ import annotations

import email.utils
import sqlite3
import unittest
from datetime import date, timedelta
from unittest import mock

from level1_groundwater.src import api_client
from level1_groundwater.src import collector as col
from level1_groundwater.src.api_client import RETRY_NOT_BEFORE_KEY, RETRY_OPERATOR_REVIEW_KEY
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.response_archive import ResponseArchive
from level1_groundwater.src.retry_policy import parse_deadline
from level1_groundwater.src.transport import RawResponse

from .fakes import FakeClock, data_calls, series
from .helpers import KEY, CollectorMixin
from .test_h_retry_after import limited

APP_429 = b'{"statusCode":429,"message":"Too Many Requests","data":[]}'


class DeadlineMixin(CollectorMixin):
    page_size = 10

    def setup_window(self):
        self.clock = FakeClock()
        self.make({KEY: series(5, date(2024, 1, 3))}, clock=self.clock)
        self.plan()

    def deadline(self):
        with self.cp() as cp:
            v = cp.meta(RETRY_NOT_BEFORE_KEY)
        return None if v is None else parse_deadline(v)

    def resume(self, **kw):
        return col.cmd_collect(self.ctx, "resume", None, {}, None, False, **kw)


class NextSendTimeTests(DeadlineMixin, unittest.TestCase):
    # value -> (expected server delay in seconds or None for "ordinary backoff only")
    VALUES = {"0": None, "180": 180, "600": 600, "86400": 86400, "HTTP_DATE_300": 300, None: None, "soon": None,
              "-5": None}

    def _response(self, kind, value):
        if value == "HTTP_DATE_300":
            value = email.utils.format_datetime(self.clock.utcnow() + timedelta(seconds=300), usegmt=True)
        if kind == "APP_429":
            r = limited(200, value, body=APP_429)
        else:
            r = limited(kind, value)
        return r

    def test_next_send_never_before_the_server_deadline(self):
        for kind in (429, 503, "APP_429"):
            for value, delay in self.VALUES.items():
                with self.subTest(status=kind, retry_after=value):
                    self.setup_window()
                    self.fake.push(self._response(kind, value))
                    out = self.collect()
                    first = self.fake.sent_at[0]
                    if delay is None or delay <= self.ctx.cfg.network["max_inline_retry_wait_sec"]:
                        # ordinary backoff (or a short wait) inside this invocation
                        self.assertEqual(out["run_status"], "COMPLETED")
                        self.assertGreater(self.fake.sent_at[1], first)
                        if delay:
                            self.assertGreaterEqual(self.fake.sent_at[1], first + timedelta(seconds=delay))
                        continue
                    expected = first + timedelta(seconds=delay)
                    self.assertEqual(out["run_status"], "DEFERRED_RETRY_AFTER")
                    self.assertEqual(self.deadline(), expected)
                    self.assertEqual(len(data_calls(self.fake)), 1)
                    # restart well before the deadline: nothing is sent
                    self.clock.set(expected - timedelta(seconds=self.ctx.cfg.network["max_inline_retry_wait_sec"] + 1))
                    out = self.resume()
                    self.assertEqual((out["run_status"], out["requests_this_invocation"]), ("DEFERRED_RETRY_AFTER", 0))
                    # restart just before the deadline: the short remainder is waited, then sent
                    self.clock.set(expected - timedelta(seconds=30))
                    out = self.resume()
                    self.assertEqual(out["run_status"], "COMPLETED")
                    self.assertGreaterEqual(self.fake.sent_at[1], expected)

    def test_restart_after_the_deadline_sends_immediately(self):
        self.setup_window()
        self.fake.push(limited(429, "600"))
        self.collect()
        expected = self.fake.sent_at[0] + timedelta(seconds=600)
        self.clock.set(expected + timedelta(seconds=5))
        out = self.resume()
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertEqual(self.fake.sent_at[1], expected + timedelta(seconds=5))

    def test_unrepresentable_deadline_blocks_until_an_operator_clears_it(self):
        self.setup_window()
        self.fake.push(limited(429, "9" * 30))
        out = self.collect()
        self.assertEqual(out["run_status"], "BLOCKED_OPERATOR_REVIEW")
        self.assertEqual(col.RUN_EXIT[out["run_status"]], col.EXIT_REVIEW)
        with self.cp() as cp:
            self.assertTrue(cp.meta(RETRY_OPERATOR_REVIEW_KEY))
        self.clock.advance(10 * 365 * 86400)                       # no amount of waiting lifts it
        out = self.resume()
        self.assertEqual((out["run_status"], len(data_calls(self.fake))), ("BLOCKED_OPERATOR_REVIEW", 1))
        out = col.cmd_discover(self.ctx, ["Tamil Nadu"], [], None)  # discovery is gated the same way
        self.assertEqual((out["run_status"], len(self.fake.calls)), ("BLOCKED_OPERATOR_REVIEW", 1))
        out = self.resume(clear_block=True)
        self.assertTrue(out["retry_block_cleared"])
        self.assertEqual(out["run_status"], "COMPLETED")
        out = self.resume()                                          # the cleared block is not restored from the ledger
        self.assertEqual(out["recovery"]["deadlines_restored"], 0)


class DeadlineUnderFailureTests(DeadlineMixin, unittest.TestCase):
    """A 3600 s server delay is longer than the 900 s uncertain-attempt cooldown, so only the
    server deadline itself can explain a refusal to send between 900 s and 3600 s."""

    DELAY = 3600

    def _assert_deadline_holds(self):
        first = self.fake.sent_at[0]
        expected = first + timedelta(seconds=self.DELAY)
        self.clock.set(first + timedelta(seconds=1000))             # past any cooldown, before the deadline
        out = self.resume()
        self.assertEqual(out["run_status"], "DEFERRED_RETRY_AFTER")
        self.assertEqual(len(data_calls(self.fake)), 1)
        self.assertEqual(self.deadline(), expected)
        self.clock.set(expected + timedelta(seconds=1))
        out = self.resume()
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertGreaterEqual(self.fake.sent_at[1], expected)
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")
        return out

    def test_crash_during_archival_keeps_the_deadline(self):
        self.setup_window()
        self.fake.push(limited(429, str(self.DELAY)))
        with mock.patch.object(ResponseArchive, "store", side_effect=KeyboardInterrupt):
            out = self.collect()
        self.assertEqual(out["run_status"], "INTERRUPTED")
        self.assertEqual(self.deadline(), self.fake.sent_at[0] + timedelta(seconds=self.DELAY))   # committed first
        self._assert_deadline_holds()

    def test_failure_during_the_ledger_update_keeps_the_deadline(self):
        self.setup_window()
        self.fake.push(limited(503, str(self.DELAY)))
        with mock.patch.object(Checkpoint, "finalize_attempt", side_effect=sqlite3.OperationalError("disk I/O error")):
            out = self.collect()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        out = self._assert_deadline_holds()
        with self.cp() as cp:
            first = cp.con.execute("SELECT classification FROM attempts ORDER BY attempt_id").fetchone()[0]
        self.assertEqual(first, "RECOVERED_TRANSIENT")

    def test_failure_during_deadline_persistence_is_recovered_from_the_archive(self):
        self.setup_window()
        self.fake.push(limited(429, str(self.DELAY)))
        with mock.patch.object(api_client, "apply_retry_after", side_effect=sqlite3.OperationalError("database is locked")):
            out = self.collect()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        self.assertIsNone(self.deadline())                            # nothing committed ...
        with self.cp() as cp:
            self.assertEqual(len(cp.unresolved_attempts()), 1)       # ... but the attempt stays reserved
        self._assert_deadline_holds()                                 # recovery re-applies it from the sidecar

    def test_lost_deadline_row_is_restored_from_the_ledger(self):
        self.setup_window()
        self.fake.push(limited(429, str(self.DELAY)))
        self.collect()
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("DELETE FROM meta WHERE key=?", (RETRY_NOT_BEFORE_KEY,))
        out = self.resume()
        self.assertEqual(out["recovery"]["deadlines_restored"], 1)
        self.assertEqual(out["run_status"], "DEFERRED_RETRY_AFTER")
        self._assert_deadline_holds()

    def test_earlier_deadline_never_replaces_a_later_one(self):
        self.setup_window()
        self.fake.push(limited(429, str(self.DELAY)))
        self.collect()
        expected = self.deadline()
        self.clock.set(expected - timedelta(seconds=60))              # inline wait; the next answer asks for less
        self.fake.push(limited(429, "10"))
        self.resume()
        self.assertGreaterEqual(self.deadline(), expected)


class BoundedRetryTests(DeadlineMixin, unittest.TestCase):
    def test_retries_per_invocation_are_bounded_and_long_backoff_is_deferred(self):
        self.setup_window()
        per = 1 + self.ctx.cfg.network["max_retries"]
        self.fake.push(*[RawResponse(503, [], b"busy", 5)] * per)
        out = self.collect()
        self.assertEqual(len(data_calls(self.fake)), per)
        self.assertEqual(out["run_status"], "PENDING_WORK_REMAINS")
        self.assertTrue(all(s <= self.ctx.cfg.network["max_inline_retry_wait_sec"] for s in self.clock.slept))


if __name__ == "__main__":
    unittest.main()
