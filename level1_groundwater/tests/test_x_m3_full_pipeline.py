"""Group X: the complete M3 pipeline offline (ADR-0014): phases A-D, the collector integration, recovery.

Everything runs through the real operator command (``m3_collect.main``) and the real M2 Revision 7
collector against the offline fake India-WRIS (``FakeWris``) in a temporary workspace under ``logs/``.
The live gate is opened with ``mock.patch`` only (as in group W); the production refusal is tested too.
The real ``data/`` tree is guarded for the whole module.
"""
from __future__ import annotations

import csv
import json
import socket
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

from level1_groundwater import collect_groundwater as cg
from level1_groundwater import m3_collect as mc
from level1_groundwater.src import collector as col
from level1_groundwater.src import m3_data as dat
from level1_groundwater.src import m3_gate as gate
from level1_groundwater.src import m3_planning as mp
from level1_groundwater.src import m3_recovery as recov
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.transport import RawResponse

from .fakes import FakeWris, rec
from .m3_support import PROJECT_OK, DataTreeGuard, active_record
from .test_w_m3_integration import APPROVAL, PLENTY, Usage, VCase, masters

GUARD = DataTreeGuard()


def setUpModule():
    GUARD.start()


def tearDownModule():
    GUARD.check()


ALPHA = ("ALPHA", "NORTH", "CGWB")
BETA = ("BETA", "NORTH", "CGWB")


def fixture_data() -> dict:
    """Alpha/North: telemetric readings in August, manual in October, two in September.
    Beta/North: readings only in September (so its probe months are empty)."""
    a = [rec("T001", f"2026-08-{d:02d}T06:00:00", -3.5 - d / 100, state="Alpha", district="North",
             mode="Telemetric", unit="m") for d in range(1, 7)]
    a += [rec("M001", f"2026-10-{d:02d}T10:00:00", "-12.40", state="Alpha", district="North", mode="Manual",
              dtype="GWL", unit="m bgl") for d in (5, 15, 25)]
    a += [rec("T001", "2026-09-10T06:00:00", -3.9, state="Alpha", district="North", unit="m"),
          rec("T001", "2026-09-11T06:00:00", -3.95, state="Alpha", district="North", unit="m")]
    b = [rec("B001", f"2026-09-{d:02d}T08:00:00", -7.0, state="Beta", district="North", mode="Manual", unit="m")
         for d in (2, 9, 16, 23)]
    return {ALPHA: a, BETA: b}


class XCase(VCase):
    def setUp(self):
        super().setUp()
        self.fake = FakeWris(data=fixture_data(), masters=masters())
        self.fake.clock = self.clock
        self.data_records: list[dict] = []

    # ------------------------------------------------------------------ helpers
    def discovery_done(self):
        self.phase_a_done()
        self.save(self.record_a(), self.record_b())
        self.discover("B", "M3-B-T", 10)
        code, out = self.discover("B", "M3-B-T", 10)
        self.assertEqual(code, mc.EXIT_OK, out)

    def spec(self, probe=None, **kw) -> dict:
        return {"source": dat.REGISTRY, "start": "2026-08-01", "end": "2026-10-31", "states": [], "district_ids": [],
                "probe_months": probe, "revisit_round": "R00", **kw}

    def record_data(self, aid, phase, spec, cap=30, per_run=None, checkpoint=None, profile=None) -> dict:
        prof = profile or self.ws.cfg.profile("collection")
        scope = dat.build_scope(spec, self.ws.cfg, prof.checkpoint_path, prof.raw_dir, self.clock.utcnow())
        r = active_record(aid, phase, checkpoint or prof.checkpoint_path, cap, per_run or cap, ["data"],
                          scope_id=scope["scope_id"])
        r["scope"]["manifest"] = scope["spec"]
        r["record_sha256"] = gate.record_sha256(r)
        self.data_records = [x for x in self.data_records if x["authorization_id"] != aid] + [r]
        self.save(self.record_a(), self.record_b(), *self.data_records)
        return r

    def plan(self, aid, *extra):
        code, out = self.run_cli("plan", "--authorization-id", aid, *extra)
        self.assertEqual(code, mc.EXIT_OK, out)
        return out

    def collect(self, phase, aid, n=20, *extra, **env_kw):
        return self.run_cli("collect", "--phase", phase, "--authorization-id", aid, "--max-requests", str(n),
                            *APPROVAL, *extra, **env_kw)

    def data_calls(self, state=None, start=None):
        return [c for c in self.fake.calls if "Ground%20Water%20Level" in c.url
                and (state is None or c.query["stateName"] == state)
                and (start is None or c.query["startdate"] == start)]

    def windows(self, checkpoint=None) -> dict:
        with Checkpoint(checkpoint or self.cp, readonly=True) as cp:
            return {(r["state_name"], r["start_date"]): dict(r) for r in cp.con.execute("SELECT * FROM windows")}

    def run_attempts(self, run_id, checkpoint=None) -> int:
        with Checkpoint(checkpoint or self.cp, readonly=True) as cp:
            return cp.con.execute("SELECT COUNT(*) FROM attempts WHERE run_id=?", (run_id,)).fetchone()[0]

    def phase_c_done(self):
        self.discovery_done()
        self.record_data("M3-C-T", "C", self.spec(probe=[8]))
        self.plan("M3-C-T")
        self.collect("C", "M3-C-T")
        code, out = self.collect("C", "M3-C-T")             # independent confirmation of the empty probes
        self.assertEqual(code, mc.EXIT_OK, out)
        return out

    def phase_d_done(self):
        self.phase_c_done()
        self.record_data("M3-D-T", "D", self.spec())
        self.plan("M3-D-T")
        self.collect("D", "M3-D-T")
        code, out = self.collect("D", "M3-D-T")
        self.assertEqual(code, mc.EXIT_OK, out)
        return out


