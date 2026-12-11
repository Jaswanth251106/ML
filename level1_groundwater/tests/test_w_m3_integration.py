"""Group W: M3 integration (IR-1 to IR-5) through the operator command ``level1_groundwater/m3_collect.py``.

Every test runs the real command functions end to end: preflight, gate, durable ledger budget, the
resumable discovery driver, ``WrisClient``, the response archive, the phase report and the operator
outcome. The network is the offline fake India-WRIS (``FakeWris``) injected as the transport factory;
checkpoints, archives, registers and reports live in a temporary workspace under ``logs/``. The live
gate stays closed in production: tests open ``m3_gate.M2_GATE_INTEGRATION`` with ``mock.patch`` only,
except the tests that prove the production gate refuses. The real ``data/`` tree is guarded.
"""
from __future__ import annotations

import ast
import io
import json
import socket
import sqlite3
import urllib.request
from collections import namedtuple
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import unittest

from level1_groundwater import m3_collect as mc
from level1_groundwater.src import collector as col
from level1_groundwater.src import m3_discovery as md
from level1_groundwater.src import m3_gate as gate
from level1_groundwater.src import m3_paths
from level1_groundwater.src import m3_phase_report as rep
from level1_groundwater.src import m3_planning as mp
from level1_groundwater.src import m3_revisit as rv
from level1_groundwater.src import m3_time as mt
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.config import PROJECT_ROOT
from level1_groundwater.src.response_archive import ArchiveWriteError, ResponseArchive
from level1_groundwater.src.transport import RawResponse
from tools import verify_m0

from .fakes import NO_DATA, FakeClock, FakeWris, Workspace
from .m3_support import PROJECT_OK, DataTreeGuard, active_record

GUARD = DataTreeGuard()
Usage = namedtuple("Usage", "total used free")
PLENTY = Usage(10 ** 13, 0, 10 ** 13)
OK = lambda data: {"statusCode": 200, "message": "ok", "data": data}  # noqa: E731
APPROVAL = ["--preflight-approval", "OP-TEST-1"]


def setUpModule():
    GUARD.start()


def tearDownModule():
    GUARD.check()


def masters(states=(("11", "Alpha"), ("12", "Beta")), broken_states=()):
    """Two states; Alpha has two districts named North (IDs 101, 104) and a padded 'East '; Beta has a
    third 'North' (201). Agency list 102 is the documented no-data envelope."""
    dl = {"11": [{"district_id": "101", "districtname": "North"}, {"district_id": "102", "districtname": "South"},
                 {"district_id": "103", "districtname": "East "}, {"district_id": "104", "districtname": "North"}],
          "12": [{"district_id": "201", "districtname": "North"}],
          "13": [{"district_id": "301", "districtname": "West"}]}
    agencies = {"101": OK([{"agencyid": "1", "agencyname": "CGWB"}]), "102": NO_DATA,
                "103": OK([{"agencyid": "1", "agencyname": "CGWB"}]), "104": OK([{"agencyid": "1", "agencyname": "CGWB"}]),
                "201": OK([{"agencyid": "1", "agencyname": "CGWB"}]), "301": OK([{"agencyid": "1", "agencyname": "CGWB"}])}

    def districts(req):
        code = req.json_body["statecode"]
        if code in broken_states:
            return {"statusCode": 404, "message": "district service error", "data": None}
        return OK(dl[code])

    return {"/masterState/StateList": OK([{"statecode": c, "state": n} for c, n in states]),
            "/masterDistrict/getDistrictbyState": districts,
            "/masterAgency/AgencyListInAnyCase": lambda req: agencies[req.json_body["district_id"]]}


class VCase(unittest.TestCase):
    integration = True

    def setUp(self):
        self.ws = Workspace(self, budget=60)
        self.fake = FakeWris(masters=masters())
        self.clock = FakeClock(datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc))
        self.fake.clock = self.clock
        # 2026-12-03: the production flag is True (M3 Phase A); a class with integration = False still tests
        # the closed gate, so the flag is patched to the class's value in both cases.
        p = mock.patch.object(gate, "M2_GATE_INTEGRATION", bool(self.integration))
        p.start()
        self.addCleanup(p.stop)
        self.dataset = self.ws.cfg.dataset_code
        self.register = self.ws.dir / "m3_authorizations.json"
        self.reports = self.ws.dir / "reports"
        self.records: list[dict] = []
        self.factory_calls = 0
        self.disk = lambda p: PLENTY

    # ------------------------------------------------------------------ fixtures
    @property
    def cp(self) -> Path:
        return Path(self.ws.cfg.profile("collection").checkpoint_path)

    @property
    def raw(self) -> Path:
        return Path(self.ws.cfg.profile("collection").raw_dir)

    def factory(self, cfg):
        self.factory_calls += 1
        return self.fake

    def env(self, **kw) -> mc.Env:
        base = dict(project_root=PROJECT_ROOT, config_path=self.ws.config_path, project_cfg=PROJECT_OK,
                    register_path=self.register, report_dir=self.reports, transport_factory=self.factory,
                    utc_clock=self.clock.utcnow, sleep=self.clock.sleep, monotonic=self.clock.monotonic,
                    disk_usage=lambda p: self.disk(p), out=io.StringIO())
        base.update(kw)
        return mc.Env(**base)

    def run_cli(self, *argv, **env_kw):
        env = self.env(**env_kw)
        code = mc.main(list(argv), env)
        text = env.out.getvalue()
        return code, (json.loads(text) if text.strip() else {})

    def save(self, *records: dict, schema: str = gate.REGISTER_SCHEMA) -> None:
        self.records = list(records)
        self.register.write_text(json.dumps({"schema": schema, "records": self.records}), encoding="utf-8")

    def record_a(self, aid="M3-A-T", codes=("11", "12"), cap=10, per_run=None, expected=True, checkpoint=None):
        r = active_record(aid, "A", checkpoint or self.cp, cap, per_run or cap, [mp.KIND_STATES, mp.KIND_DISTRICTS],
                          md.scope_task_ids(self.dataset, "A", list(codes)))
        if expected:
            r["scope"]["expected_state_codes"] = list(codes)
            r["record_sha256"] = gate.record_sha256(r)
        return r

    def record_b(self, aid="M3-B-T", ids=("101", "102", "103", "104", "201"), cap=20, per_run=None):
        return active_record(aid, "B", self.cp, cap, per_run or cap, [mp.KIND_AGENCIES],
                             md.scope_task_ids(self.dataset, "B", district_ids=list(ids)))

    def discover(self, phase="A", aid="M3-A-T", max_requests=10, extra=(), **env_kw):
        argv = ["discover", "--phase", phase, "--authorization-id", aid]
        if max_requests is not None:
            argv += ["--max-requests", str(max_requests)]
        return self.run_cli(*argv, *APPROVAL, *extra, **env_kw)

    def tasks(self, kind=None):
        with mp.ReadOnlyRegistry(self.cp) as reg:
            recs = md.task_records(reg, self.dataset, int(self.ws.cfg.collection["empty_confirm_attempts"]))
        return [r for r in recs if kind is None or r["kind"] == kind]

    def attempts(self) -> int:
        with Checkpoint(self.cp, readonly=True) as cp:
            return cp.con.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]

    def report_json(self, out) -> dict:
        path = next(p for p in out["report"] if p.endswith(".json"))
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def phase_a_done(self):
        self.save(self.record_a())
        code, out = self.discover()
        self.assertEqual((code, out["status"]), (mc.EXIT_OK, "COMPLETED"), out)
        return out

    def assert_refused_nothing_written(self, code, out, *fragments):
        self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertEqual(out["status"], "REFUSED", out)
        self.assertEqual(out["network_requests_sent"], 0)
        joined = " | ".join(out["reasons"])
        for f in fragments:
            self.assertIn(f, joined)
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(self.factory_calls, 0, "the transport must never be constructed for a refused invocation")
        self.assertFalse(self.reports.exists())


