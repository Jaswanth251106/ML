"""J. Durable request-budget accounting (M2 correction, Codex defect 1).

Codex found that a request could be sent before it was charged: the ledger row was written after
the response, so a crash in between lost the charge and a one-request budget could send twice.
Every attempt is now reserved in SQLite and committed before it is sent. These tests inject a
fault (``KeyboardInterrupt``, which the collector treats like an operator kill) at each point of
an attempt's life and check, end to end through ``cmd_collect`` / ``cmd_discover``:

- how many requests actually reached the (fake) source;
- what the ledger charges;
- what recovery makes of the attempt on the next start;
- that a one-request budget never yields a second transmission.

Nothing touches the network: the transport is ``FakeWris`` and time is ``FakeClock``.
"""
from __future__ import annotations

import contextlib
import unittest
from datetime import date
from unittest import mock

from level1_groundwater.src import collector as col
from level1_groundwater.src.checkpoint import RESERVED, UNCERTAIN, BudgetLimitReached, Checkpoint
from level1_groundwater.src.response_archive import ResponseArchive
from level1_groundwater.src.transport import RawResponse

from .fakes import FakeClock, data_calls, series
from .helpers import KEY, CollectorMixin
from .test_g_workspace import masters


def _interrupt(*_a, **_k):
    raise KeyboardInterrupt


class FaultPoints:
    """Each method installs one fault for the next collection and returns a context manager."""

    @staticmethod
    def before_reservation(t):
        return mock.patch.object(Checkpoint, "reserve_attempt", side_effect=KeyboardInterrupt)

    @staticmethod
    def after_reservation_before_transmission(t):
        t.ctx.transport = _interrupt                     # killed before the request leaves
        return contextlib.nullcontext()

    @staticmethod
    def during_transmission(t):
        fake = t.fake

        def send_then_die(req):
            fake(req)                                    # the request reached the source
            raise KeyboardInterrupt                      # but the response was never read
        t.ctx.transport = send_then_die
        return contextlib.nullcontext()

    @staticmethod
    def after_receipt_before_archival(t):
        return mock.patch.object(ResponseArchive, "store", side_effect=KeyboardInterrupt)

    @staticmethod
    def during_archival(t):
        original = ResponseArchive.paths_for

        def body_only(archive, *, kind, window_id, page, request, response, requested_utc, uid=None,
                      received_utc=None):
            body_p, _meta_p = original(archive, kind, window_id, uid)
            body_p.parent.mkdir(parents=True, exist_ok=True)
            body_p.write_bytes(response.body or b"")      # body written, sidecar not yet
            raise KeyboardInterrupt
        return mock.patch.object(ResponseArchive, "store", body_only)

    @staticmethod
    def before_final_update(t):
        return mock.patch.object(Checkpoint, "finalize_attempt", side_effect=KeyboardInterrupt)


# (fault, requests that reach the source, ledger classification after recovery)
CASES = [
    ("before_reservation", 0, None),
    ("after_reservation_before_transmission", 0, UNCERTAIN),
    ("during_transmission", 1, UNCERTAIN),
    ("after_receipt_before_archival", 1, UNCERTAIN),
    ("during_archival", 1, UNCERTAIN),
    ("before_final_update", 1, "RECOVERED_OK"),
]


class AttemptFaultInjectionTests(CollectorMixin, unittest.TestCase):
    page_size = 10

    def _setup(self, budget):
        self.clock = FakeClock()
        self.make({KEY: series(5, date(2024, 1, 3))}, budget=budget, clock=self.clock)
        self.plan()

    def _fault_run(self, point):
        with getattr(FaultPoints, point)(self):
            out = self.collect()
        self.ctx.transport = self.fake
        return out

    def _ledger(self):
        with self.cp() as cp:
            return [dict(r) for r in cp.con.execute("SELECT * FROM attempts ORDER BY attempt_id")]

    def test_every_fault_point_is_charged_and_recovered(self):
        for point, sent, recovered_as in CASES:
            with self.subTest(fault=point):
                self._setup(budget=30)
                out = self._fault_run(point)
                self.assertEqual(out["run_status"], "INTERRUPTED")
                self.assertEqual(len(data_calls(self.fake)), sent)
                ledger = self._ledger()
                charged = 0 if point == "before_reservation" else 1
                self.assertEqual(len(ledger), charged)                    # charged iff reserved
                if charged:
                    self.assertEqual(ledger[0]["classification"], RESERVED)   # nothing pretends to know the outcome
                    self.assertGreaterEqual(charged, sent)                # never sent without a charge
                self.clock.advance(self.ctx.cfg.network["uncertain_attempt_cooldown_sec"] + 1)
                out = self.collect(command="resume")
                ledger = self._ledger()
                if recovered_as:
                    self.assertEqual(ledger[0]["classification"], recovered_as)
                    self.assertEqual(out["ledger_reconciled"], 1)
                self.assertEqual(out["run_status"], "COMPLETED")
                self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
                self.assertEqual(len(ledger), charged + 1)                # the interrupted attempt is never refunded
                self.assertEqual(len(data_calls(self.fake)), sent + 1)
                self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_one_request_budget_never_transmits_twice(self):
        for point, sent, _ in CASES:
            with self.subTest(fault=point):
                self._setup(budget=1)
                self._fault_run(point)
                self.clock.advance(self.ctx.cfg.network["uncertain_attempt_cooldown_sec"] + 1)
                out = self.collect(command="resume")
                total = len(data_calls(self.fake))
                self.assertLessEqual(total, 1)
                with self.cp() as cp:
                    self.assertLessEqual(cp.requests_used(), 1)
                if point == "before_reservation":                       # nothing was charged: the one request is still available
                    self.assertEqual((total, out["run_status"]), (1, "COMPLETED"))
                else:
                    self.assertEqual((total, out["run_status"]), (sent, "BUDGET_EXHAUSTED"))
                    self.assertEqual(out["requests_this_invocation"], 0)

    def test_uncertain_attempt_defers_the_resume_until_its_cooldown(self):
        self._setup(budget=30)
        self._fault_run("during_transmission")
        reserved_at = self.fake.sent_at[0]
        out = self.collect(command="resume")
        self.assertEqual(out["run_status"], "DEFERRED_RETRY_AFTER")
        self.assertEqual(len(data_calls(self.fake)), 1)
        self.clock.advance(self.ctx.cfg.network["uncertain_attempt_cooldown_sec"] + 1)
        self.collect(command="resume")
        cooldown = self.ctx.cfg.network["uncertain_attempt_cooldown_sec"]
        self.assertGreaterEqual((self.fake.sent_at[1] - reserved_at).total_seconds(), cooldown)