# ============================================================================= production stays closed
class ProductionGateTests(XCase):
    integration = False

    def test_production_flag_refuses_every_data_invocation_before_any_transport(self):
        self.save(active_record("M3-C-T", "C", self.cp, 10, 10, ["data"], scope_id="0" * 64))
        code, out = self.collect("C", "M3-C-T", 5)
        self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertIn("BLOCKED_BY_M2_INTEGRATION", " ".join(out["reasons"]))
        self.assertEqual((self.fake.calls, self.factory_calls), ([], 0))
        self.assertFalse(self.cp.exists())
        self.assertFalse(gate.M2_GATE_INTEGRATION)
        self.assertTrue(mc.collector_integration_applied())


# ============================================================================= IR-1: authorization and budget
class DataAuthorizationTests(XCase):
    def test_missing_draft_closed_and_revoked_authorizations_block_data_requests(self):
        self.discovery_done()
        sent = len(self.fake.calls)
        code, out = self.collect("D", "M3-D-NONE", 5)
        self.assertEqual(code, mc.EXIT_REFUSED)
        self.assertIn("not recorded in the durable register", " ".join(out["reasons"]))
        r = self.record_data("M3-D-T", "D", self.spec())
        self.plan("M3-D-T")
        for status in (gate.DRAFT, gate.REVOKED, gate.CLOSED):     # CLOSED = an expired/ended authorization
            with self.subTest(status):
                x = {**r, "status": status}
                x["record_sha256"] = gate.record_sha256(x)
                self.save(self.record_a(), self.record_b(), x)
                code, out = self.collect("D", "M3-D-T", 5)
                self.assertEqual(code, mc.EXIT_REFUSED, out)
                self.assertIn(f"is {status}, not ACTIVE", " ".join(out["reasons"]))
        self.assertEqual(len(self.fake.calls), sent)

    def test_missing_or_invalid_request_limit_never_means_unlimited(self):
        self.discovery_done()
        self.record_data("M3-D-T", "D", self.spec())
        self.plan("M3-D-T")
        sent = len(self.fake.calls)
        for argv in ([], ["--max-requests", "0"], ["--max-requests", "-3"], ["--max-requests", "31"]):
            with self.subTest(argv=argv):
                code, out = self.run_cli("collect", "--phase", "D", "--authorization-id", "M3-D-T", *argv, *APPROVAL)
                self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertEqual(len(self.fake.calls), sent)

    def test_exhausted_budget_blocks_retries_and_the_next_invocation(self):
        self.discovery_done()
        self.record_data("M3-D-T", "D", self.spec(), cap=3, per_run=3)
        self.plan("M3-D-T")
        busy = RawResponse(503, [("Content-Type", "application/json")], b'{"message":"busy"}', 3)
        self.fake.push(*([busy] * 10))
        code, out = self.collect("D", "M3-D-T", 3)
        self.assertEqual(out["status"], "BUDGET_EXHAUSTED", out)
        with Checkpoint(self.cp, readonly=True) as cp:
            tagged = cp.con.execute("SELECT COUNT(*) FROM attempts a JOIN runs r ON a.run_id=r.run_id "
                                    "WHERE r.command='m3-D:M3-D-T'").fetchone()[0]
        self.assertEqual(tagged, 3, "every attempt, retries included, is charged to the authorization")
        self.assertEqual(len(self.data_calls()), 3)
        code, out = self.collect("D", "M3-D-T", 1)
        self.assertEqual(code, mc.EXIT_REFUSED)
        self.assertIn("budget insufficient", " ".join(out["reasons"]))
        self.assertEqual(len(self.data_calls()), 3)

    def test_m2_sample_checkpoint_and_budget_are_never_reused(self):
        self.discovery_done()
        sample = self.ws.cfg.profile("sample").checkpoint_path
        self.record_data("M3-D-T", "D", self.spec(), checkpoint=sample)
        code, out = self.collect("D", "M3-D-T", 5)
        self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertIn("names checkpoint", " ".join(out["reasons"]))
        self.assertEqual(self.data_calls(), [])

    def test_a_changed_scope_needs_a_new_authorization(self):
        self.discovery_done()
        r = self.record_data("M3-D-T", "D", self.spec(states=["Alpha"]))
        r["scope"]["manifest"] = {**r["scope"]["manifest"], "states": []}     # widen the scope, keep the old id
        r["record_sha256"] = gate.record_sha256(r)
        self.save(self.record_a(), self.record_b(), r)
        self.plan("M3-D-T")
        code, out = self.collect("D", "M3-D-T", 5)
        self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertIn("!= authorized scope", " ".join(out["reasons"]))
        self.assertEqual(self.data_calls(), [])

    def test_disk_space_failure_blocks_before_any_request(self):
        self.discovery_done()
        self.record_data("M3-D-T", "D", self.spec())
        self.plan("M3-D-T")
        self.disk = lambda p: Usage(10 ** 13, 10 ** 13 - 4096, 4096)
        code, out = self.collect("D", "M3-D-T", 5)
        self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertIn("disk preflight did not pass", " ".join(out["reasons"]))
        self.assertEqual(self.data_calls(), [])

    def test_unregistered_scope_windows_are_refused_until_plan(self):
        self.discovery_done()
        self.record_data("M3-D-T", "D", self.spec())
        code, out = self.collect("D", "M3-D-T", 5)
        self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertIn("not registered", " ".join(out["reasons"]))
        code, out = self.run_cli("plan", "--authorization-id", "M3-D-T",
                                 project_cfg={"current_milestone": "M3", "milestones": [
                                     {"id": "M2", "status": "COMPLETED"}, {"id": "M3", "status": "NOT STARTED"}]})
        self.assertEqual(code, mc.EXIT_REFUSED, out)