# ============================================================================= IR-1 authorization and budget
class AuthorizationGateTests(VCase):
    def test_missing_authorization_is_refused_before_anything_is_created(self):
        code, out = self.discover()
        self.assert_refused_nothing_written(code, out, "not recorded in the durable register")
        self.assertFalse(self.cp.exists())

    def test_draft_revoked_edited_duplicate_and_unreadable_registers_are_refused(self):
        draft = gate.draft_record("M3-A-T", "A", str(self.cp), 10, 10, [mp.KIND_STATES, mp.KIND_DISTRICTS],
                                  {"task_ids": md.scope_task_ids(self.dataset, "A", ["11", "12"])})
        revoked = {**self.record_a(), "status": gate.REVOKED}
        revoked["record_sha256"] = gate.record_sha256(revoked)
        edited = {**self.record_a(), "max_requests": 1000}                  # cap raised without re-hashing
        cases = [((draft,), "is DRAFT, not ACTIVE"), ((revoked,), "is REVOKED, not ACTIVE"),
                 ((edited,), "record_sha256 does not match"), ((self.record_a(), self.record_a()), "is not unique")]
        for records, fragment in cases:
            with self.subTest(fragment):
                self.save(*records)
                code, out = self.discover()
                self.assert_refused_nothing_written(code, out, fragment)
        self.register.write_text("{not json", encoding="utf-8")
        code, out = self.discover()
        self.assert_refused_nothing_written(code, out, "authorization register unreadable")
        self.save(self.record_a(), schema="something-else")
        code, out = self.discover()
        self.assert_refused_nothing_written(code, out, "authorization register must be")
        self.assertFalse(self.cp.exists())

    def test_unbounded_or_invalid_request_limits_are_refused(self):
        self.save(self.record_a())
        for mr in (None, 0, -5):
            with self.subTest(max_requests=mr):
                code, out = self.discover(max_requests=mr)
                self.assert_refused_nothing_written(code, out, "max_requests must be a positive integer")
        code, out = self.discover(max_requests=11)                         # above the per-run limit (10)
        self.assert_refused_nothing_written(code, out, "exceeds the per-run limit")

    def test_m2_sample_checkpoint_and_budget_are_never_reused(self):
        sample = self.ws.cfg.profile("sample").checkpoint_path
        self.save(self.record_a(checkpoint=sample))
        code, out = self.discover()
        self.assert_refused_nothing_written(code, out, "names checkpoint")
        with mock.patch.object(mc, "COLLECTION_PROFILE", "sample"):
            code, out = self.discover()
        self.assertEqual(code, mc.EXIT_REFUSED)
        self.assertTrue(any("never used for M3" in r for r in out["reasons"]), out)

    def test_milestones_must_allow_m3(self):
        self.save(self.record_a())
        for project, fragment in (({"milestones": [{"id": "M2", "status": "REVIEW PENDING"},
                                                   {"id": "M3", "status": "IN PROGRESS"}]}, "not COMPLETED"),
                                  ({"milestones": [{"id": "M2", "status": "COMPLETED"},
                                                   {"id": "M3", "status": "NOT STARTED"}]}, "not IN PROGRESS")):
            with self.subTest(fragment):
                code, out = self.discover(project_cfg=project)
                self.assert_refused_nothing_written(code, out, fragment)

    def test_every_attempt_is_charged_including_client_retries(self):
        self.save(self.record_a(cap=12, per_run=12))
        down = RawResponse(503, [("Content-Type", "application/json")], b'{"message":"busy"}', 3)
        self.fake.push(down, down)                       # the state list needs two client retries
        code, out = self.discover(max_requests=12)
        self.assertEqual(out["status"], "COMPLETED", out)
        self.assertEqual(len(self.fake.calls), 5)       # 3 state-list attempts + 2 district lists
        self.assertEqual(self.attempts(), 5)
        r = self.report_json(out)
        self.assertEqual(r["requests"]["sent_this_invocation"], 5)
        self.assertEqual(r["requests"]["authorization"]["used"], 5)
        self.assertEqual(r["requests"]["authorization"]["remaining"], 7)

    def test_exhausted_authorization_stops_and_is_then_refused(self):
        self.save(self.record_a(cap=2, per_run=2))
        code, out = self.discover(max_requests=2)
        self.assertEqual(out["status"], "BUDGET_EXHAUSTED", out)
        self.assertEqual((code, out["outcome"]["outcome"]), (mc.EXIT_STOP, "AUTHORIZATION_EXHAUSTED"))
        self.assertEqual(len(self.fake.calls), 2)
        n = len(self.fake.calls)
        code, out = self.discover(max_requests=1)
        self.assertEqual(code, mc.EXIT_REFUSED)
        self.assertTrue(any("0 of 2 requests left" in r for r in out["reasons"]), out)
        self.assertEqual(len(self.fake.calls), n)

    def test_invocation_limit_pauses_while_the_authorization_has_requests_left(self):
        self.save(self.record_a(cap=10, per_run=10))
        code, out = self.discover(max_requests=1)
        self.assertEqual((code, out["outcome"]["outcome"]), (mc.EXIT_PAUSE, "INVOCATION_LIMIT_REACHED"), out)
        self.assertEqual(len(self.fake.calls), 1)
        code, out = self.discover(max_requests=5)
        self.assertEqual((code, out["status"]), (mc.EXIT_OK, "COMPLETED"), out)
        self.assertEqual(len(self.fake.calls), 3, "the verified state list is never requested again")

    def test_crash_keeps_the_budget_charged_and_resumes_without_repeats(self):
        self.save(self.record_a())

        def crash_on_beta(req):
            if (req.json_body or {}).get("statecode") == "12":
                raise KeyboardInterrupt("simulated crash")
            return self.fake(req)
        code, out = self.discover(transport_factory=lambda cfg: crash_on_beta)
        self.assertEqual(code, mc.EXIT_INTERRUPTED, out)
        self.assertTrue(out["interrupted"])
        self.assertEqual(out["outcome"]["class"], rep.STOP)
        self.assertEqual(self.attempts(), 3, "the cut-off attempt stays charged")
        n = len(self.fake.calls)
        code, out = self.discover(max_requests=5)                        # recovery: uncertain attempt cooldown
        self.assertEqual((code, out["status"]), (mc.EXIT_PAUSE, "DEFERRED_RETRY_AFTER"), out)
        self.assertEqual(len(self.fake.calls), n)
        self.clock.advance(3600)
        code, out = self.discover(max_requests=5)
        self.assertEqual((code, out["status"]), (mc.EXIT_OK, "COMPLETED"), out)
        sent = [c.json_body.get("statecode") for c in self.fake.calls[n:]]
        self.assertEqual(sent, ["12"], "only the uncertain task is sent again")
        self.assertEqual(self.attempts(), 4)

    def test_production_gate_refuses_and_never_builds_a_transport(self):
        self.save(self.record_a())

        def boom(cfg):
            raise AssertionError("transport constructed")
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", False):
            code, out = self.discover(transport_factory=boom)
        self.assert_refused_nothing_written(code, out, "BLOCKED_BY_M2_INTEGRATION")

    def test_live_transport_is_constructed_only_inside_the_factory(self):
        src = (PROJECT_ROOT / "level1_groundwater/m3_collect.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        top_imports = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
        for n in top_imports:
            names = [a.name for a in n.names] + [getattr(n, "module", "") or ""]
            self.assertFalse(any("transport" in x or x.split(".")[0] in ("urllib", "socket", "http", "ssl") for x in names), names)
        factory = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "live_transport_factory")
        uses = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "urllib_transport"]
        inside = [n for n in ast.walk(factory) if isinstance(n, ast.Name) and n.id == "urllib_transport"]
        self.assertEqual(len(uses), len(inside))
        # ADR-0015: the live factory now receives the allowed decision, which the transport re-checks per send
        self.assertIn("env.transport_factory(cfg) if env.transport_factory else live_transport_factory(cfg, decision)",
                      src)
        # the factory is called after the refusal return in cmd_discover
        body = inspect_source(mc.cmd_discover)
        self.assertLess(body.index("return EXIT_REFUSED"), body.index("live_transport_factory(cfg, decision)"))


