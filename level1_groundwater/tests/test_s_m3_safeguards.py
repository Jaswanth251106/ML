"""Group S: M3 pre-collection safeguards (execution gate, date policy, disk preflight, path protection,
manifest extension, national coverage recheck, network isolation).

Everything runs offline in temporary folders under logs/ (or a stand-in project root). The module-level
guard fails the group if the real data/ tree changes or data/audit/m3 appears.
"""
from __future__ import annotations

import ast
import collections
import json
import socket
import tempfile
import unittest
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from level1_groundwater.src import api_contract as ac
from level1_groundwater.src import collector as col
from level1_groundwater.src import m3_gate as gate
from level1_groundwater.src import m3_paths as paths
from level1_groundwater.src import m3_planning as mp
from level1_groundwater.src import m3_preflight as pre
from level1_groundwater.src import m3_time as mt
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.config import PROJECT_ROOT, UnsafePathError

from .fakes import series
from .m3_support import PREFLIGHT_OK, PROJECT_OK, DataTreeGuard, active_record, add_tagged_attempts
from .test_q_m3_planning import PlanningCase

GUARD = DataTreeGuard()


def setUpModule():
    GUARD.start()


def tearDownModule():
    GUARD.check()


IST = mt.IST
UTC = timezone.utc


# ----------------------------------------------------------------------------- §4D last complete month
class LastCompleteMonthTests(unittest.TestCase):
    def test_brief_example_and_every_hour_of_the_day(self):
        for h in range(24):
            now = datetime(2026, 12, 2, h, 30, tzinfo=IST)
            self.assertEqual(mt.last_complete_month(now), (date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(mt.collection_end(datetime(2026, 12, 2, 9, tzinfo=UTC)), date(2026, 11, 30))

    def test_year_boundary(self):
        self.assertEqual(mt.last_complete_month(datetime(2027, 1, 1, 0, 0, tzinfo=IST)),
                         (date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual(mt.last_complete_month(datetime(2026, 12, 31, 23, 59, 59, tzinfo=IST)),
                         (date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(mt.last_complete_month(datetime(2027, 1, 15, tzinfo=IST))[1], date(2026, 12, 31))

    def test_leap_years_and_month_lengths(self):
        cases = {2028: date(2028, 2, 29), 2027: date(2027, 2, 28), 2000: date(2000, 2, 29), 2100: date(2100, 2, 28)}
        for year, last in cases.items():
            self.assertEqual(mt.last_complete_month(datetime(year, 3, 1, 12, tzinfo=IST)), (date(year, 2, 1), last))
        self.assertEqual(mt.last_complete_month(datetime(2026, 5, 1, tzinfo=IST))[1], date(2026, 4, 30))
        self.assertEqual(mt.last_complete_month(datetime(2026, 8, 1, tzinfo=IST))[1], date(2026, 7, 31))

    def test_timezone_is_ist_and_the_clock_is_supplied(self):
        # 2026-11-30 23:59:59 IST is 18:29:59 UTC: November is still running in India
        self.assertEqual(mt.last_complete_month(datetime(2026, 11, 30, 18, 29, 59, tzinfo=UTC))[1], date(2026, 10, 31))
        # 2026-12-01 00:00 IST is 2026-11-30 18:30 UTC: November is complete, though it is still Nov 30 in UTC
        self.assertEqual(mt.last_complete_month(datetime(2026, 11, 30, 18, 30, tzinfo=UTC))[1], date(2026, 11, 30))
        for bad in (datetime(2026, 12, 2, 10, 0), date(2026, 12, 2), "2026-12-02", None):
            with self.assertRaises(mt.DatePolicyError):
                mt.last_complete_month(bad)

    def test_future_and_running_month_end_dates_are_refused(self):
        now = datetime(2026, 12, 2, 10, tzinfo=IST)
        self.assertEqual(mt.collection_end(now, date(2026, 11, 30)), date(2026, 11, 30))
        self.assertEqual(mt.collection_end(now, date(2024, 1, 31)), date(2024, 1, 31))
        for bad in (date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2027, 1, 1)):
            with self.assertRaises(mt.DatePolicyError) as cm:
                mt.collection_end(now, bad)
            self.assertIn("future" if bad > date(2026, 12, 2) else "running month", str(cm.exception))
        with self.assertRaises(mt.DatePolicyError):
            mt.collection_end(now, datetime(2026, 11, 30, 0, 0))

    def test_agrees_with_the_planning_end_policy_every_day(self):
        d = date(2019, 12, 25)
        while d < date(2030, 1, 10):
            self.assertEqual(mt.last_complete_month(datetime(d.year, d.month, d.day, 12, tzinfo=IST))[1],
                             mp.planning_end(d, "LAST_COMPLETE_MONTH"), d)
            d += timedelta(days=1)


# ----------------------------------------------------------------------------- §4A execution gate
class GateCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="m3gate_", dir=PROJECT_ROOT / "logs")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.cp = self.dir / "collection" / "cp.sqlite"
        self.ids = ["task-a", "task-b", "task-c"]
        self.planned = [{"task_id": t, "kind": mp.KIND_DISTRICTS} for t in self.ids]
        self.rec = active_record("M3-A-TEST-1", "A", self.cp, 35, 35, [mp.KIND_STATES, mp.KIND_DISTRICTS], self.ids)

    def make_checkpoint(self):
        self.cp.parent.mkdir(parents=True, exist_ok=True)
        Checkpoint(self.cp, profile="collection").close()

    def decide(self, **kw):
        args = dict(phase="A", authorization_id="M3-A-TEST-1", max_requests=10, checkpoint=self.cp,
                    profile_name="collection", planned=self.planned, project_cfg=PROJECT_OK, preflight=PREFLIGHT_OK,
                    register=([self.rec], []), forbidden_checkpoints=[self.dir / "sample.sqlite"])
        args.update(kw)
        return gate.evaluate(**args)

    def assertRefused(self, d, fragment):
        self.assertFalse(d.allowed)
        self.assertEqual(d.max_sendable, 0)
        self.assertTrue(any(fragment in r for r in d.reasons), d.reasons)


class GateTests(GateCase):
    def test_everything_valid_is_still_blocked_by_the_m2_integration(self):
        # 2026-12-03: the production flag is True for M3 Phase A; the closed-flag behaviour is pinned by
        # patching it False here (assertions unchanged).
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", False):
            d = self.decide()
        self.assertEqual(d.reasons, (gate.M2_INTEGRATION_BLOCK,))
        self.assertRefused(d, "BLOCKED_BY_M2_INTEGRATION")

    def test_allowed_only_with_every_condition_and_the_integration(self):
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            d = self.decide()
        self.assertTrue(d.allowed, d.reasons)
        self.assertEqual((d.max_sendable, d.checkpoint_ceiling), (10, 35))
        self.assertEqual(d.run_tag, "m3-A:M3-A-TEST-1")
        self.assertEqual(set(d.authorized_task_ids), set(self.ids))

    def test_missing_authorization(self):
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            for aid in (None, "", "   "):
                self.assertRefused(self.decide(authorization_id=aid), "no authorization ID")
            self.assertRefused(self.decide(authorization_id="M3-A-OTHER"), "not recorded")
            self.assertRefused(self.decide(register=([], [])), "not recorded")

    def test_missing_or_non_positive_limit_never_means_unlimited(self):
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            for bad in (None, 0, -1, True, False, "5", 2.0, float("inf")):
                self.assertRefused(self.decide(max_requests=bad), "max_requests must be a positive integer")

    def test_authorization_must_be_unique_active_unedited_and_for_this_phase(self):
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            self.assertRefused(self.decide(register=([self.rec, dict(self.rec)], [])), "not unique")
            for status in (gate.DRAFT, gate.REVOKED, gate.CLOSED):
                r = dict(self.rec, status=status)
                r["record_sha256"] = gate.record_sha256(r)
                self.assertRefused(self.decide(register=([r], [])), "not ACTIVE")
            edited = dict(self.rec, max_requests=3500)          # raised without re-recording: hash mismatch
            self.assertRefused(self.decide(register=([edited], [])), "record_sha256 does not match")
            self.assertRefused(self.decide(phase="B", planned=[{"task_id": "task-a", "kind": mp.KIND_AGENCIES}]),
                               "for phase 'A', not 'B'")
            bad_ep = active_record("M3-A-TEST-1", "A", self.cp, 35, 35, [mp.KIND_AGENCIES], self.ids)
            self.assertRefused(self.decide(register=([bad_ep], [])), "not allowed in phase A")
            no_by = dict(self.rec, authorized_by="")
            no_by["record_sha256"] = gate.record_sha256(no_by)
            self.assertRefused(self.decide(register=([no_by], [])), "authorized_by is required")

    def test_scope_and_checkpoint_must_match(self):
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            extra = self.planned + [{"task_id": "task-new-state", "kind": mp.KIND_DISTRICTS}]
            self.assertRefused(self.decide(planned=extra), "outside the authorized scope")
            agency = self.planned + [{"task_id": "task-a", "kind": mp.KIND_AGENCIES}]
            self.assertRefused(self.decide(planned=agency), "outside the authorization's endpoints")
            self.assertRefused(self.decide(checkpoint=self.dir / "other.sqlite"), "names checkpoint")
            data_rec = active_record("M3-D-1", "D", self.cp, 50, 50, ["data"], scope_id="scope-1")
            self.assertRefused(self.decide(phase="D", authorization_id="M3-D-1", register=([data_rec], []),
                                           planned=[{"task_id": "w1", "kind": "data"}], manifest_scope_id="scope-2"),
                               "manifest scope")

    def test_the_m2_sample_budget_is_never_reused(self):
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            sample = self.dir / "sample.sqlite"
            rec = active_record("M3-A-S", "A", sample, 35, 35, [mp.KIND_DISTRICTS], self.ids)
            self.assertRefused(self.decide(authorization_id="M3-A-S", checkpoint=sample, register=([rec], [])),
                               "M2 sample")
            self.assertRefused(self.decide(profile_name="sample"), "M2 sample")
            # a checkpoint recorded under the sample profile is refused whatever its path
            self.cp.parent.mkdir(parents=True)
            Checkpoint(self.cp, profile="sample").close()
            self.assertRefused(self.decide(), "M2 sample")

    def test_budget_comes_from_the_durable_ledger(self):
        self.make_checkpoint()
        add_tagged_attempts(self.cp, gate.run_tag("A", "M3-A-TEST-1"), 30)
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            d = self.decide(max_requests=5)
            self.assertTrue(d.allowed, d.reasons)
            self.assertEqual((d.used_by_authorization, d.max_sendable), (30, 5))
            self.assertRefused(self.decide(max_requests=6), "budget insufficient")
            add_tagged_attempts(self.cp, gate.run_tag("A", "M3-A-TEST-1"), 5)       # exhausted: 35/35
            self.assertRefused(self.decide(max_requests=1), "0 of 35 requests left")

    def test_untagged_attempts_count_against_the_checkpoint_ceiling(self):
        self.make_checkpoint()
        add_tagged_attempts(self.cp, "discover", 33)                 # e.g. an M2 CLI run on the M3 checkpoint
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            self.assertRefused(self.decide(max_requests=3), "exceeds the sum of ACTIVE authorizations")
            self.assertTrue(self.decide(max_requests=2).allowed)

    def test_per_run_limit(self):
        rec = active_record("M3-A-TEST-1", "A", self.cp, 35, 12, [mp.KIND_STATES, mp.KIND_DISTRICTS], self.ids)
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            self.assertRefused(self.decide(register=([rec], []), max_requests=13), "per-run limit")
            self.assertTrue(self.decide(register=([rec], []), max_requests=12).allowed)

    def test_milestones_and_preflight(self):
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            m2_pending = {"current_milestone": "M3", "milestones": [{"id": "M2", "status": "REVIEW PENDING"},
                                                                     {"id": "M3", "status": "IN PROGRESS"}]}
            self.assertRefused(self.decide(project_cfg=m2_pending), "M2 is 'REVIEW PENDING'")
            m3_not = {"milestones": [{"id": "M2", "status": "COMPLETED"}, {"id": "M3", "status": "NOT STARTED"}]}
            self.assertRefused(self.decide(project_cfg=m3_not), "M3 is 'NOT STARTED'")
            self.assertRefused(self.decide(project_cfg={}), "M2 is None")
            for p in (None, {}, {"decision": pre.NEEDS_APPROVAL}, {"decision": pre.BLOCKED_SPACE}):
                self.assertRefused(self.decide(preflight=p), "disk preflight did not pass")
            self.assertTrue(self.decide(preflight={"decision": pre.PROCEED_APPROVED}).allowed)

    def test_every_failed_condition_is_listed(self):
        d = self.decide(max_requests=None, authorization_id=None, project_cfg={}, preflight=None, profile_name="sample")
        self.assertGreaterEqual(len(d.reasons), 6)

    def test_register_file_rules_and_the_real_register_has_no_active_record(self):
        missing = self.dir / "none.json"
        self.assertEqual(gate.load_register(missing), ([], []))
        bad = self.dir / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        self.assertTrue(gate.load_register(bad)[1])
        wrong = self.dir / "wrong.json"
        wrong.write_text(json.dumps([self.rec]), encoding="utf-8")
        self.assertTrue(gate.load_register(wrong)[1])
        ok = self.dir / "ok.json"
        ok.write_text(json.dumps({"schema": gate.REGISTER_SCHEMA, "records": [self.rec]}), encoding="utf-8")
        self.assertEqual(gate.load_register(ok), ([self.rec], []))
        real = gate.register_path_is_absent_or_inactive()
        if real["active"]:
            # 2026-12-03: the user activated M3-A-0001 (Phase A), M3-B-0001 (Phase B), M3-C-0001 (Phase C) and the
            # Coimbatore diagnostics M3-C-DIAG-0001/0002 and the May pilot M3-C-MAY-PILOT-0001; the ACTIVE records
            # must be exactly those, each equal to its reviewed draft
            from level1_groundwater.tests.test_w_m3_integration import assert_recorded_phase_a_authorization
            self.assertEqual(real["active"], 36, "unexpected number of ACTIVE M3 authorizations in the real register")
            assert_recorded_phase_a_authorization(self)

    def test_the_phase_a_draft_record_is_not_active_and_is_refused(self):
        draft_path = PROJECT_ROOT / "docs/architecture/m3_planning/M3_phase_A_authorization_draft.json"
        doc = json.loads(draft_path.read_text(encoding="utf-8"))
        rec = doc["draft_record"]
        self.assertEqual(rec["status"], gate.DRAFT)
        self.assertEqual(rec["record_sha256"], gate.record_sha256(rec))
        self.assertEqual(rec["max_requests"], doc["recomputed"]["cap_new_checkpoint"])
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", True):
            d = gate.evaluate(phase="A", authorization_id=rec["authorization_id"], max_requests=1,
                              checkpoint=PROJECT_ROOT / rec["checkpoint"], profile_name="collection", planned=[],
                              project_cfg=PROJECT_OK, preflight=PREFLIGHT_OK, register=([rec], []))
        self.assertRefused(d, "not ACTIVE")


# ----------------------------------------------------------------------------- §4F disk preflight
Usage = collections.namedtuple("Usage", "total used free")
GiB = 1024 ** 3


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="m3pre_", dir=PROJECT_ROOT / "logs")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.targets = [self.dir / "raw" / "collection", self.dir / "checkpoints", self.dir / "audit" / "m3"]

    def disk(self, free):
        calls = []

        def usage(p):
            calls.append(Path(p))
            return Usage(10 * free, 9 * free, free)
        return usage, calls

    def measured(self, n=35, bpr=600_000.0):
        return pre.SpaceInputs(planned_requests=n, bytes_per_response=bpr,
                               basis={k: pre.MEASURED for k in ("bytes_per_response", "sidecar_bytes",
                                                                 "checkpoint_bytes_per_request")})

    def test_component_arithmetic(self):
        i = pre.SpaceInputs(planned_requests=10, bytes_per_response=5000, sidecar_bytes=1000, cluster_bytes=4096,
                            checkpoint_bytes_per_request=100, checkpoint_journal_bytes=1000, audit_bytes=500,
                            safety_margin_ratio=0.5, basis={"bytes_per_response": pre.MEASURED,
                                                            "sidecar_bytes": pre.MEASURED,
                                                            "checkpoint_bytes_per_request": pre.MEASURED})
        e = pre.estimate(i)["expected"]
        self.assertEqual((e["responses"], e["sidecars"]), (50_000, 10_000))
        self.assertEqual(e["raw_file_overhead"], 10 * (8192 + 4096) - 60_000)
        self.assertEqual((e["checkpoint_growth"], e["audit_output"]), (2000, 500))
        sub = 50_000 + 10_000 + 62_880 + 2000 + 500
        self.assertEqual((e["safety_margin"], e["total"]), (sub // 2, sub + sub // 2))
        self.assertFalse(pre.estimate(i)["uncertain"])

    def test_sufficient_measured_space_proceeds_and_one_drive_is_charged_once(self):
        usage, calls = self.disk(100 * GiB)
        out = pre.preflight(self.targets, self.measured(), disk_usage=usage)
        self.assertEqual(out["decision"], pre.PROCEED)
        self.assertEqual(len(out["drives"]), 1)
        self.assertEqual(len(calls), 1)

    def test_insufficient_space_blocks_whatever_the_approval(self):
        usage, _ = self.disk(1 * GiB)                  # below the 5 GiB reserve alone
        for approval in (None, "OPERATOR-APPROVAL-1"):
            out = pre.preflight(self.targets, self.measured(), operator_approval=approval, disk_usage=usage)
            self.assertEqual(out["decision"], pre.BLOCKED_SPACE)
        big = self.measured(n=100_000, bpr=1_000_000.0)       # ~100 GB of responses
        out = pre.preflight(self.targets, big, disk_usage=self.disk(50 * GiB)[0])
        self.assertEqual(out["decision"], pre.BLOCKED_SPACE)

    def test_uncertain_estimate_needs_operator_approval_and_upper_bound_room(self):
        assumed = pre.SpaceInputs(planned_requests=35, bytes_per_response=600_000.0)
        self.assertTrue(pre.estimate(assumed)["uncertain"])
        roomy = self.disk(100 * GiB)[0]
        self.assertEqual(pre.preflight(self.targets, assumed, disk_usage=roomy)["decision"], pre.NEEDS_APPROVAL)
        self.assertEqual(pre.preflight(self.targets, assumed, operator_approval="  ", disk_usage=roomy)["decision"],
                         pre.NEEDS_APPROVAL)
        ok = pre.preflight(self.targets, assumed, operator_approval="OPERATOR-APPROVAL-1", disk_usage=roomy)
        self.assertEqual(ok["decision"], pre.PROCEED_APPROVED)
        huge = pre.SpaceInputs(planned_requests=10_000, bytes_per_response=1_000_000.0)    # upper bound ~30 GB
        tight = self.disk(int(huge_expected(huge) + 1))[0]
        self.assertEqual(pre.preflight(self.targets, huge, operator_approval="A-1", disk_usage=tight)["decision"],
                         pre.BLOCKED_SPACE)

    def test_invalid_inputs_and_unmeasurable_drives_block(self):
        usage = self.disk(100 * GiB)[0]
        for n in (None, -1, True, 3.5):
            out = pre.preflight(self.targets, pre.SpaceInputs(planned_requests=n, bytes_per_response=1.0),
                                disk_usage=usage)
            self.assertEqual(out["decision"], pre.BLOCKED_INPUT, n)
        for bpr in (float("nan"), -1.0, None):
            out = pre.preflight(self.targets, pre.SpaceInputs(planned_requests=1, bytes_per_response=bpr), disk_usage=usage)
            self.assertEqual(out["decision"], pre.BLOCKED_INPUT, bpr)
        self.assertEqual(pre.preflight([], self.measured(), disk_usage=usage)["decision"], pre.BLOCKED_INPUT)

        def broken(_p):
            raise OSError("device not ready")
        self.assertEqual(pre.preflight(self.targets, self.measured(), disk_usage=broken)["decision"], pre.BLOCKED_SPACE)

    def test_preflight_writes_nothing(self):
        pre.preflight(self.targets, self.measured(), disk_usage=self.disk(100 * GiB)[0])
        self.assertEqual(list(self.dir.iterdir()), [])


def huge_expected(i: pre.SpaceInputs) -> int:
    return pre.estimate(i)["expected"]["total"] + i.reserve_bytes


# ----------------------------------------------------------------------------- §4G path protection
class PathGuardTests(unittest.TestCase):
    ALLOWED = ["data/raw/groundwater/collection/master_agencies/a.body",
               "data/raw/groundwater/collection/data/2024/x.meta.json",
               "data/raw/groundwater/revisit/R01/data/x.body", "data/raw/groundwater/revisit/R99/x.json",
               "data/processed/groundwater/collection/observations.csv",
               "data/checkpoints/groundwater.sqlite", "data/checkpoints/groundwater_revisit_R07.sqlite"]
    FORBIDDEN = ["data/raw/groundwater/collection_old/a.body", "data/raw/groundwater/collection/a.sqlite",
                 "data/raw/groundwater/collection/a.exe", "data/raw/groundwater/collection/",
                 "data/raw/groundwater/collection", "data/raw/groundwater/revisit/R1/x.body",
                 "data/raw/groundwater/revisit/R00/x.body", "data/raw/groundwater/revisit/R100/x.body",
                 "data/raw/groundwater/revisit/x.body", "data/checkpoints/groundwater.sqlite.bak",
                 "data/checkpoints/groundwater2.sqlite", "data/checkpoints/groundwater_m2_sample.sqlite",
                 "data/checkpoints/groundwater_revisit_R00.sqlite", "data/checkpoints/groundwater_revisit_R7.sqlite",
                 "data/raw/groundwater/m2_sample/x.body", "data/processed/groundwater/m2_sample/x.csv",
                 "data/raw/groundwater/collection/../m2_sample/x.body", "../Aqua/x.body", "/data/raw/x.body",
                 "E:/Aqua/x.body", "data\\raw\\groundwater\\collection\\x.body",
                 "Data/raw/groundwater/collection/x.body", "DATA/checkpoints/groundwater.sqlite",
                 "data/raw/rainfall/x.json", "models/model.joblib", "data/audit/m3/x.md", "", None,
                 "data/checkpoints/groundwater.sqlite-journal", "data/checkpoints/groundwater.sqlite.lock"]

    def test_allowance_is_narrow(self):
        for rel in self.ALLOWED:
            self.assertTrue(paths.m3_path_allowed(rel), rel)
        for rel in self.FORBIDDEN:
            self.assertFalse(paths.m3_path_allowed(rel), rel)

    def test_transient_sqlite_files_only_for_the_runtime_guard(self):
        for rel in ("data/checkpoints/groundwater.sqlite-journal", "data/checkpoints/groundwater.sqlite.lock",
                    "data/checkpoints/groundwater_revisit_R02.sqlite-wal"):
            self.assertFalse(paths.m3_path_allowed(rel))
            self.assertTrue(paths.m3_path_allowed(rel, include_transient=True))
        self.assertFalse(paths.m3_path_allowed("data/checkpoints/groundwater_m2_sample.sqlite-journal", True))

    def test_m3_started_is_strict(self):
        self.assertTrue(paths.m3_started({"current_milestone": "M3", "milestones": [{"id": "M3", "status": "IN PROGRESS"}]}))
        for cfg in ({}, {"current_milestone": "M2", "milestones": [{"id": "M3", "status": "IN PROGRESS"}]},
                    {"current_milestone": "M3", "milestones": [{"id": "M3", "status": "NOT STARTED"}]},
                    {"current_milestone": "M3"}, {"current_milestone": "X", "milestones": []}, None, []):
            self.assertFalse(paths.m3_started(cfg), cfg)

    def test_write_guard_against_a_stand_in_project_root(self):
        tmp = tempfile.TemporaryDirectory(prefix="m3paths_", dir=PROJECT_ROOT / "logs")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "fake_project"
        legacy = Path(tmp.name) / "legacy_project"
        started = {"current_milestone": "M3", "milestones": [{"id": "M3", "status": "IN PROGRESS"}]}
        not_started = {"current_milestone": "M2", "milestones": [{"id": "M3", "status": "NOT STARTED"}]}
        ok = root / "data/raw/groundwater/collection/master_states/x.body"
        self.assertEqual(paths.guard_m3_write(ok, started, root, legacy=[legacy]), ok.resolve())
        self.assertTrue(paths.guard_m3_write(root / "data/audit/m3/report.md", started, root, legacy=[legacy]))
        self.assertTrue(paths.guard_m3_write(root / "logs/m3/x.json", not_started, root, legacy=[legacy]))
        refusals = [(ok, not_started, "has not been started"),
                    (root / "data/raw/groundwater/m2_sample/x.body", started, "not an M3 write area"),
                    (root / "data/checkpoints/groundwater_m2_sample.sqlite", started, "not an M3 write area"),
                    (root / "data/raw/groundwater/collection/../../../../../outside.txt", started, "outside"),
                    (root / "data/raw/groundwater/collection/../../m2_sample/x.body", started, "not an M3 write area"),
                    (legacy / "x.body", started, "outside"),
                    (Path("E:/Aqua/x.body"), started, "outside"),
                    (root / "data/models.joblib", started, "not an M3 write area")]
        for path, cfg, frag in refusals:
            with self.assertRaises(UnsafePathError) as cm:
                paths.guard_m3_write(path, cfg, root, legacy=[legacy])
            self.assertIn(frag, str(cm.exception), path)
        inside_legacy_root = Path(tmp.name)
        with self.assertRaises(UnsafePathError):
            paths.guard_m3_write(root / "logs/x.json", started, root, legacy=[inside_legacy_root])
        self.assertFalse((root / "data").exists(), "the guard must never create anything")

    def test_current_verify_m0_still_forbids_m3_paths_and_the_proposal_documents_the_change(self):
        from tools import verify_m0 as v
        tmp = tempfile.TemporaryDirectory(prefix="m3v0_", dir=PROJECT_ROOT / "logs")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel in self.ALLOWED:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(b"x")
        found = v.find_unexpected_data_files(root, report_areas=({"m1", "m2", "m3"}, True), sample_allowed=True)
        self.assertEqual(sorted(found), sorted(self.ALLOWED), "PL-5: verify_m0 must keep forbidding M3 paths until patched")
        doc = (PROJECT_ROOT / "docs/architecture/m3_planning/M3_verify_m0_path_allowance_proposal.md").read_text(encoding="utf-8")
        for needle in [*paths.M3_DIRS, *paths.M3_FILES, "groundwater_revisit_R", "data/raw/groundwater/revisit/R"]:
            self.assertIn(needle, doc)
        for rel in self.FORBIDDEN:
            if rel and "\\" not in rel:
                self.assertIn(rel, doc, "every negative case must be listed in the proposal")


# ----------------------------------------------------------------------------- §6 manifest, §5 coverage
class ManifestExtensionTests(PlanningCase):
    def collected(self):
        data = {("ALPHA", "NORTH", "CGWB"): series(15, date(2024, 1, 3), district="North", state="Alpha")}
        self.build_registry(data=data)
        col.cmd_plan(self.ctx, [], [], [], ["Alpha|North|CGWB"], "2024-01-01", "2024-02-29", False, False)
        self.assertEqual(col.cmd_collect(self.ctx, "sample", None, {}, None, False)["run_status"], "COMPLETED")

    def manifest(self, **kw):
        with self.reg() as reg:
            return mp.build_manifest(reg, self.ws.cfg, date(2024, 3, 15), date(2024, 1, 1), date(2024, 2, 29),
                                     raw_dir=self.ctx.profile.raw_dir, **kw)

    def test_manifest_is_deterministic(self):
        self.collected()
        a, b = self.manifest(), self.manifest()
        self.assertEqual(mp.canonical_json(a), mp.canonical_json(b))
        with self.reg() as reg:
            c = mp.build_manifest(reg, self.ws.cfg, date(2024, 3, 15), date(2024, 1, 1), date(2024, 2, 29),
                                  raw_dir=self.ctx.profile.raw_dir)
        self.assertEqual(mp.canonical_json(a), mp.canonical_json(c))
        self.assertEqual(len({r["request_id"] for r in a["rows"]}), len(a["rows"]))
        for r in a["rows"]:
            self.assertEqual(r["request_id"], mp.request_id(self.ws.cfg, r["state"], r["district"], r["agency"],
                                                            r["api_startdate"], r["api_enddate"], r["page_size"]))

    def test_no_fictitious_requests_or_completions(self):
        self.collected()
        m = self.manifest()
        with self.reg() as reg:
            uids = {r[0]: r for r in reg.con.execute("SELECT attempt_uid, window_id, body_rel, body_sha256 FROM attempts")}
        for r in m["rows"]:
            if r["checkpoint_status"] == "NOT_REGISTERED":
                self.assertEqual((r["attempt_uids"], r["archived_provenance"], r["valid_page_receipts"],
                                  r["record_count"], r["acquisition_modes_observed"], r["data_attempts"]),
                                 ([], [], 0, None, None, 0), r["manifest_id"])
                self.assertEqual(r["acquisition_mode_basis"], "NOT_COLLECTED")
                continue
            for u in r["attempt_uids"]:
                self.assertEqual(uids[u]["window_id"], r["manifest_id"])
            for p in r["archived_provenance"]:
                self.assertIn(p["attempt_uid"], r["attempt_uids"])
                self.assertEqual(uids[p["attempt_uid"]]["body_sha256"], p["body_sha256"])
            if r["eligibility"] == mp.E_DONE:
                self.assertGreaterEqual(r["valid_page_receipts"], 1)
                self.assertEqual(sum(r["acquisition_modes_observed"].values()), r["record_count"])
        done = [r for r in m["rows"] if r["eligibility"] == mp.E_DONE]
        self.assertTrue(done)

    def test_rows_carry_ids_original_names_round_budget_and_page_requirement(self):
        self.collected()
        m = self.manifest(revisit_round="R03", authorization_id="M3-D-TEST")
        north = [r for r in m["rows"] if r["district"] == "North"]
        self.assertEqual({r["agency"] for r in north}, {"CGWB", "State GW"})
        for r in north:
            if r["agency"] == "CGWB":                                           # two IDs, one name: both kept
                self.assertEqual(r["source_district_ids"], ["101", "104"])
                self.assertEqual(r["district_source_names"], {"101": "North", "104": "North"})
            else:                                                               # only ID 101 lists this agency
                self.assertEqual(r["source_district_ids"], ["101"])
                self.assertEqual(r["district_source_names"], {"101": "North"})
            self.assertEqual(r["state_codes"], ["11"])
            self.assertEqual((r["revisit_round"], r["budget_reference"]), ("R03", "M3-D-TEST"))
            self.assertEqual(r["page_requirement"]["ceiling_without_split"],
                             int(self.ws.cfg.collection["max_pages_per_window"]))
            self.assertIn(r["recovery_eligible"], (True, False))
        self.assertEqual(self.manifest()["budget_reference"], "NO_ACTIVE_AUTHORIZATION")
        unknown = {u["district_id"] for u in m["excluded_unknown_geography"]}
        self.assertIn("102", unknown)                                           # one no-data response: unknown
        padded = [u for u in m["excluded_unresolved_spellings"] if "East" in json.dumps(u)]
        self.assertTrue(padded, "padded spelling must be reported, never dropped or trimmed")


class NationalCoverageRecheckTests(unittest.TestCase):
    SOURCE = [("01", "Andhra Pradesh"), ("02", "Arunachal Pradesh"), ("03", "Assam"), ("04", "Bihar"), ("05", "Goa"),
              ("06", "Gujarat"), ("07", "Haryana"), ("08", "Himachal Pradesh"), ("09", "Jammu & Kashmir"),
              ("10", "Karnataka"), ("11", "Kerala"), ("12", "Madhya Pradesh"), ("13", "Maharashtra"), ("14", "Manipur"),
              ("15", "Meghalaya"), ("17", "Nagaland"), ("18", "Odisha"), ("19", "Punjab"), ("20", "Rajasthan"),
              ("22", "Tamil Nadu"), ("23", "Tripura"), ("24", "Uttar Pradesh"), ("25", "West Bengal"),
              ("26", "Chhattisgarh"), ("27", "Jharkhand"), ("28", "Uttarakhand"), ("29", "Telangana"),
              ("41", "Andaman & Nicobar"), ("42", "Chandigarh"), ("43", "Dadra & Nagar Haveli"), ("45", "Delhi"),
              ("47", "Puducherry")]

    def test_missing_states_and_uts_are_unresolved_and_aliases_are_never_silent(self):
        r = mp.reference_coverage(self.SOURCE)
        self.assertEqual((r["reference_total"], r["source_listed"], r["matched_exact"]), (36, 32, 29))
        self.assertEqual([m["reference"] for m in r["matched_normalised"]], ["Jammu and Kashmir"])
        self.assertEqual({u["reference"] for u in r["unresolved_reference"]},
                         {"Mizoram", "Sikkim", "Ladakh", "Lakshadweep", "Andaman and Nicobar Islands",
                          "Dadra and Nagar Haveli and Daman and Diu"})
        self.assertEqual({u["source_name"] for u in r["unmatched_source_entries"]},
                         {"Andaman & Nicobar", "Dadra & Nagar Haveli"})
        self.assertTrue(all(h["status"] == "UNVERIFIED_POSSIBLE_CORRESPONDENCE" for h in r["unverified_hints"]))
        self.assertEqual(len(r["unverified_hints"]), 2)

    def test_phase_a_requirement_depends_on_the_checkpoint(self):
        codes = [c for c, _ in self.SOURCE]
        self.assertEqual(mp.phase_a_requirement(codes),
                         {"state_list": 1, "district_lists": 32, "base_requests": 33, "retry_allowance": 4, "cap": 37})
        self.assertEqual(mp.phase_a_requirement(codes, {"20", "22"})["cap"], 35)       # the sample-registry view
        self.assertEqual(mp.phase_a_requirement([])["cap"], 4)


# ----------------------------------------------------------------------------- network isolation
M3_MODULES = ["m3_time", "m3_preflight", "m3_paths", "m3_gate", "m3_planning", "m3_revisit", "m3_discovery"]
NETWORK_NAMES = {"urllib", "socket", "http", "requests", "urllib3", "httpx", "aiohttp", "ssl"}


class NetworkIsolationTests(unittest.TestCase):
    def imports(self, name):
        tree = ast.parse((PROJECT_ROOT / "level1_groundwater/src" / f"{name}.py").read_text(encoding="utf-8"))
        out = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                out |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                out.add(("." * node.level) + (node.module or ""))
                out |= {f"{node.module}.{a.name}" for a in node.names}
        return out

    def test_no_m3_module_imports_a_network_library_or_the_live_transport(self):
        for name in M3_MODULES:
            imps = self.imports(name)
            self.assertFalse({i.split(".")[0].lstrip(".") for i in imps} & NETWORK_NAMES, (name, imps))
            self.assertFalse([i for i in imps if "transport" in i], (name, imps))
            src = (PROJECT_ROOT / "level1_groundwater/src" / f"{name}.py").read_text(encoding="utf-8")
            self.assertNotIn("urllib_transport", src, name)

    def test_offline_planning_paths_never_touch_sockets(self):
        def boom(*a, **k):
            raise AssertionError("network access attempted")
        with mock.patch.object(socket.socket, "connect", boom), mock.patch.object(urllib.request, "urlopen", boom), \
                mock.patch.object(socket, "create_connection", boom):
            mt.collection_end(datetime(2026, 12, 2, tzinfo=IST))
            pre.preflight([PROJECT_ROOT / "logs"], pre.SpaceInputs(planned_requests=1, bytes_per_response=1.0),
                          operator_approval="x")
            gate.evaluate(phase="A", authorization_id=None, max_requests=None, checkpoint=PROJECT_ROOT / "logs/none.sqlite",
                          profile_name="collection", planned=[], project_cfg={}, preflight=None, register=([], []))
            mp.reference_coverage(NationalCoverageRecheckTests.SOURCE)
            paths.m3_path_allowed("data/checkpoints/groundwater.sqlite")
            self.assertTrue(ac.master_payload_states("x"))


if __name__ == "__main__":
    unittest.main()