# ============================================================================= the old collector CLI
class CollectorBypassTests(XCase):
    def test_old_cli_collection_profile_cannot_send_with_m3_in_progress_and_the_flag(self):
        self.ws.set_m3("IN PROGRESS")
        for argv in (["start", "--profile", "collection", "--authorize-m3", "--max-requests", "5"],
                     ["resume", "--profile", "collection", "--authorize-m3", "--max-requests", "5"],
                     ["start", "--profile", "collection", "--authorize-m3"],
                     ["discover", "--profile", "collection", "--authorize-m3", "--max-requests", "5"]):
            with self.subTest(argv=argv):
                code = cg.main(argv + ["--config", str(self.ws.config_path)], transport=self.fake,
                               sleep=self.clock.sleep, today=date(2026, 12, 3), project_config=self.ws.project_cfg)
                self.assertEqual(code, col.EXIT_REFUSED)
        self.assertEqual(self.fake.calls, [])

    def test_each_layer_refuses_on_its_own(self):
        # _client (the last layer before WrisClient) refuses an M3 profile without a decision, even with a limit
        self.ws.set_m3("IN PROGRESS")
        prof = self.ws.cfg.profile("collection")
        ctx = col.Context(self.ws.cfg, prof, transport=self.fake, project_config=self.ws.project_cfg)
        prof.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        with Checkpoint(prof.checkpoint_path, profile="collection") as cp:
            run_id = cp.start_run("t", "collection", "", "", "", {})
            for mr in (None, 5, 10 ** 9):
                with self.subTest(max_requests=mr), self.assertRaisesRegex(col.Refused, "IR-1"):
                    col._client(ctx, cp, run_id, mr)
        # a non-M3 profile without a positive cumulative budget is refused too (no per-invocation-only budget)
        nob = col.Context(self.ws.cfg, col.Profile(**{**prof.__dict__, "name": "other", "request_budget": None,
                                                      "requires_m3_authorization": False}), transport=self.fake)
        with Checkpoint(prof.checkpoint_path, profile="collection") as cp, \
                self.assertRaisesRegex(col.Refused, "no positive cumulative request_budget"):
            col._client(nob, cp, 1, 1000)
        # IR-2: discovery for an M3 profile is refused by name, before any client is considered
        with self.assertRaisesRegex(col.Refused, "IR-2"):
            col.cmd_discover(ctx, [], [], 5, authorize_m3=True)
        self.assertEqual(self.fake.calls, [])

    def test_forged_or_mismatched_decisions_never_build_a_client(self):
        self.discovery_done()
        prof = self.ws.cfg.profile("collection")
        good = gate.GateDecision(allowed=True, reasons=(), phase="D", authorization_id="X", checkpoint=str(self.cp),
                                 run_tag="m3-D:X", max_sendable=3, checkpoint_ceiling=99, scope_id=gate.scope_hash(["w1"]),
                                 authorized_window_ids=("w1",))
        bad = {"not allowed": good.__class__(**{**good.as_dict(), "allowed": False, "reasons": ("x",)}),
               "discovery phase": good.__class__(**{**good.as_dict(), "phase": "A"}),
               "no budget": good.__class__(**{**good.as_dict(), "max_sendable": 0}),
               "other checkpoint": good.__class__(**{**good.as_dict(), "checkpoint": str(self.cp) + ".other"}),
               "scope hash": good.__class__(**{**good.as_dict(), "authorized_window_ids": ("w1", "w2")}),
               "duck-typed": type("D", (), dict(good.as_dict()))()}
        for label, d in bad.items():
            with self.subTest(label):
                ctx = col.Context(self.ws.cfg, prof, transport=self.fake, m3_decision=d, project_status=PROJECT_OK)
                with self.assertRaises(col.Refused):
                    col.cmd_collect(ctx, "start", None, {"window_ids": ["w1"]}, None, False, authorize_m3=True)
        ctx = col.Context(self.ws.cfg, prof, transport=self.fake, m3_decision=good, project_status=PROJECT_OK)
        with self.assertRaises(col.Refused):            # a window outside the authorized scope
            col.cmd_collect(ctx, "start", None, {"window_ids": ["w2"]}, None, False, authorize_m3=True)
        with self.assertRaises(col.Refused):            # no window selection at all
            col.cmd_collect(ctx, "start", None, {}, None, False, authorize_m3=True)
        self.assertEqual(self.data_calls(), [])

    def test_date_policy_refuses_running_month_future_and_pre_2020_ranges(self):
        now = self.clock.utcnow()
        for spec in (self.spec(end="2026-12-01"), self.spec(end="2027-01-31"), self.spec(start="2019-12-01")):
            with self.subTest(spec=(spec["start"], spec["end"])):
                with self.assertRaises(dat.ScopeError):
                    dat.normalise_spec(spec, now)
        self.assertEqual(dat.normalise_spec(self.spec(end=None), now)["end"], "2026-11-30")
        self.ws.set_m3("IN PROGRESS")
        ctx = col.Context(self.ws.cfg, self.ws.cfg.profile("collection"), transport=self.fake,
                          project_config=self.ws.project_cfg, utc_clock=self.clock.utcnow, today=date(2026, 12, 3))
        with self.assertRaises(col.Refused):
            col.cmd_plan(ctx, [], [], [], [], None, "2026-12-02", False, True, True)
        with self.assertRaises(col.Refused):
            col.cmd_plan(ctx, [], [], [], [], "2019-06-01", None, False, True, True)
        with self.assertRaises(dat.ScopeError):     # a window list ending after yesterday
            dat.normalise_spec({"source": dat.WINDOW_LIST, "origin": "REVISIT", "revisit_round": "R01",
                                "evidence_sha256": "a" * 64,
                                "windows": [["Alpha", "North", "CGWB", "2026-12-01", "2026-12-05"]]}, now)
        self.assertEqual(self.fake.calls, [])