def inspect_source(fn) -> str:
    import inspect
    return inspect.getsource(fn)


class M2CollectorBarrierTests(VCase):
    """The M2 CLI's 'collection' profile: blocked today, and the tripwires that keep it blocked."""

    def test_m2_cli_collection_profile_is_refused_while_m3_has_not_started(self):
        ctx = col.Context(self.ws.cfg, self.ws.cfg.profile("collection"), transport=self.fake, today=date(2026, 12, 3),
                          project_config=self.ws.project_cfg)
        for call in (lambda: col.cmd_discover(ctx, [], [], 5, authorize_m3=True),
                     lambda: col.cmd_collect(ctx, "start", 5, {}, None, False, authorize_m3=True)):
            with self.assertRaises(col.Refused):
                call()
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(self.cp.exists())

    def test_tripwire_flag_and_m3_status_stay_closed_while_the_collector_bypass_exists(self):
        # Fails if anyone enables the live gate, or starts M3, before IR-1 is applied in collector._client.
        real = json.loads((PROJECT_ROOT / "config/project.json").read_text(encoding="utf-8"))
        m3 = {m["id"]: m["status"] for m in real["milestones"]}["M3"]
        src = (PROJECT_ROOT / "level1_groundwater/src/m3_gate.py").read_text(encoding="utf-8").replace("\r\n", "\n")
        if not mc.collector_integration_applied():
            self.assertIn("\nM2_GATE_INTEGRATION = False\n", src)
            self.assertNotEqual(m3, "IN PROGRESS",
                                "M3 IN PROGRESS would open the unbounded M2 'collection' route (IR-1 not applied)")
        if not mc.live_blockers(real, PROJECT_ROOT / "config/m3_authorizations.json"):
            # 2026-12-03: live execution was enabled by the user's decision for M3 Phase A only. An open gate is
            # accepted only in exactly that recorded state.
            assert_recorded_phase_a_authorization(self)