class LedgerReservationTests(CollectorMixin, unittest.TestCase):
    def test_reservation_refuses_at_the_limit_and_inserts_nothing(self):
        self.make()
        self.plan()
        row = dict(run_id=None, source_id="s", kind="data", window_id="w", page=0, method="POST", url="https://x",
                   query_json="{}", json_body=None, requested_utc="2026-12-02T10:00:00.000000Z", parser_version="p")
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp:
            self.assertEqual(cp.reserve_attempt(1, attempt_uid="a1", **row), 1)
            with self.assertRaises(BudgetLimitReached):
                cp.reserve_attempt(1, attempt_uid="a2", **row)
            self.assertEqual(cp.requests_used(), 1)
            self.assertEqual([r["attempt_uid"] for r in cp.unresolved_attempts()], ["a1"])

    def test_invocation_cap_counts_reservations(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan()
        out = self.collect(max_requests=2)
        self.assertEqual((out["run_status"], len(data_calls(self.fake))), ("BUDGET_EXHAUSTED", 2))
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 2)


class DiscoveryBudgetTests(CollectorMixin, unittest.TestCase):
    """Discovery, agency discovery and the OpenAPI probe use the same reservation path."""

    def _setup(self, budget):
        self.clock = FakeClock()
        self.make(masters=masters(), budget=budget, clock=self.clock)

    def _kill_after_send_on(self, nth):
        fake, n = self.fake, {"i": 0}

        def transport(req):
            n["i"] += 1
            resp = fake(req)
            if n["i"] == nth:
                raise KeyboardInterrupt
            return resp
        self.ctx.transport = transport

    def test_state_discovery_interrupted_then_budget_holds(self):
        self._setup(budget=1)
        self._kill_after_send_on(1)
        with self.assertRaises(KeyboardInterrupt):
            col.cmd_discover(self.ctx, ["Tamil Nadu"], [], None)
        self.ctx.transport = self.fake
        self.clock.advance(self.ctx.cfg.network["uncertain_attempt_cooldown_sec"] + 1)
        out = col.cmd_discover(self.ctx, ["Tamil Nadu"], [], None)
        self.assertEqual(out["run_status"], "BUDGET_EXHAUSTED")
        self.assertEqual(out["recovery"]["ledger"]["uncertain"], 1)
        self.assertEqual((len(self.fake.calls), out["requests_used"]), (1, 1))

    def test_agency_discovery_interrupted_is_charged(self):
        self._setup(budget=3)
        self._kill_after_send_on(3)                       # StateList, getDistrictbyState, AgencyListInAnyCase
        with self.assertRaises(KeyboardInterrupt):
            col.cmd_discover(self.ctx, ["Tamil Nadu"], ["COIMBATORE"], None)
        self.ctx.transport = self.fake
        self.clock.advance(self.ctx.cfg.network["uncertain_attempt_cooldown_sec"] + 1)
        out = col.cmd_discover(self.ctx, ["Tamil Nadu"], ["COIMBATORE"], None)
        self.assertEqual(out["run_status"], "BUDGET_EXHAUSTED")
        self.assertEqual((len(self.fake.calls), out["requests_used"]), (3, 3))

    def test_openapi_probe_uses_the_budget(self):
        self._setup(budget=1)
        out = col.cmd_discover(self.ctx, [], [], None, include_openapi=True)
        self.assertEqual(out["run_status"], "BUDGET_EXHAUSTED")
        self.assertEqual((len(self.fake.calls), out["requests_used"]), (1, 1))

    def test_redirect_is_one_charged_attempt_and_never_followed(self):
        self.clock = FakeClock()
        self.make({KEY: series(5, date(2024, 1, 3))}, budget=1, clock=self.clock)
        col.cmd_plan(self.ctx, [], [], [], ["Tamil Nadu|COIMBATORE|CGWB"], "2024-01-01", "2024-01-31", True, False)
        self.fake.push(RawResponse(302, [("Location", "http://evil.example/x")], b"", 3))
        out = col.cmd_collect(self.ctx, "sample", None, {}, None, False)
        self.assertEqual(out["run_status"], "STOPPED_BLOCKED")
        self.assertEqual(col.RUN_EXIT[out["run_status"]], col.EXIT_REVIEW)
        self.assertEqual(len(self.fake.calls), 1)
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 1)
            self.assertEqual(cp.con.execute("SELECT classification FROM attempts").fetchone()[0], "REDIRECT")
        self.assertEqual(self.windows()[0]["status"], "REVIEW_REQUIRED")
        out = col.cmd_collect(self.ctx, "resume", None, {}, None, False)
        self.assertEqual(len(self.fake.calls), 1)          # nothing runnable, nothing sent


if __name__ == "__main__":
    unittest.main()