# ============================================================================= phases C and D end to end
class PipelineTests(XCase):
    def test_phase_c_probes_establish_availability_from_archived_evidence_only(self):
        self.discovery_done()
        self.record_data("M3-C-T", "C", self.spec(probe=[8]))
        code, out = self.run_cli("scope", "--phase", "C", "--start", "2026-08-01", "--end", "2026-10-31",
                                 "--probe-months", "8")
        self.assertEqual((code, out["windows"], out["triples"]), (mc.EXIT_OK, 4, 2), out)
        self.assertEqual(out["execution"], mc.OFFLINE_DRY_RUN)
        self.plan("M3-C-T")
        fake = self.fake

        def beta_errors(req):                     # the source answers Beta's probes with an application error
            if "Ground%20Water%20Level" in req.url and req.query["stateName"] == "Beta":
                fake.calls.append(req)
                return FakeWris.ok({"statusCode": 400, "message": "Bad request", "data": None})
            return fake(req)
        code, out = self.collect("C", "M3-C-T", transport_factory=lambda cfg: beta_errors)
        self.assertNotEqual(code, mc.EXIT_OK, out)
        code, av = self.run_cli("availability", "--authorization-id", "M3-C-T")
        t = {x["state"]: x for x in av["triples"]}
        self.assertEqual(t["Alpha"]["availability"], dat.A_AVAILABLE)
        self.assertIn(t["Beta"]["availability"], (dat.A_UNRESOLVED, dat.A_UNDETERMINED),
                      "a failed response is never read as 'no data'")
        self.assertTrue(t["Beta"]["unresolved_probes"])
        code, out = self.collect("C", "M3-C-T", 20, "--requeue-failed")
        self.assertEqual(code, mc.EXIT_OK, out)
        code, av = self.run_cli("availability", "--authorization-id", "M3-C-T")
        t = {x["state"]: x for x in av["triples"]}
        self.assertEqual(t["Beta"]["availability"], dat.A_NONE_IN_PROBES)
        a = t["Alpha"]["observed"]
        self.assertEqual(a["acquisition_modes"], {"Manual": 3, "Telemetric": 6})
        self.assertEqual(a["units"], {"m": 6, "m bgl": 3})
        self.assertEqual((a["first_data_time"], a["last_data_time"]), ("2026-08-01T06:00:00", "2026-10-25T10:00:00"))
        self.assertEqual(a["stations_by_mode"], {"Manual": 1, "Telemetric": 1})
        self.assertEqual(self.data_calls(start="2026-09-01"), [], "September is not a probe month")
        self.assertEqual(av["execution"], mc.OFFLINE_DRY_RUN)

    def test_phase_d_completes_without_re_requesting_probes_and_reports_reconcile_with_the_ledger(self):
        self.phase_c_done()
        probe_calls = len(self.data_calls())
        self.record_data("M3-D-T", "D", self.spec())
        self.plan("M3-D-T")
        code, out = self.collect("D", "M3-D-T")
        r = json.loads(Path(next(p for p in out["report"] if p.endswith(".json"))).read_text(encoding="utf-8"))
        self.assertEqual(r["requests"]["executed_this_run"], self.run_attempts(r["run_id"]))
        self.assertEqual(r["execution"], mc.LIVE)
        new = self.data_calls()[probe_calls:]
        self.assertEqual(sorted({c.query["startdate"] for c in new}), ["2026-09-01"], "probe windows reused")
        code, out = self.collect("D", "M3-D-T")
        self.assertEqual(code, mc.EXIT_OK, out)
        w = self.windows()
        self.assertEqual({k: v["status"] for k, v in w.items()},
                         {("Alpha", "2026-08-01"): "VERIFIED_COMPLETE", ("Alpha", "2026-09-01"): "VERIFIED_COMPLETE",
                          ("Alpha", "2026-10-01"): "VERIFIED_COMPLETE", ("Beta", "2026-08-01"): "VERIFIED_EMPTY",
                          ("Beta", "2026-09-01"): "VERIFIED_COMPLETE", ("Beta", "2026-10-01"): "VERIFIED_EMPTY"})
        code, st = self.run_cli("status")
        usage = {a["authorization_id"]: a for a in st["authorizations"]}
        with Checkpoint(self.cp, readonly=True) as cp:
            for aid, tag in (("M3-C-T", "m3-C:M3-C-T"), ("M3-D-T", "m3-D:M3-D-T")):
                n = cp.con.execute("SELECT COUNT(*) FROM attempts a JOIN runs r ON a.run_id=r.run_id WHERE r.command=?",
                                   (tag,)).fetchone()[0]
                self.assertEqual(usage[aid]["used"], n)
        self.assertEqual(st["missing_reports"]["M3-D-T"], [])
        self.assertEqual(st["missing_reports"]["M3-C-T"], [])

    def test_verified_export_keeps_manual_and_telemetric_source_values_and_provenance(self):
        self.phase_d_done()
        code, out = self.run_cli("verify")
        self.assertEqual((code, out["status"]), (mc.EXIT_OK, "PASS"), out)
        code, out = self.run_cli("export")
        self.assertEqual((code, out["status"]), (mc.EXIT_OK, "PASS"), out)
        proc = Path(self.ws.cfg.profile("collection").processed_dir)
        def rows(mode):
            with open(proc / f"observations_{mode}.csv", encoding="utf-8") as f:
                return list(csv.DictReader(f))
        manual, tele = rows("manual"), rows("telemetric")
        self.assertEqual(sorted({r["source_station_code"] for r in manual}), ["B001", "M001"])
        self.assertEqual({r["source_station_code"] for r in tele}, {"T001"})
        m = next(r for r in manual if r["source_station_code"] == "M001")
        self.assertEqual((m["value_text"], m["unit"], m["acquisition_mode"], m["data_time_original"]),
                         ("-12.40", "m bgl", "Manual", "2026-10-05T10:00:00"))
        self.assertTrue(all(r["source_attempt_uid"] and r["source_body_sha256"] for r in manual + tele))
        self.assertEqual(len(manual) + len(tele), 3 + 4 + 8)
        meta = json.loads(Path(out["dataset_metadata"]).read_text(encoding="utf-8"))
        self.assertIn("never assumed", meta["units"])
        code, cov = self.run_cli("coverage", "--read-archive")
        c = cov["coverage"]
        self.assertEqual(c["claim"], dat.NO_NATIONWIDE_CLAIM)
        self.assertTrue(any("reference state/UT" in x for x in c["claim_reasons"]))
        self.assertEqual(c["acquisition_modes_by_state"]["Alpha"], {"Manual": 3, "Telemetric": 8})
        self.assertEqual(c["failed_and_unresolved_windows"], [])

    def test_interrupted_collection_resumes_without_repeats_and_charges_the_interrupted_request(self):
        self.discovery_done()
        self.record_data("M3-D-T", "D", self.spec())
        self.plan("M3-D-T")
        fake, seen = self.fake, []

        def flaky(req):
            if "Ground%20Water%20Level" in req.url:
                seen.append(req)
                if len(seen) == 2:
                    raise KeyboardInterrupt
            return fake(req)
        code, out = self.collect("D", "M3-D-T", transport_factory=lambda cfg: flaky)
        self.assertEqual(out["status"], "INTERRUPTED", out)
        self.assertTrue(out["report"])
        with Checkpoint(self.cp, readonly=True) as cp:
            reserved = cp.con.execute("SELECT COUNT(*) FROM attempts WHERE classification='RESERVED'").fetchone()[0]
        self.assertEqual(reserved, 1, "the interrupted request stays charged")
        done_before = {k for k, v in self.windows().items() if v["status"].startswith("VERIFIED")}
        calls_before = {k: len(self.data_calls(*k)) for k in done_before}
        self.clock.advance(1000)                                        # past the uncertain-attempt cooldown
        for _ in range(3):
            code, out = self.collect("D", "M3-D-T")
        self.assertEqual(code, mc.EXIT_OK, out)
        with Checkpoint(self.cp, readonly=True) as cp:
            self.assertEqual(cp.con.execute("SELECT COUNT(*) FROM attempts WHERE classification='RESERVED'")
                             .fetchone()[0], 0)
            self.assertEqual(cp.con.execute("SELECT COUNT(*) FROM attempts WHERE classification='UNCERTAIN'")
                             .fetchone()[0], 1)
        self.assertTrue(done_before, "the first window finished before the interruption")
        self.assertEqual({k: len(self.data_calls(*k)) for k in done_before}, calls_before,
                         "verified windows are never requested again on resume")
        self.assertTrue(all(v["status"].startswith("VERIFIED") for v in self.windows().values()))

    def test_report_write_failure_blocks_the_next_live_invocation(self):
        self.discovery_done()
        self.record_data("M3-D-T", "D", self.spec())
        self.plan("M3-D-T")
        with mock.patch.object(dat, "write_run_report", side_effect=OSError("disk full")):
            code, out = self.collect("D", "M3-D-T")
        self.assertEqual((code, out["status"]), (mc.EXIT_STOP, "REPORT_WRITE_FAILED"), out)
        sent = len(self.fake.calls)
        code, out = self.collect("D", "M3-D-T")
        self.assertEqual(code, mc.EXIT_REFUSED)
        reason = next(r for r in out["reasons"] if "has no data report" in r)
        self.assertEqual(len(self.fake.calls), sent)
        code, out = self.run_cli("data-report", "--phase", "D", "--authorization-id", "M3-D-T",
                                 "--run-id", reason.split()[1])
        self.assertIn(code, (mc.EXIT_OK, mc.EXIT_PAUSE), out)
        code, out = self.collect("D", "M3-D-T")
        self.assertNotEqual(code, mc.EXIT_REFUSED, out)

    def test_no_socket_is_opened_and_the_live_transport_is_never_built(self):
        self.discovery_done()
        self.record_data("M3-C-T", "C", self.spec(probe=[8]))
        self.plan("M3-C-T")
        with mock.patch.object(socket.socket, "connect", side_effect=AssertionError("network")), \
                mock.patch.object(mc, "live_transport_factory", side_effect=AssertionError("live transport")):
            code, out = self.collect("C", "M3-C-T")
        self.assertIn(code, (mc.EXIT_OK, mc.EXIT_PAUSE), out)
        self.assertTrue(self.data_calls())