def assert_recorded_phase_a_authorization(tc: unittest.TestCase) -> None:
    """The recorded register state: flag True, M2 COMPLETED, M3 IN PROGRESS, and a register holding exactly the
    records the user approved (M3-A-0001 rev2 Phase A, M3-B-0001, M3-C-*, the 32 M3-D-NAT-* package records, the
    collection-week C1 and revisit records), each identical to its reviewed draft except its activation fields
    (status, authorized_by, authorized_date, record_sha256). Since 2026-12-10 every record is CLOSED (ADR-0018)."""
    src = (PROJECT_ROOT / "level1_groundwater/src/m3_gate.py").read_text(encoding="utf-8").replace("\r\n", "\n")
    tc.assertIn("\nM2_GATE_INTEGRATION = True\n", src)
    st = {m["id"]: m["status"] for m in json.loads((PROJECT_ROOT / "config/project.json").read_text(
        encoding="utf-8"))["milestones"]}
    tc.assertEqual((st["M2"], st["M3"]), ("COMPLETED", "IN PROGRESS"))
    records, problems = gate.load_register(PROJECT_ROOT / "config/m3_authorizations.json")
    tc.assertEqual(problems, [])
    active = [r for r in records if r.get("status") == gate.ACTIVE]
    drafts = {"M3-A-0001": "M3_phase_A_authorization_draft_rev2.json", "M3-B-0001": "M3_phase_B_authorization_draft.json",
              "M3-C-0001": "M3_phase_C_authorization_draft.json",   # M3-C-0001 activated 2026-12-03 (handoff section 21)
              "M3-C-DIAG-0001": "M3_phase_C_DIAG_0001_recent_draft.json",    # Coimbatore diagnostic, activated
              # M3-C-DIAG-0002 and M3-C-MAY-PILOT-0001 were CLOSED 2026-12-03 when M3-D-HIST-0001 took over
              # their Coimbatore windows (handoff section 27)
              }
    # M3-D-HIST-0001 (Phase D tranche 1) was CLOSED 2026-12-03 when its scope finished; the 32 state-wise
    # M3-D-NAT-* records come from the user-approved nationwide package (handoff section 29)
    pkg = json.loads((PROJECT_ROOT / "docs/architecture/m3_planning/nationwide/M3_phase_D_NAT_package_2026-10-31.json")
                     .read_text(encoding="utf-8"))
    package_drafts = {it["authorization_id"]: it["draft_record"] for it in pkg["items"] if "draft_record" in it}
    # Collection week (5-9 Dec): the C1 gap retries were activated from docs/handoffs/
    # GROUNDWATER_CONTINUATION_AUTHORIZATIONS_20261205.md (no draft file); the revisit rounds from their drafts.
    later_drafts = {"M3-D-R01-PALAKKAD": "M3_D_R01_Palakkad_draft.json", "M3-D-R02-REVIEW": "M3_D_R02_review_draft.json"}
    continuation_c1 = ("M3-D-NAT-23-ODISHA-C1", "M3-D-NAT-27-TAMIL-NADU-C1", "M3-D-NAT-26-RAJASTHAN-C1",
                       "M3-D-NAT-18-MADHYA-PRADESH-C1")
    historical_closed = ["M3-C-DIAG-0002", "M3-C-MAY-PILOT-0001", "M3-D-HIST-0001"]
    # 2026-12-10 (Level 1 remediation, operator decision "Close all 42"; ADR-0018): groundwater collection is closed
    # (V3-D7, run 477 ABANDONED), so no record may be ACTIVE and every record is CLOSED, still identical to its
    # reviewed draft except its activation fields.
    tc.assertEqual(active, [], "groundwater collection is closed (ADR-0018); no M3 authorization may be ACTIVE")
    expected = historical_closed + list(drafts) + list(package_drafts) + list(continuation_c1) + list(later_drafts)
    tc.assertEqual(sorted(r["authorization_id"] for r in records), sorted(expected))
    tc.assertTrue(all(r.get("status") == gate.CLOSED for r in records))
    cont = (PROJECT_ROOT / "docs/handoffs/GROUNDWATER_CONTINUATION_AUTHORIZATIONS_20261205.md").read_text(
        encoding="utf-8")
    activation = {"status", "authorized_by", "authorized_date", "record_sha256"}
    for rec in records:
        aid = rec["authorization_id"]
        tc.assertEqual(gate.validate_record(rec), [])
        if aid in historical_closed:
            continue
        if aid in continuation_c1:
            tc.assertIn(aid, cont)
            continue
        draft_file = drafts.get(aid) or later_drafts.get(aid)
        draft = package_drafts.get(aid) or json.loads(
            (PROJECT_ROOT / "docs/architecture/m3_planning" / draft_file).read_text(encoding="utf-8"))["draft_record"]
        tc.assertEqual({k: v for k, v in rec.items() if k not in activation},
                       {k: v for k, v in draft.items() if k not in activation})