# ============================================================================= evidence integrity under M3
class EvidenceIntegrityTests(XCase):
    def test_incomplete_advertised_pagination_is_never_certified_or_exported(self):
        self.discovery_done()
        self.record_data("M3-D-T", "D", self.spec(states=["Alpha"]))
        self.plan("M3-D-T")
        short = [rec("ADV01", f"2026-08-{d:02d}T00:00:00", -1.0, state="Alpha", district="North") for d in range(1, 12)]
        self.fake.push({"statusCode": 200, "message": "Data fetched successfully", "data": short, "totalRecords": 20})
        for _ in range(2):
            self.collect("D", "M3-D-T")
        self.assertNotIn(self.windows()[("Alpha", "2026-08-01")]["status"], ("VERIFIED_COMPLETE", "VERIFIED_EMPTY"))
        code, out = self.run_cli("export")
        proc = Path(self.ws.cfg.profile("collection").processed_dir)
        exported = "".join(p.read_text(encoding="utf-8") for p in proc.glob("observations_*.csv")) if proc.exists() else ""
        self.assertNotIn("ADV01", exported, "11 of 20 advertised records must never reach a certified export")

    def test_corrupt_evidence_fails_verification_and_export_and_page_size_mutation_survives_requeue(self):
        self.phase_d_done()
        w = self.windows()
        with Checkpoint(self.cp, readonly=True) as cp:
            body = cp.con.execute("SELECT body_rel FROM pages WHERE window_id=? AND page=0",
                                  (w[("Alpha", "2026-08-01")]["window_id"],)).fetchone()[0]
        p = self.raw / body
        p.write_bytes(p.read_bytes() + b" ")
        code, out = self.run_cli("verify")
        self.assertEqual((code, out["status"]), (mc.EXIT_ERROR, "FAIL"))
        code, out = self.run_cli("export")
        self.assertEqual(code, mc.EXIT_ERROR, out)
        self.assertIn("REFUSED", str(out["export"]))
        beta = w[("Beta", "2026-09-01")]["window_id"]
        con = sqlite3.connect(self.cp)
        with con:
            con.execute("UPDATE windows SET page_size=500 WHERE window_id=?", (beta,))
        con.close()
        before = len(self.data_calls("Beta", "2026-09-01"))
        for _ in range(2):
            self.collect("D", "M3-D-T", 20, "--revalidate", "--requeue-failed")
        self.assertEqual(self.windows()[("Beta", "2026-09-01")]["status"], "REVIEW_REQUIRED")
        self.assertEqual(len(self.data_calls("Beta", "2026-09-01")), before,
                         "a planned-identity conflict is never re-requested, even after requeue")