# ============================================================================= IR-2 discovery
class DiscoveryIntegrationTests(VCase):
    def test_phase_a_end_to_end_with_report_and_no_nationwide_claim(self):
        out = self.phase_a_done()
        self.assertEqual(out["outcome"]["outcome"], "PHASE_COMPLETE")
        self.assertEqual(len(self.fake.calls), 3)
        r = self.report_json(out)
        self.assertEqual(r["tasks"]["phase_counts_by_category"], {rep.COMPLETED: 3})
        self.assertEqual(r["coverage_claim"]["claim"], mp.NO_CLAIM)
        self.assertTrue(r["nationwide_claim"].startswith("NONE"))
        unresolved = [u["reference"] for u in r["geography"]["reference_coverage"]["unresolved_reference"]]
        self.assertEqual(len(unresolved), 36, "the fake source lists none of the 36 reference names")
        self.assertIsNone(r["state_list_change"])
        self.assertEqual(r["archive_consistency"]["status"], "CONSISTENT")
        self.assertIn("phase_B_agency_lists_known_now", r["next_phase"]["discovery_budget_proposal"])
        md_path = next(p for p in out["report"] if p.endswith(".md"))
        self.assertIn("Outcome: DONE", Path(md_path).read_text(encoding="utf-8"))
        with Checkpoint(self.cp, readonly=True) as cp:
            self.assertEqual([x[0] for x in cp.con.execute("SELECT command FROM runs")], ["m3-A:M3-A-T"])

    def test_duplicate_and_padded_district_names_stay_separate_ids(self):
        self.phase_a_done()
        self.save(self.record_a(), self.record_b())
        code, out = self.discover("B", "M3-B-T", 10)
        sent = sorted(c.json_body["district_id"] for c in self.fake.calls if "district_id" in (c.json_body or {}))
        self.assertEqual(sent, ["101", "102", "103", "104", "201"])
        names = self.report_json(out)["names"]
        north = next(g for g in names["shared_names"] if g["name"] == "north")
        self.assertEqual([(x["state_code"], x["district_id"]) for x in north["ids"]],
                         [("11", "101"), ("11", "104"), ("12", "201")])
        self.assertEqual([p["district_id"] for p in names["padded_names"]], ["103"])
        self.assertEqual(names["padded_names"][0]["source_name"], "East ")

    def test_agency_list_empty_confirmation_needs_a_later_invocation(self):
        self.phase_a_done()
        self.save(self.record_a(), self.record_b())
        code, out = self.discover("B", "M3-B-T", 10)
        self.assertEqual((code, out["outcome"]["outcome"]), (mc.EXIT_PAUSE, "PAUSED_NEXT_INVOCATION"), out)
        ag = {t["context"]["district_id"]: t for t in self.tasks(mp.KIND_AGENCIES)}
        self.assertEqual(ag["102"]["outcome"], md.O_FIRST_EMPTY)
        code, out = self.discover("B", "M3-B-T", 10)
        self.assertEqual((code, out["outcome"]["outcome"]), (mc.EXIT_OK, "PHASE_COMPLETE"), out)
        ag = {t["context"]["district_id"]: t for t in self.tasks(mp.KIND_AGENCIES)}
        self.assertEqual(ag["102"]["outcome"], md.O_CONFIRMED_EMPTY)
        self.assertEqual(sum(1 for c in self.fake.calls if (c.json_body or {}).get("district_id") == "102"), 2)

    def test_added_state_code_stops_before_any_district_list(self):
        self.fake.masters = masters(states=(("11", "Alpha"), ("12", "Beta"), ("13", "Gamma")))
        self.save(self.record_a())
        code, out = self.discover()
        self.assertEqual((code, out["status"]), (mc.EXIT_STOP, "STOPPED_REGISTRY_DRIFT"), out)
        self.assertEqual(out["state_list_change"]["added_state_codes"], ["13"])
        self.assertEqual(len(self.fake.calls), 1, "only the state list was sent")
        code, out = self.discover(max_requests=5)                         # stays stopped, sends nothing
        self.assertEqual(out["status"], "STOPPED_REGISTRY_DRIFT")
        self.assertEqual(len(self.fake.calls), 1)
        self.save(self.record_a(), self.record_a("M3-A-T2", codes=("11", "12", "13")))   # new list, new record
        code, out = self.discover(aid="M3-A-T2")
        self.assertEqual((code, out["status"]), (mc.EXIT_OK, "COMPLETED"), out)
        self.assertEqual(len(self.fake.calls), 4)

    def test_missing_state_code_stops_and_nothing_is_skipped_silently(self):
        self.fake.masters = masters(states=(("11", "Alpha"),))
        self.save(self.record_a())
        code, out = self.discover()
        self.assertEqual((code, out["status"]), (mc.EXIT_STOP, "STOPPED_REGISTRY_DRIFT"), out)
        self.assertEqual(out["state_list_change"]["missing_state_codes"], ["12"])
        self.assertEqual(len(self.fake.calls), 1)

    def test_partial_scope_without_expected_codes_defers_out_of_scope_work(self):
        self.save(self.record_a(codes=("11",), expected=False))
        code, out = self.discover()
        self.assertEqual(out["status"], "COMPLETED", out)
        self.assertEqual(len(self.fake.calls), 2)
        r = self.report_json(out)
        self.assertEqual(len(r["tasks"]["out_of_scope_deferred"]), 1)

    def test_failed_district_list_is_unresolved_and_stops_the_phase(self):
        self.fake.masters = masters(broken_states=("12",))
        self.save(self.record_a())
        code, out = self.discover()
        self.assertEqual((code, out["outcome"]["outcome"]), (mc.EXIT_STOP, "PHASE_ENDED_WITH_UNRESOLVED_TASKS"), out)
        r = self.report_json(out)
        bad = [t for t in r["tasks"]["non_completed"] if t["kind"] == mp.KIND_DISTRICTS]
        self.assertEqual([(t["state_code"], t["outcome"]) for t in bad], [("12", md.O_UNAVAILABLE)])
        self.assertIn("12 Beta", r["geography"]["states_without_verified_district_list"])

    def test_missing_report_blocks_the_next_invocation_until_regenerated(self):
        out = self.phase_a_done()
        for p in out["report"]:
            Path(p).unlink()
        n = len(self.fake.calls)
        code, out2 = self.discover()
        self.assertEqual(code, mc.EXIT_REFUSED)
        self.assertTrue(any("has no phase report" in r for r in out2["reasons"]), out2)
        code, out3 = self.run_cli("report", "--phase", "A", "--authorization-id", "M3-A-T", "--run-id", "1")
        self.assertEqual(code, mc.EXIT_OK, out3)
        code, out4 = self.discover(max_requests=5)       # at most the 7 requests the authorization has left
        self.assertEqual((code, out4["status"]), (mc.EXIT_OK, "COMPLETED"), out4)
        self.assertEqual(len(self.fake.calls), n, "a completed phase sends nothing")

    def test_reports_are_never_overwritten(self):
        out = self.phase_a_done()
        first = {p: Path(p).read_bytes() for p in out["report"]}
        code, out2 = self.run_cli("report", "--phase", "A", "--authorization-id", "M3-A-T", "--run-id", "1")
        self.assertEqual(code, mc.EXIT_OK)
        self.assertTrue(all("_regenerated_" in p for p in out2["report"]))
        for p, data in first.items():
            self.assertEqual(Path(p).read_bytes(), data)

    def test_report_accounts_for_every_task_and_attempt(self):
        self.fake.masters = masters(broken_states=("12",))
        self.save(self.record_a())
        code, out = self.discover()
        r = self.report_json(out)
        in_scope = [t for t in self.tasks() if t["kind"] in (mp.KIND_STATES, mp.KIND_DISTRICTS)]
        self.assertEqual(sum(r["tasks"]["phase_counts_by_category"].values()), len(in_scope))
        listed = {t["task_id"] for t in r["tasks"]["non_completed"]}
        done = {t["task_id"] for t in in_scope if rep.category(t["outcome"]) == rep.COMPLETED}
        self.assertEqual(listed | done, {t["task_id"] for t in self.tasks()})
        self.assertEqual(r["requests"]["authorization"]["used"], self.attempts())
        self.assertEqual(r["requests"]["checkpoint_total_after"], self.attempts())