# ============================================================================= damaged-window recovery
class RecoveryTests(XCase):
    def damaged(self):
        self.phase_d_done()
        beta = self.windows()[("Beta", "2026-09-01")]["window_id"]
        con = sqlite3.connect(self.cp)
        with con:
            con.execute("UPDATE windows SET page_size=500 WHERE window_id=?", (beta,))
        con.close()
        self.collect("D", "M3-D-T", 20, "--requeue-failed")
        self.assertEqual(self.windows()[("Beta", "2026-09-01")]["status"], "REVIEW_REQUIRED")
        return beta

    def archive_hashes(self, root: Path) -> dict:
        return {p.relative_to(root).as_posix(): mp.file_sha256(p) for p in sorted(root.rglob("*")) if p.is_file()}

    def test_diagnose_decide_and_recollect_in_a_new_round_without_touching_old_evidence(self):
        beta = self.damaged()
        cp_sha, files = mp.file_sha256(self.cp), self.archive_hashes(self.raw)
        rdir = self.ws.dir / "recovery"
        code, out = self.run_cli("recovery-diagnose", "--window-id", beta, "--out-dir", str(rdir))
        self.assertEqual(code, mc.EXIT_OK, out)
        self.assertTrue(out["recoverable"])
        bundle = json.loads(Path(out["path"]).read_text(encoding="utf-8"))
        self.assertEqual(bundle["window"]["status"], "REVIEW_REQUIRED")
        self.assertIn("WINDOW_IDENTITY_CONFLICT", json.dumps([bundle["window"], bundle["advertised_constraints"],
                                                               bundle["errors"]]), "the conflict is in the bundle")
        self.assertTrue(bundle["attempts"] and bundle["archive_files"])
        self.assertEqual(recov._file_sha(Path(out["path"])), out["sha256"])
        self.assertEqual((mp.file_sha256(self.cp), self.archive_hashes(self.raw)), (cp_sha, files))
        log = str(rdir / "decisions.jsonl")
        code, d = self.run_cli("recovery-decide", "--decision-id", "REC-1", "--bundle", out["path"], "--action",
                               recov.RECOLLECT, "--target-round", "R01", "--decided-by", "offline-test",
                               "--reason", "page size changed after planning", "--log", log)
        self.assertEqual(code, mc.EXIT_OK, d)
        code, bad = self.run_cli("recovery-decide", "--decision-id", "REC-2", "--bundle", out["path"], "--action",
                                 recov.RECOLLECT, "--target-round", "R00", "--decided-by", "x", "--reason", "y",
                                 "--log", log)
        self.assertEqual(code, mc.EXIT_REFUSED, bad)
        code, v = self.run_cli("recovery-verify", "--log", log)
        self.assertEqual((code, v["status"]), (mc.EXIT_OK, "INTACT"))
        code, sc = self.run_cli("recovery-scope", "--round", "R01", "--log", log)
        spec = sc["scope_spec"]
        self.assertEqual(spec["windows"], [["Beta", "North", "CGWB", "2026-09-01", "2026-10-01"]])
        spec_file = self.ws.dir / "r01_spec.json"
        spec_file.write_text(json.dumps(spec), encoding="utf-8")
        rprof = mc.round_profile(self.ws.cfg, "R01")
        self.record_data("M3-D-R01", "D", spec, profile=rprof)
        code, out = self.run_cli("plan", "--round", "R01", "--spec-file", str(spec_file))
        self.assertEqual(code, mc.EXIT_OK, out)
        for _ in range(2):
            code, out = self.collect("D", "M3-D-R01", 5, "--round", "R01")
        self.assertEqual(code, mc.EXIT_OK, out)
        self.assertEqual(self.windows(rprof.checkpoint_path)[("Beta", "2026-09-01")]["status"], "VERIFIED_COMPLETE")
        self.assertEqual(self.windows()[("Beta", "2026-09-01")]["status"], "REVIEW_REQUIRED",
                         "the original window stays unresolved")
        self.assertEqual(self.archive_hashes(self.raw), files, "original evidence is never rewritten")
        # an edited log entry breaks the chain and blocks further decisions
        lines = Path(log).read_text(encoding="utf-8").splitlines()
        e = json.loads(lines[0])
        e["action"] = recov.KEEP
        Path(log).write_text(json.dumps(e) + "\n", encoding="utf-8")
        code, v = self.run_cli("recovery-verify", "--log", log)
        self.assertEqual((code, v["status"]), (mc.EXIT_ERROR, "BROKEN"))

    def test_a_verified_window_cannot_be_recovered_and_no_action_marks_data_verified(self):
        self.phase_d_done()
        alpha = self.windows()[("Alpha", "2026-08-01")]["window_id"]
        rdir = self.ws.dir / "recovery"
        code, out = self.run_cli("recovery-diagnose", "--window-id", alpha, "--out-dir", str(rdir))
        self.assertFalse(out["recoverable"])
        code, d = self.run_cli("recovery-decide", "--decision-id", "REC-1", "--bundle", out["path"], "--action",
                               recov.RECOLLECT, "--target-round", "R01", "--decided-by", "x", "--reason", "y",
                               "--log", str(rdir / "decisions.jsonl"))
        self.assertEqual(code, mc.EXIT_REFUSED, d)
        self.assertEqual(set(recov.ACTIONS), {recov.RECOLLECT, recov.KEEP})

    def test_revisit_plan_produces_a_valid_round_scope_or_nothing_due(self):
        # The storage scan runs under env.project_root; it is the isolated workspace here (as the checkpoint and
        # rounds file are), so the real project's revisit storage cannot leak into this fixture (ADR-0018).
        self.phase_d_done()
        code, out = self.run_cli("revisit-plan", "--rounds-file", str(self.ws.dir / "rounds.json"),
                                 project_root=self.ws.dir)
        self.assertEqual(code, mc.EXIT_OK, out)
        self.assertIn(out["decision"], ("NEW_ROUND", "NOTHING_DUE"))
        if out["decision"] == "NEW_ROUND":
            s = dat.normalise_spec(out["scope_spec"], self.clock.utcnow())
            self.assertEqual(s["revisit_round"], "R01")

    def test_revisit_plan_refuses_orphaned_round_storage(self):
        # The real project holds R01/R02 storage from the collection week without a round record
        # (data/audit/m3/revisit/rounds.json); a new round must never reuse it. Pinned here with a fixture root.
        self.phase_d_done()
        (self.ws.dir / "data/checkpoints").mkdir(parents=True, exist_ok=True)
        (self.ws.dir / "data/checkpoints/groundwater_revisit_R01.sqlite").write_bytes(b"")
        code, out = self.run_cli("revisit-plan", "--rounds-file", str(self.ws.dir / "rounds.json"),
                                 project_root=self.ws.dir)
        self.assertEqual(code, mc.EXIT_OK, out)
        self.assertEqual(out["decision"], "REFUSED")
        self.assertIn("without a round record", out["reasons"][0])
        self.assertEqual(out["network_requests_sent"], 0)