# ============================================================================= checkpoint and archive integrity
class CheckpointIntegrityTests(VCase):
    def test_corrupted_checkpoint_is_refused_and_left_untouched(self):
        self.save(self.record_a())
        self.cp.parent.mkdir(parents=True, exist_ok=True)
        self.cp.write_bytes(b"this is not a sqlite database" * 10)
        before = self.cp.read_bytes()
        code, out = self.discover()
        self.assert_refused_nothing_written(code, out, "checkpoint")
        self.assertEqual(self.cp.read_bytes(), before)

    def test_tampered_or_missing_discovery_evidence_blocks_the_next_invocation(self):
        self.phase_a_done()
        st = next(t for t in self.tasks(mp.KIND_DISTRICTS) if t["context"]["state_code"] == "11")
        body = self.raw / st["evidence"]["body_rel"]
        original = body.read_bytes()
        body.write_bytes(original.replace(b"North", b"Nurth"))
        n = len(self.fake.calls)
        code, out = self.discover()
        self.assertEqual(code, mc.EXIT_REFUSED)
        self.assertTrue(any("ARCHIVE_CHECKSUM_MISMATCH" in r for r in out["reasons"]), out)
        body.unlink()
        code, out = self.discover()
        self.assertTrue(any("ARCHIVE_UNREADABLE" in r for r in out["reasons"]), out)
        self.assertEqual(len(self.fake.calls), n)

    def test_archive_write_failure_during_a_run_is_a_fatal_stop_with_a_report(self):
        self.save(self.record_a())
        real = ResponseArchive.store
        calls = {"n": 0}

        def failing(self_, **kw):
            calls["n"] += 1
            if calls["n"] == 2:
                raise ArchiveWriteError("[Errno 28] No space left on device")
            return real(self_, **kw)
        with mock.patch.object(ResponseArchive, "store", failing):
            code, out = self.discover()
        self.assertEqual((code, out["status"]), (mc.EXIT_STOP, "FATAL_LOCAL_ERROR"), out)
        self.assertEqual(len(self.fake.calls), 2, "nothing is sent after the failed write")
        self.assertTrue(self.report_json(out))


# ============================================================================= disk preflight
class DiskPreflightTests(VCase):
    def test_insufficient_space_is_refused_before_the_checkpoint_whatever_the_approval(self):
        self.save(self.record_a())
        self.disk = lambda p: Usage(10 ** 9, 10 ** 9, 10 ** 6)
        code, out = self.discover()
        self.assert_refused_nothing_written(code, out, "disk preflight did not pass")
        self.assertEqual(out["preflight"]["decision"], "BLOCKED_INSUFFICIENT_SPACE")
        self.assertFalse(self.cp.exists())

    def test_uncertain_estimate_needs_an_approval_reference_and_measured_sizes_do_not(self):
        self.save(self.record_a())
        code, out = self.run_cli("discover", "--phase", "A", "--authorization-id", "M3-A-T", "--max-requests", "5")
        self.assert_refused_nothing_written(code, out, "disk preflight did not pass")
        self.assertEqual(out["preflight"]["decision"], "NEEDS_OPERATOR_APPROVAL")
        code, out = self.run_cli("preflight", "--max-requests", "5", "--measured-sizes", "--bytes-per-response", "3000")
        self.assertEqual((code, out["decision"]), (mc.EXIT_OK, "PROCEED"))
        code, out = self.run_cli("preflight", "--max-requests", "5", *APPROVAL)
        self.assertEqual((code, out["decision"]), (mc.EXIT_OK, "PROCEED_WITH_OPERATOR_APPROVAL"))
        self.assertEqual(out["operator_approval"], "OP-TEST-1")

    def test_unmeasurable_drive_and_invalid_inputs_are_refused(self):
        self.save(self.record_a())

        def broken(p):
            raise OSError("device not ready")
        self.disk = broken
        code, out = self.discover()
        self.assert_refused_nothing_written(code, out, "disk preflight did not pass")
        self.disk = lambda p: PLENTY
        code, out = self.run_cli("preflight", "--max-requests", "5", "--bytes-per-response", "-1", *APPROVAL)
        self.assertEqual((code, out["decision"]), (mc.EXIT_REFUSED, "BLOCKED_INVALID_INPUT"))

    def test_preflight_charges_the_invocation_worst_case_and_one_drive_once(self):
        code, out = self.run_cli("preflight", "--max-requests", "20", *APPROVAL)
        est = out["estimate"]["inputs"]
        self.assertEqual(est["planned_requests"], 20)
        self.assertEqual(len(out["drives"]), 1)
        self.assertEqual(len(out["drives"][0]["targets"]), 3)