# ============================================================================= scope stability across a split
class SplitScopeStabilityTests(XCase):
    """Regression for the 2026-12-03 May-pilot refusal: after the collector split an authorized window, the
    rebuilt manifest listed the split children as extra EXISTING rows, so the scope_id no longer matched the
    authorization recorded before the split and every later invocation was refused. Children of a planned
    window belong to that window (the collector reaches them through it); they are not separate scope rows."""

    SPEC = {"start": "2026-08-01", "end": "2026-08-31", "states": ["Alpha"], "probe": [8]}

    def setUp(self):
        super().setUp()
        dense = [rec(f"T{s:03d}", f"2026-08-{d:02d}T06:00:00", -3.0 - s / 100, state="Alpha", district="North",
                     unit="m") for d in range(1, 32) for s in range(40)]          # 1240 records > one 1000-row page
        self.fake = FakeWris(data={ALPHA: dense, BETA: fixture_data()[BETA]}, masters=masters(), repeat_page=1)
        self.fake.clock = self.clock

    def split_once(self):
        self.discovery_done()
        r = self.record_data("M3-C-T", "C", self.spec(**self.SPEC), cap=2)
        self.plan("M3-C-T")
        code, out = self.collect("C", "M3-C-T", 2)       # page 0, then page 1 repeats page 0 -> split
        self.assertEqual(len(self.data_calls()), 2, out)
        with Checkpoint(self.cp, readonly=True) as cp:
            st = {x["window_id"]: (x["status"], x["parent_window_id"]) for x in cp.con.execute("SELECT * FROM windows")}
        roots = [w for w, (s, p) in st.items() if p is None and s == "SPLIT"]
        self.assertEqual(len(roots), 1, st)
        self.assertTrue(any(p == roots[0] for s, p in st.values()), st)
        return r, roots[0]

    def scope_now(self, spec):
        prof = self.ws.cfg.profile("collection")
        return dat.build_scope(spec, self.ws.cfg, prof.checkpoint_path, prof.raw_dir, self.clock.utcnow())

    def test_scope_id_is_unchanged_after_a_split_and_children_are_not_scope_rows(self):
        r, root = self.split_once()
        now = self.scope_now(r["scope"]["manifest"])
        self.assertEqual(now["scope_id"], r["scope"]["scope_id"])
        self.assertEqual([x["manifest_id"] for x in now["rows"]], [root])

    def test_exhausted_budget_is_still_refused_after_the_split(self):
        self.split_once()
        before = len(self.data_calls())
        code, out = self.collect("C", "M3-C-T", 2)
        self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertIn("budget insufficient", " ".join(out["reasons"]))
        self.assertNotIn("!= authorized scope", " ".join(out["reasons"]))
        self.assertEqual(len(self.data_calls()), before)

    def test_a_widened_scope_still_changes_the_id_and_is_refused(self):
        r, _ = self.split_once()
        wide = self.scope_now({**r["scope"]["manifest"], "end": "2026-09-30"})
        self.assertNotEqual(wide["scope_id"], r["scope"]["scope_id"])
        r2 = active_record("M3-C-W", "C", self.ws.cfg.profile("collection").checkpoint_path, 10, 10, ["data"],
                           scope_id=r["scope"]["scope_id"])           # old id, widened manifest
        r2["scope"]["manifest"] = wide["spec"]
        r2["record_sha256"] = gate.record_sha256(r2)
        self.data_records.append(r2)
        self.save(self.record_a(), self.record_b(), *self.data_records)
        before = len(self.data_calls())
        code, out = self.collect("C", "M3-C-W", 5)
        self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertIn("!= authorized scope", " ".join(out["reasons"]))
        self.assertEqual(len(self.data_calls()), before)

    def test_a_new_authorization_for_the_same_scope_finishes_the_children_without_repeating_requests(self):
        r, root = self.split_once()
        sent = [(c.query["startdate"], c.query["enddate"], c.query["page"]) for c in self.data_calls()]
        self.record_data("M3-C-T2", "C", self.spec(**self.SPEC), cap=10)
        code, out = self.collect("C", "M3-C-T2", 10)
        self.assertEqual(code, mc.EXIT_OK, out)
        later = [(c.query["startdate"], c.query["enddate"], c.query["page"]) for c in self.data_calls()][2:]
        self.assertTrue(later)
        self.assertFalse(set(later) & set(sent), (sent, later))     # the parent's pages are not re-sent
        with Checkpoint(self.cp, readonly=True) as cp:
            leaves = cp.con.execute("SELECT status, record_count FROM windows WHERE parent_window_id=?", (root,)).fetchall()
        self.assertTrue(leaves and all(s == "VERIFIED_COMPLETE" for s, _ in leaves), leaves)
        self.assertEqual(sum(n for _, n in leaves), 1240)


# ============================================================================= agency exclusion (quarantine)
class AgencyExclusionTests(XCase):
    """Optional ``exclude_agencies`` in a REGISTRY spec (nationwide package quarantines Gujarat SW GW).
    Absent or no-op, it must leave the normalised spec and the scope_id exactly as before."""

    def scope_now(self, spec):
        prof = self.ws.cfg.profile("collection")
        return dat.build_scope(spec, self.ws.cfg, prof.checkpoint_path, prof.raw_dir, self.clock.utcnow())

    def test_absent_or_unmatched_exclusion_keeps_spec_and_scope_id(self):
        self.discovery_done()
        base = self.scope_now(self.spec())
        self.assertNotIn("exclude_agencies", base["spec"])
        same = self.scope_now(self.spec(exclude_agencies=["No Such Agency"]))
        self.assertEqual(same["scope_id"], base["scope_id"])
        empty = self.scope_now(self.spec(exclude_agencies=[]))
        self.assertEqual(empty["spec"], base["spec"])

    def test_exclusion_drops_only_that_agency(self):
        self.discovery_done()
        base = self.scope_now(self.spec())
        agency = sorted({r["agency"] for r in base["rows"]})[0]
        keep = [r["manifest_id"] for r in base["rows"] if r["agency"] != agency]
        if not keep:
            with self.assertRaises(dat.ScopeError):
                self.scope_now(self.spec(exclude_agencies=[agency]))
            return
        sc = self.scope_now(self.spec(exclude_agencies=[agency]))
        self.assertEqual(sorted(sc["window_ids"]), sorted(keep))
        self.assertNotEqual(sc["scope_id"], base["scope_id"])