# ============================================================================= network failures
class NetworkFailureTests(VCase):
    def test_transport_exceptions_are_retried_charged_and_the_phase_continues(self):
        self.save(self.record_a(cap=12, per_run=12))

        def flaky(req):
            if (req.json_body or {}).get("statecode") == "12":
                raise ConnectionResetError(10054, "reset by peer")
            return self.fake(req)
        code, out = self.discover(max_requests=12, transport_factory=lambda cfg: flaky)
        self.assertEqual(out["status"], "COMPLETED", out)
        d = {t["context"]["state_code"]: t for t in self.tasks(mp.KIND_DISTRICTS)}
        self.assertEqual(d["12"]["outcome"], md.O_TRANSIENT)
        self.assertEqual(d["12"]["attempts"], 4)                          # 1 + 3 client retries, all charged
        self.assertEqual(self.attempts(), 6)
        self.assertEqual(out["outcome"]["outcome"], "PAUSED_NEXT_INVOCATION")

    def test_consecutive_failures_open_the_circuit_and_stop(self):
        self.phase_a_done()
        self.save(self.record_a(), self.record_b(cap=20))

        def down(req):
            raise TimeoutError("timed out")
        code, out = self.discover("B", "M3-B-T", 20, transport_factory=lambda cfg: down)
        self.assertEqual((code, out["status"]), (mc.EXIT_STOP, "CIRCUIT_OPEN"), out)
        self.assertLessEqual(out["requests"]["sent_this_invocation"], 20)

    def test_long_retry_after_defers_and_nothing_is_sent_before_the_deadline(self):
        self.save(self.record_a())
        limited = RawResponse(429, [("Content-Type", "application/json"), ("Retry-After", "600")],
                              b'{"message":"slow down"}', 3)
        self.fake.push(limited)
        code, out = self.discover()
        self.assertIn(out["outcome"]["class"], (rep.PAUSE, rep.STOP), out)
        n = len(self.fake.calls)
        code, out = self.discover()
        self.assertEqual(len(self.fake.calls), n, out)


# ============================================================================= IR-3 dates and revisit rounds
class DateWindowTests(VCase):
    def test_segments_and_explicit_refusals(self):
        now = "2026-12-03T06:00:00+00:00"
        code, out = self.run_cli("dates", "--now", now)
        self.assertEqual(code, mc.EXIT_OK)
        self.assertEqual(out["segments"], [{"kind": mt.BULK, "start": "2020-01-01", "end_inclusive": "2026-11-30",
                                            "provisional": False}])
        refusals = [(["--start", "2019-12-31"], "before the M3 collection start"),
                    (["--end", "2026-12-02"], "inside the running month"),
                    (["--end", "2027-01-01"], "a future date"),
                    (["--start", "2026-06-01", "--end", "2026-05-31"], "is after end"),
                    (["--start", "2027-01-01"], "in the future"),
                    (["--end", "2026-11-30", "--include-recent"], "cannot be combined")]
        for extra, fragment in refusals:
            with self.subTest(extra):
                code, out = self.run_cli("dates", "--now", now, *extra)
                self.assertEqual(code, mc.EXIT_REFUSED, out)
                self.assertIn(fragment, out["error"])
        code, out = self.run_cli("dates", "--now", "2026-12-03T06:00:00")             # naive clock
        self.assertEqual(code, mc.EXIT_REFUSED)
        self.assertIn("naive datetime refused", out["error"])

    def test_explicit_range_is_never_shortened(self):
        seg = mt.collection_segments(datetime(2026, 12, 3, tzinfo=timezone.utc), date(2021, 3, 15), date(2022, 2, 28))
        self.assertEqual(seg["segments"][0]["start"], "2021-03-15")
        self.assertEqual(seg["segments"][0]["end_inclusive"], "2022-02-28")

    def test_recent_segment_is_separate_provisional_and_never_contains_today(self):
        for when, expected in ((datetime(2026, 12, 3, 6, tzinfo=timezone.utc), ("2026-12-01", "2026-12-02")),
                               (datetime(2026, 12, 31, 19, tzinfo=timezone.utc), ("2027-01-01", None)),     # IST next day
                               (datetime(2024, 3, 1, 0, tzinfo=timezone.utc), ("2024-03-01", None))):
            seg = mt.collection_segments(when, include_recent=True)
            bulk = [s for s in seg["segments"] if s["kind"] == mt.BULK][0]
            recent = [s for s in seg["segments"] if s["kind"] == mt.RECENT]
            today = mt.local_today(when)
            self.assertLess(date.fromisoformat(bulk["end_inclusive"]), date(today.year, today.month, 1))
            if expected[1] is None:
                self.assertEqual(recent, [], seg)
            else:
                self.assertEqual((recent[0]["start"], recent[0]["end_inclusive"]), expected)
                self.assertTrue(recent[0]["provisional"])
                self.assertLess(date.fromisoformat(recent[0]["end_inclusive"]), today)
                self.assertGreater(date.fromisoformat(recent[0]["start"]), date.fromisoformat(bulk["end_inclusive"]))

    def test_policy_start_agrees_with_the_project_configuration(self):
        project = json.loads((PROJECT_ROOT / "config/project.json").read_text(encoding="utf-8"))
        self.assertEqual(mt.COLLECTION_START.isoformat(), project["temporal_scope"]["collection_start_date"])
        self.assertEqual(self.ws.cfg.start_date(), mt.COLLECTION_START)

    def test_revisit_rounds_use_their_own_storage_that_both_guards_allow(self):
        for n in (1, 2, 24):
            st = rv.round_storage(n)
            for rel in (st["checkpoint"], st["raw_dir"] + "/responses/data/w/a.body"):
                self.assertTrue(m3_paths.m3_path_allowed(rel), rel)
                self.assertTrue(verify_m0.is_m3_collection_path(rel), rel)
            self.assertNotEqual(st["checkpoint"], rv.round_storage(0)["checkpoint"])


# ============================================================================= status, draft, no network
class OperatorCommandTests(VCase):
    def test_status_reports_budget_tasks_and_blockers(self):
        self.phase_a_done()
        code, out = self.run_cli("status")
        self.assertEqual(code, mc.EXIT_OK)
        a = next(x for x in out["authorizations"] if x["authorization_id"] == "M3-A-T")
        self.assertEqual((a["used"], a["cap"], a["remaining"]), (3, 10, 7))
        self.assertEqual(out["discovery_tasks"]["by_kind_and_category"][mp.KIND_DISTRICTS], {rep.COMPLETED: 2})
        self.assertEqual(out["missing_reports"], {"M3-A-T": []})
        self.assertEqual(out["network_requests_sent"], 0)
        # IR-1 is applied in collector._client (ADR-0014); the live flag still blocks every live decision
        self.assertTrue(out["collector_integration_applied"])
        # (this test opens the flag with mock.patch, so nothing standing blocks; the production flag is tested
        # by M2CollectorBarrierTests and the production-refusal tests)
        self.assertNotIn("IR-1 not applied", " ".join(out["live_blockers"]))

    def test_record_hash_of_a_register_hashes_each_record_and_status_shows_record_problems(self):
        good = self.record_a()
        edited = self.record_a(aid="M3-A-EDIT")
        edited["max_requests"] = 999                                   # edited after hashing
        self.save(good, edited)
        code, out = self.run_cli("record-hash", str(self.register))
        self.assertEqual(code, mc.EXIT_OK)
        by_id = {r["authorization_id"]: r for r in out["records"]}
        self.assertEqual(by_id["M3-A-T"]["record_sha256"], good["record_sha256"])
        self.assertTrue(by_id["M3-A-T"]["matches_recorded"])
        self.assertFalse(by_id["M3-A-EDIT"]["matches_recorded"])
        self.assertNotIn("record_sha256", out, "a register is never hashed as a whole")
        code, st = self.run_cli("status")
        probs = {a["authorization_id"]: a["record_problems"] for a in st["authorizations"]}
        self.assertEqual(probs["M3-A-T"], [])
        self.assertTrue(any("record_sha256 does not match" in p for p in probs["M3-A-EDIT"]))

    def test_draft_from_an_archived_state_list_is_never_active(self):
        self.phase_a_done()
        out_rel = self.ws.dir.relative_to(PROJECT_ROOT) / "draft.json"
        code, out = self.run_cli("draft", "--authorization-id", "M3-A-NEXT", "--out", str(out_rel),
                                 "--source-checkpoint", str(self.cp))
        self.assertEqual((code, out["status"]), (mc.EXIT_OK, "DRAFT_WRITTEN"), out)
        doc = json.loads((PROJECT_ROOT / out_rel).read_text(encoding="utf-8"))
        rec = doc["draft_record"]
        self.assertEqual((rec["status"], rec["max_requests"]), (gate.DRAFT, 6))          # 1 + 2 + max(3, 1)
        self.assertEqual(rec["scope"]["expected_state_codes"], ["11", "12"])
        self.assertEqual(sorted(rec["scope"]["task_ids"]), md.scope_task_ids(self.dataset, "A", ["11", "12"]))
        self.save(rec)
        code, refused = self.discover(aid="M3-A-NEXT")
        self.assertEqual(code, mc.EXIT_REFUSED)
        self.assertTrue(any("is DRAFT, not ACTIVE" in r for r in refused["reasons"]))
        code, again = self.run_cli("draft", "--authorization-id", "X", "--out", str(out_rel), "--source-checkpoint", str(self.cp))
        self.assertEqual(code, mc.EXIT_REFUSED, "an existing draft is never overwritten")
        code, data = self.run_cli("draft", "--authorization-id", "X", "--out", "data/audit/m3/x.json",
                                  "--source-checkpoint", str(self.cp))
        self.assertEqual(code, mc.EXIT_REFUSED)

    def test_the_project_phase_a_draft_revision_is_draft_and_matches_the_reviewed_scope(self):
        base = PROJECT_ROOT / "docs/architecture/m3_planning"
        old = json.loads((base / "M3_phase_A_authorization_draft.json").read_text(encoding="utf-8"))["draft_record"]
        doc = json.loads((base / "M3_phase_A_authorization_draft_rev2.json").read_text(encoding="utf-8"))
        new = doc["draft_record"]
        self.assertEqual(new["status"], gate.DRAFT)
        self.assertEqual((new["max_requests"], new["per_run_limit"]), (37, 20))
        self.assertEqual(sorted(new["scope"]["task_ids"]), sorted(old["scope"]["task_ids"]))
        self.assertEqual(len(new["scope"]["expected_state_codes"]), 32)
        self.assertEqual(sorted(new["scope"]["task_ids"]),
                         md.scope_task_ids("GWATERLVL", "A", new["scope"]["expected_state_codes"]))
        self.assertEqual(new["record_sha256"], gate.record_sha256(new))
        self.assertEqual(doc["requirement"]["cap"], 37)
        # 2026-12-03: the user activated this draft; the register may exist only in the recorded Phase A state
        if (PROJECT_ROOT / "config/m3_authorizations.json").exists():
            assert_recorded_phase_a_authorization(self)

    def test_no_command_touches_a_socket(self):
        def boom(*a, **k):
            raise AssertionError("network access attempted")
        self.save(self.record_a())
        with mock.patch.object(socket.socket, "connect", boom), mock.patch.object(urllib.request, "urlopen", boom), \
                mock.patch.object(socket, "create_connection", boom):
            with mock.patch.object(gate, "M2_GATE_INTEGRATION", False):
                for argv in (("status",), ("dates", "--now", "2026-12-03T06:00:00+00:00"),
                             ("preflight", "--max-requests", "3", *APPROVAL)):
                    self.assertIn(self.run_cli(*argv)[0], (mc.EXIT_OK,))
                code, out = self.discover(transport_factory=None)              # production factory, production gate
                self.assertEqual(code, mc.EXIT_REFUSED)
            code, out = self.discover()                                          # gate open: the fake transport only
            self.assertEqual(out["status"], "COMPLETED", out)


if __name__ == "__main__":
    unittest.main()
