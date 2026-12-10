"""Group T: M3 resumable discovery driver and revisit rounds, against the offline fake India-WRIS.

The live gate stays closed in production (``m3_gate.M2_GATE_INTEGRATION`` is False); these tests open it
with ``mock.patch`` only, with ACTIVE authorization records that exist in memory, and with an injected
fake transport. Every checkpoint and archive lives in a temporary workspace under logs/.
"""
from __future__ import annotations

import hashlib
import sqlite3
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from level1_groundwater.src import api_contract as ac
from level1_groundwater.src import collector as col
from level1_groundwater.src import m3_discovery as md
from level1_groundwater.src import m3_gate as gate
from level1_groundwater.src import m3_paths as paths
from level1_groundwater.src import m3_planning as mp
from level1_groundwater.src import m3_revisit as rv
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.transport import RawResponse

from .fakes import NO_DATA, FakeClock, FakeWris, Workspace, no_sleep, series
from .helpers import TODAY
from .m3_support import PREFLIGHT_OK, PROJECT_OK, DataTreeGuard, active_record
from .test_q_m3_planning import OK, registry_masters

GUARD = DataTreeGuard()


def setUpModule():
    GUARD.start()


def tearDownModule():
    GUARD.check()


class DiscoveryCase(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace(self, budget=60)
        self.fake = FakeWris(masters=registry_masters())
        self.clock = None
        p = mock.patch.object(gate, "M2_GATE_INTEGRATION", True)
        p.start()
        self.addCleanup(p.stop)
        self.dataset = self.ws.cfg.dataset_code
        self.records: list[dict] = []

    def ctx(self, transport="fake"):
        t = self.fake if transport == "fake" else transport
        kw = {}
        if self.clock is not None:
            kw = dict(sleep=self.clock.sleep, utc_clock=self.clock.utcnow, monotonic=self.clock.monotonic)
        else:
            kw = dict(sleep=no_sleep)
        return col.Context(self.ws.cfg, self.ws.cfg.profile("collection"), transport=t, today=TODAY,
                           project_config=self.ws.project_cfg, **kw)

    @property
    def cp_path(self) -> Path:
        return self.ws.cfg.profile("collection").checkpoint_path

    def authorize(self, aid, phase, task_ids, cap, per_run=None, endpoints=None):
        eps = endpoints or ([mp.KIND_STATES, mp.KIND_DISTRICTS] if phase == "A" else [mp.KIND_AGENCIES])
        self.records = [r for r in self.records if r["authorization_id"] != aid]
        self.records.append(active_record(aid, phase, self.cp_path, cap, per_run or cap, eps, task_ids))

    def decision(self, aid, phase, max_requests, planned=None):
        planned = planned if planned is not None else self.planned(phase, aid)
        return gate.evaluate(phase=phase, authorization_id=aid, max_requests=max_requests, checkpoint=self.cp_path,
                             profile_name="collection", planned=planned, project_cfg=PROJECT_OK,
                             preflight=PREFLIGHT_OK, register=(self.records, []))

    def planned(self, phase, aid):
        ids = set(next(r for r in self.records if r["authorization_id"] == aid)["scope"]["task_ids"])
        recs = self.task_records() if self.cp_path.exists() else []
        q = md.phase_queue(recs, phase) if recs else []
        return [{"task_id": r["task_id"], "kind": r["kind"]} for r in q if r["task_id"] in ids]

    def go(self, aid, phase, max_requests=10, transport="fake"):
        d = self.decision(aid, phase, max_requests)
        self.assertTrue(d.allowed, d.reasons)
        return md.run_phase(self.ctx(transport), d, phase, PROJECT_OK)

    def task_records(self):
        with mp.ReadOnlyRegistry(self.cp_path) as reg:
            return md.task_records(reg, self.dataset, int(self.ws.cfg.collection["empty_confirm_attempts"]))

    def by_kind(self, kind):
        return {(r["context"]["state_code"] if kind == mp.KIND_DISTRICTS else r["context"]["district_id"]): r
                for r in self.task_records() if r["kind"] == kind}

    def calls(self, path_end):
        return [c for c in self.fake.calls if c.url.endswith(path_end) or path_end in c.url]

    def phase_a(self, codes=("11", "12", "13"), cap=10):
        self.authorize("M3-A-T", "A", md.scope_task_ids(self.dataset, "A", list(codes)), cap)
        return self.go("M3-A-T", "A", max_requests=cap)

    def phase_b(self, ids=("101", "102", "103", "104"), cap=10):
        self.authorize("M3-B-T", "B", md.scope_task_ids(self.dataset, "B", district_ids=list(ids)), cap)
        return self.go("M3-B-T", "B", max_requests=cap)


class DiscoveryDriverTests(DiscoveryCase):
    def test_phase_a_runs_every_task_once_preserves_failures_and_resumes_without_repeats(self):
        out = self.phase_a()
        self.assertEqual(out["run_status"], "COMPLETED", out)
        self.assertEqual(len(self.fake.calls), 4)                        # 1 state list + 3 district lists
        d = self.by_kind(mp.KIND_DISTRICTS)
        self.assertEqual(d["11"]["outcome"], md.O_VERIFIED)
        for code in ("12", "13"):                                          # application statusCode 404
            self.assertEqual(d[code]["outcome"], md.O_UNAVAILABLE)
            self.assertFalse(d[code]["retry_eligible"])
            self.assertIn("app 404", d[code]["failure_reason"])
        rec = d["11"]
        self.assertEqual(rec["source_ids"], {"state_code": "11"})
        self.assertEqual(rec["planned_params"], ac.master_payload_districts(self.dataset, "11"))
        self.assertTrue(rec["evidence"]["body_rel"] and rec["evidence"]["body_sha256"])
        self.assertTrue(rec["last_verification_utc"])
        again = self.go("M3-A-T", "A", max_requests=5)
        self.assertEqual(again["sent_tasks"], [])
        self.assertEqual(len(self.fake.calls), 4, "completed or review tasks must never be repeated")
        with Checkpoint(self.cp_path, readonly=True) as cp:
            tags = [r[0] for r in cp.con.execute("SELECT command FROM runs ORDER BY run_id")]
        self.assertEqual(tags, ["m3-A:M3-A-T", "m3-A:M3-A-T"])

    def test_work_outside_the_authorized_scope_is_deferred_never_sent(self):
        out = self.phase_a(codes=("11",))
        self.assertEqual(len(self.fake.calls), 2)
        deferred = set(out["out_of_scope_deferred"])
        self.assertEqual(deferred, {mp.task_id(mp.KIND_DISTRICTS, ac.master_payload_districts(self.dataset, c))
                                    for c in ("12", "13")})
        self.assertEqual(self.by_kind(mp.KIND_DISTRICTS)["12"]["outcome"], md.O_NOT_CHECKED)

    def test_duplicate_district_names_with_different_ids_are_separate_tasks(self):
        self.phase_a()
        recs = [r for r in self.task_records() if r["kind"] == mp.KIND_AGENCIES]
        north = sorted(r["context"]["district_id"] for r in recs if r["context"]["district_name"] == "North")
        self.assertEqual(north, ["101", "104"])
        self.phase_b()
        sent = sorted(c.json_body["district_id"] for c in self.fake.calls if "district_id" in (c.json_body or {}))
        self.assertEqual(sent, ["101", "102", "103", "104"])
        with Checkpoint(self.cp_path, readonly=True) as cp:
            ids = {r[0] for r in cp.con.execute("SELECT district_id FROM geo_agencies")}
        self.assertTrue({"101", "104"} <= ids)

    def test_unresolved_padded_district_still_gets_its_agency_task(self):
        self.phase_a()
        padded = [r for r in self.task_records() if r["context"]["district_name"] == "East "]
        self.assertEqual(len(padded), 1)
        self.assertEqual(padded[0]["planned_params"]["district_id"], "103")
        self.phase_b()
        self.assertEqual(self.by_kind(mp.KIND_AGENCIES)["103"]["outcome"], md.O_VERIFIED)

    def test_empty_agency_list_is_confirmed_only_by_a_later_invocation(self):
        self.phase_a()
        first = self.phase_b()
        self.assertEqual(first["run_status"], "COMPLETED")
        ag = self.by_kind(mp.KIND_AGENCIES)
        self.assertEqual(ag["102"]["outcome"], md.O_FIRST_EMPTY)
        self.assertTrue(ag["102"]["retry_eligible"])
        self.assertEqual(sum(1 for c in self.fake.calls if (c.json_body or {}).get("district_id") == "102"), 1)
        second = self.go("M3-B-T", "B", max_requests=4)
        self.assertEqual(len(second["sent_tasks"]), 1)
        ag = self.by_kind(mp.KIND_AGENCIES)
        self.assertEqual(ag["102"]["outcome"], md.O_CONFIRMED_EMPTY)
        self.assertEqual(ag["102"]["independent_empty_confirmations"], 2)
        self.assertEqual(self.go("M3-B-T", "B", max_requests=3)["sent_tasks"], [])
        with mp.ReadOnlyRegistry(self.cp_path) as reg:
            m = mp.build_manifest(reg, self.ws.cfg, TODAY)
        self.assertIn("102", {u["district_id"] for u in m["unavailable_geography"]})

    def test_conflicting_empty_and_ok_agency_lists_go_to_review(self):
        self.phase_a()
        self.phase_b()
        self.fake.masters["/masterAgency/AgencyListInAnyCase"] = lambda req: OK([{"agencyid": "9", "agencyname": "X"}])
        self.go("M3-B-T", "B", max_requests=4)
        ag = self.by_kind(mp.KIND_AGENCIES)
        self.assertEqual(ag["102"]["outcome"], md.O_CONFLICT)
        self.assertFalse(ag["102"]["retry_eligible"])
        n = len(self.fake.calls)
        self.go("M3-B-T", "B", max_requests=3)
        self.assertEqual(len(self.fake.calls), n)

    def test_agency_failure_categories(self):
        row = lambda c, http=200, app=None: {"classification": c, "http_status": http, "api_status_code": app}  # noqa: E731
        cases = [(row(ac.OK), md.O_VERIFIED), (row(ac.EMPTY, app=500), md.O_FIRST_EMPTY),
                 (row(ac.API_ERROR, app=500), md.O_API_ERROR), (row(ac.TRANSIENT, 429), md.O_RATE_LIMITED),
                 (row(ac.TRANSIENT, 200, 429), md.O_RATE_LIMITED), (row(ac.TRANSIENT, 503), md.O_RATE_LIMITED),
                 (row(ac.TRANSIENT, 502), md.O_TRANSIENT), (row(ac.TRANSIENT, None), md.O_TRANSIENT),
                 (row(ac.PERMANENT, 404), md.O_UNAVAILABLE), (row(ac.API_ERROR, 200, 404), md.O_UNAVAILABLE),
                 (row(ac.PERMANENT, 400), md.O_UNKNOWN), (row(ac.AUTH, 401), md.O_AUTH),
                 (row(ac.UNKNOWN), md.O_UNKNOWN), (row(ac.SCHEMA_ERROR), md.O_UNKNOWN), (row(ac.REDIRECT, 302), md.O_UNKNOWN),
                 (row("RESERVED", None), md.O_UNCERTAIN), (row("UNCERTAIN", None), md.O_UNCERTAIN),
                 (row("RECOVERED_" + ac.EMPTY, app=500), md.O_FIRST_EMPTY)]
        for r, expected in cases:
            self.assertEqual(md.attempt_outcome(r), expected, r)

    def test_api_error_is_preserved_and_the_phase_continues(self):
        self.phase_a()
        bad = {"statusCode": 500, "message": "internal failure", "data": None}
        self.fake.masters["/masterAgency/AgencyListInAnyCase"] = lambda req: (
            bad if req.json_body["district_id"] == "101" else registry_masters()["/masterAgency/AgencyListInAnyCase"](req))
        out = self.phase_b()
        self.assertEqual(out["run_status"], "COMPLETED")
        ag = self.by_kind(mp.KIND_AGENCIES)
        self.assertEqual(ag["101"]["outcome"], md.O_API_ERROR)
        self.assertTrue(ag["101"]["retry_eligible"])
        self.assertEqual(ag["104"]["outcome"], md.O_VERIFIED)

    def test_rate_limit_stops_the_phase_and_leaves_the_rest_queued(self):
        self.phase_a()
        limited = lambda req: RawResponse(429, [("Content-Type", "application/json")], b'{"message":"slow down"}', 3)  # noqa: E731
        self.fake.push(*([limited] * 4))                  # first attempt + 3 client retries
        out = self.phase_b()
        self.assertEqual(out["run_status"], "STOPPED_RATE_LIMITED", out)
        ag = self.by_kind(mp.KIND_AGENCIES)
        self.assertEqual(ag["101"]["outcome"], md.O_RATE_LIMITED)
        self.assertTrue(ag["101"]["retry_eligible"])
        self.assertEqual([ag[i]["outcome"] for i in ("102", "103", "104")], [md.O_NOT_CHECKED] * 3)
        self.assertEqual(out["remaining_in_phase"], 4)

    def test_repeated_failures_end_in_operator_review(self):
        self.phase_a()
        bad = {"statusCode": 500, "message": "internal failure", "data": None}
        self.fake.masters["/masterAgency/AgencyListInAnyCase"] = lambda req: bad
        self.authorize("M3-B-T", "B", md.scope_task_ids(self.dataset, "B", district_ids=["101"]), 20)
        for _ in range(md.DEFAULT_MAX_TASK_INVOCATIONS):
            self.go("M3-B-T", "B")
        ag = self.by_kind(mp.KIND_AGENCIES)
        self.assertEqual(ag["101"]["outcome"], md.O_RETRIES_EXHAUSTED)
        self.assertFalse(ag["101"]["retry_eligible"])
        n = len(self.fake.calls)
        self.go("M3-B-T", "B")
        self.assertEqual(len(self.fake.calls), n)

    def test_budget_is_enforced_by_the_durable_ledger(self):
        self.authorize("M3-A-T", "A", md.scope_task_ids(self.dataset, "A", ["11", "12", "13"]), 3, per_run=2)
        out = self.go("M3-A-T", "A", max_requests=2)
        self.assertEqual(out["run_status"], "BUDGET_EXHAUSTED")
        self.assertEqual((len(self.fake.calls), out["requests_used_in_checkpoint"]), (2, 2))
        d = self.decision("M3-A-T", "A", 2)
        self.assertFalse(d.allowed)
        self.assertTrue(any("budget insufficient" in r for r in d.reasons), d.reasons)
        out = self.go("M3-A-T", "A", max_requests=1)
        self.assertEqual(len(self.fake.calls), 3)
        d = self.decision("M3-A-T", "A", 1)
        self.assertTrue(any("0 of 3 requests left" in r for r in d.reasons), d.reasons)
        self.assertEqual(self.by_kind(mp.KIND_DISTRICTS)["13"]["outcome"], md.O_NOT_CHECKED)

    def test_crash_mid_phase_recovers_without_repeating_completed_tasks(self):
        self.clock = FakeClock(datetime(2026, 12, 2, 10, tzinfo=timezone.utc))
        self.fake.clock = self.clock
        self.phase_a()
        self.authorize("M3-B-T", "B", md.scope_task_ids(self.dataset, "B", district_ids=["101", "102", "103", "104"]), 20)

        def crash_on(district):
            def transport(req):
                if (req.json_body or {}).get("district_id") == district:
                    raise KeyboardInterrupt("simulated crash")
                return self.fake(req)
            return transport
        with self.assertRaises(KeyboardInterrupt):
            self.go("M3-B-T", "B", transport=crash_on("102"))
        with Checkpoint(self.cp_path, readonly=True) as cp:
            self.assertEqual(cp.con.execute("SELECT status FROM runs ORDER BY run_id DESC").fetchone()[0], "INTERRUPTED")
        self.assertEqual(self.by_kind(mp.KIND_AGENCIES)["101"]["outcome"], md.O_VERIFIED)
        n = len(self.fake.calls)
        deferred = self.go("M3-B-T", "B")                 # recovery marks the cut-off attempt UNCERTAIN + cooldown
        self.assertEqual(deferred["run_status"], "DEFERRED_RETRY_AFTER")
        self.assertEqual(len(self.fake.calls), n)
        self.assertEqual(self.by_kind(mp.KIND_AGENCIES)["102"]["outcome"], md.O_UNCERTAIN)
        self.clock.advance(3600)
        done = self.go("M3-B-T", "B")
        self.assertEqual(done["run_status"], "COMPLETED")
        sent = [c.json_body["district_id"] for c in self.fake.calls[n:]]
        self.assertEqual(sorted(sent), ["102", "103", "104"], "101 was complete and must not be repeated")
        self.assertEqual(self.by_kind(mp.KIND_AGENCIES)["102"]["attempts"], 2)     # the uncertain one stays charged

    def test_driver_refuses_without_an_allowed_decision_transport_or_matching_checkpoint(self):
        self.authorize("M3-A-T", "A", md.scope_task_ids(self.dataset, "A", ["11"]), 5)
        good = self.decision("M3-A-T", "A", 5)
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", False):
            blocked = self.decision("M3-A-T", "A", 5)
        self.assertFalse(blocked.allowed)
        for d, ctx, phase in ((blocked, self.ctx(), "A"), (None, self.ctx(), "A"), (good, self.ctx(), "B"),
                              (good, self.ctx(transport=None), "A")):
            with self.assertRaises(md.DiscoveryRefused):
                md.run_phase(ctx, d, phase, PROJECT_OK)
        other = gate.GateDecision(**{**good.as_dict(), "checkpoint": str(self.ws.dir / "elsewhere.sqlite")})
        with self.assertRaises(md.DiscoveryRefused):
            md.run_phase(self.ctx(), other, "A", PROJECT_OK)
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(self.cp_path.exists())

    def test_production_gate_blocks_and_nothing_is_sent(self):
        with mock.patch.object(gate, "M2_GATE_INTEGRATION", False):
            self.authorize("M3-A-T", "A", md.scope_task_ids(self.dataset, "A", ["11"]), 5)
            d = self.decision("M3-A-T", "A", 5)
            self.assertIn(gate.M2_INTEGRATION_BLOCK, d.reasons)
            with self.assertRaises(md.DiscoveryRefused):
                md.run_phase(self.ctx(), d, "A", PROJECT_OK)
        self.assertEqual(self.fake.calls, [])


# ----------------------------------------------------------------------------- revisit rounds
PAIR = "Tamil Nadu|COIMBATORE|CGWB"
KEY = ("TAMIL NADU", "COIMBATORE", "CGWB")


class RoundCase(unittest.TestCase):
    def collect_round(self, records, start="2024-01-01", end="2024-01-31"):
        ws = Workspace(self, budget=30, overrides={"collection": {"page_size": 10, "max_page_size": 10}})
        fake = FakeWris(data={KEY: records})
        ctx = col.Context(ws.cfg, ws.cfg.profile("sample"), transport=fake, today=TODAY, sleep=no_sleep,
                          project_config=ws.project_cfg)
        col.cmd_plan(ctx, [], [], [], [PAIR], start, end, True, False)
        self.assertEqual(col.cmd_collect(ctx, "sample", None, {}, None, False)["run_status"], "COMPLETED")
        return ctx.profile.checkpoint_path, ctx.profile.raw_dir

    def digest(self, cp: Path, raw: Path) -> str:
        h = hashlib.sha256(cp.read_bytes())
        for p in sorted(raw.rglob("*")):
            if p.is_file():
                h.update(p.relative_to(raw).as_posix().encode() + p.read_bytes())
        return h.hexdigest()


class RevisitComparisonTests(RoundCase):
    def setUp(self):
        base = series(25, date(2024, 1, 3))
        r1 = [dict(r) for r in base]
        r1[3] = dict(r1[3], dataValue=-99.5)                  # revised value: conflict
        del r1[7]                                             # withdrawn at the source: absent later
        late = series(6, date(2024, 1, 20), stations=1)       # published late
        late = [dict(r, stationCode="LATE1") for r in late]
        self.base, self.r1 = base, r1 + late
        self.rounds = {"R00": self.collect_round(self.base), "R01": self.collect_round(self.r1),
                       "R02": self.collect_round(self.r1)}

    def load(self):
        obs, cov, probs = [], [], []
        for rid, (cp, raw) in self.rounds.items():
            o, c, p = rv.load_observations(cp, raw, rid)
            obs += o
            cov += c
            probs += p
        return obs, cov, probs

    def test_multiple_rounds_classify_duplicates_late_arrivals_conflicts_and_absences(self):
        before = {rid: self.digest(*v) for rid, v in self.rounds.items()}
        obs, cov, probs = self.load()
        self.assertEqual(probs, [])
        cmp_ = rv.compare(obs, cov)
        self.assertEqual(cmp_["rounds"], ["R00", "R01", "R02"])
        self.assertEqual(cmp_["counts"], {rv.CONFLICT: 1, rv.DUPLICATE: 23, rv.LATE: 6, rv.SINGLE: 1})
        rows = {tuple(r["key"]): r for r in cmp_["rows"]}
        conflict = rows[(self.base[3]["stationCode"], self.base[3]["dataTime"], self.base[3]["datatypeCode"])]
        self.assertEqual(conflict["class"], rv.CONFLICT)
        self.assertEqual(sorted(v["dataValue"] for v in conflict["values"]), sorted([self.base[3]["dataValue"], -99.5]))
        self.assertEqual([p["round_id"] for p in conflict["provenance"]], ["R00", "R01", "R02"])
        gone = rows[(self.base[7]["stationCode"], self.base[7]["dataTime"], self.base[7]["datatypeCode"])]
        self.assertEqual((gone["class"], gone["absent_in_later_rounds"]), (rv.SINGLE, ["R01", "R02"]))
        late = [r for r in cmp_["rows"] if r["class"] == rv.LATE]
        self.assertTrue(all(r["first_round"] == "R01" and len(r["provenance"]) == 2 for r in late))
        dup = next(r for r in cmp_["rows"] if r["class"] == rv.DUPLICATE)
        self.assertEqual(len(dup["provenance"]), 3)
        self.assertTrue(all(p["attempt_uid"] for p in dup["provenance"]))
        merged = rv.merged_view(cmp_)
        self.assertEqual(len(merged), cmp_["keys"] - 1)                # the conflict is kept out, not resolved
        self.assertEqual(len({(m["station"], m["data_time"], m["datatype"]) for m in merged}), len(merged))
        self.assertEqual(before, {rid: self.digest(*v) for rid, v in self.rounds.items()}, "rounds must stay immutable")

    def test_an_altered_archived_body_is_reported_and_contributes_nothing(self):
        cp, raw = self.rounds["R01"]
        body = sorted(raw.rglob("*.body"))
        con = sqlite3.connect(f"file:{cp.as_posix()}?mode=ro", uri=True)
        try:
            rel = con.execute("SELECT body_rel FROM pages WHERE validation_status='VALID' ORDER BY page").fetchone()[0]
        finally:
            con.close()
        target = raw / rel
        self.assertIn(target, body)
        target.write_bytes(target.read_bytes() + b" ")
        obs, _cov, probs = rv.load_observations(cp, raw, "R01")
        self.assertTrue(any("checksum mismatch" in p for p in probs))
        self.assertLess(len(obs), len(self.r1))

    def test_round_ids_are_validated(self):
        for bad in ("R1", "R100", "X01", "", None):
            with self.assertRaises(rv.RevisitError):
                rv.round_number(bad)
        with self.assertRaises(rv.RevisitError):
            rv.compare([rv.Observation("s", "t", "d", "{}", "bad", "u", "w", "r")])


class RevisitRoundPlanningTests(unittest.TestCase):
    LAG = 90

    def schedule(self, today, windows):
        """A revisit_schedule-shaped dict for windows given as (start, end_exclusive, completed)."""
        out = {"CURRENT_PERIOD": [], "DUE_FINAL_REVISIT": [], "WAITING": [], "FINAL": []}
        for s, e, done in windows:
            end_ex = date.fromisoformat(e)
            cls = ("CURRENT_PERIOD" if end_ex > mp.planning_end(today) + timedelta(days=1) else
                   "FINAL" if (date.fromisoformat(done) - end_ex).days >= self.LAG else
                   "DUE_FINAL_REVISIT" if (today - end_ex).days >= self.LAG else "WAITING")
            out[cls].append({"state_name": "S", "district_name": "D", "agency_name": "A", "start_date": s,
                             "end_exclusive": e, "final_after": (end_ex + timedelta(days=self.LAG)).isoformat()})
        return {"windows": out}

    def test_round_identity_storage_and_path_allowance(self):
        seen = set()
        for n in range(0, 100):
            st = rv.round_storage(n)
            self.assertTrue(paths.m3_path_allowed(st["checkpoint"]), st)
            self.assertTrue(paths.m3_path_allowed(st["raw_dir"] + "/x.body"), st)
            self.assertNotIn(st["checkpoint"], seen)
            seen.add(st["checkpoint"])
        with self.assertRaises(rv.RevisitError):
            rv.round_storage(100)

    def test_new_round_then_refusals_and_nothing_due(self):
        today = date(2024, 3, 15)
        sched = self.schedule(today, [("2024-03-01", "2024-04-01", "2024-03-14"), ("2023-11-01", "2023-12-01", "2023-12-05"),
                                      ("2024-01-01", "2024-02-01", "2024-02-02")])
        out = rv.next_round([], sched, today)
        self.assertEqual(out["decision"], "NEW_ROUND")
        r1 = out["round"]
        self.assertEqual((r1["round_id"], r1["parent_round"], r1["storage"]["checkpoint"]),
                         ("R01", "R00", "data/checkpoints/groundwater_revisit_R01.sqlite"))
        self.assertEqual(len(r1["windows"]), 2)                    # current period + due final revisit; WAITING not
        self.assertEqual(rv.next_round([], sched, today)["round"]["round_key"], r1["round_key"])   # deterministic
        self.assertEqual(rv.next_round([r1], sched, today)["decision"], "REFUSED")                 # R01 still open
        done = dict(r1, status="COMPLETED")
        self.assertEqual(rv.next_round([done], sched, today)["decision"], "NOTHING_DUE")            # min gap
        later = rv.next_round([done], sched, today + timedelta(days=8))
        self.assertEqual(later["decision"], "NEW_ROUND")
        self.assertEqual(later["round"]["round_id"], "R02")
        self.assertEqual(rv.next_round([dict(r1, round_id="R02", status="COMPLETED")], sched, today)["decision"],
                         "REFUSED")                                                                 # not contiguous
        orphan = rv.next_round([], sched, today, existing_storage=["data/checkpoints/groundwater_revisit_R01.sqlite"])
        self.assertEqual(orphan["decision"], "REFUSED")
        self.assertEqual(rv.next_round([], self.schedule(today, []), today)["decision"], "NOTHING_DUE")

    def test_rounds_always_terminate(self):
        today = date(2024, 3, 15)
        windows = [("2024-03-01", "2024-04-01", "2024-03-14"), ("2023-11-01", "2023-12-01", "2023-12-05")]
        rounds, day = [], today
        for _ in range(2000):                                   # far more iterations than rounds can exist
            out = rv.next_round(rounds, self.schedule(today, windows), day, max_rounds=24)
            if out["decision"] == "NEW_ROUND":
                rounds.append(dict(out["round"], status="COMPLETED"))
            elif out["decision"] == "REFUSED":
                break
            day += timedelta(days=1)
        self.assertLessEqual(len(rounds), rv.DEFAULT_MAX_REVISITS_PER_WINDOW)
        counts = {}
        for r in rounds:
            for k in r["windows"]:
                counts[tuple(k)] = counts.get(tuple(k), 0) + 1
        self.assertTrue(all(v <= rv.DEFAULT_MAX_REVISITS_PER_WINDOW for v in counts.values()))
        capped = rv.next_round([{"round_id": rv.round_id(i), "status": "COMPLETED", "created_for": "2024-01-01",
                                 "windows": []} for i in range(1, 25)], self.schedule(today, windows), today, max_rounds=24)
        self.assertEqual(capped["decision"], "REFUSED")

    def test_a_revisit_after_the_lag_makes_the_window_final(self):
        today = date(2024, 6, 1)
        sched = self.schedule(today, [("2024-01-01", "2024-02-01", "2024-02-02")])       # DUE_FINAL_REVISIT
        r = rv.next_round([], sched, today)["round"]
        out = rv.next_round([dict(r, status="COMPLETED")], sched, today + timedelta(days=30))
        self.assertEqual(out["decision"], "NOTHING_DUE")
        self.assertIn("final_after_lag_revisit", out["skipped"])

    def test_the_planning_schedule_carries_the_window_keys(self):
        ws = Workspace(self, budget=30, overrides={"collection": {"page_size": 10, "max_page_size": 10}})
        fake = FakeWris(data={KEY: series(5, date(2026, 11, 3))})
        ctx = col.Context(ws.cfg, ws.cfg.profile("sample"), transport=fake, today=TODAY, sleep=no_sleep,
                          project_config=ws.project_cfg)
        col.cmd_plan(ctx, [], [], [], [PAIR], "2026-11-01", "2026-12-02", True, False)
        col.cmd_collect(ctx, "sample", None, {}, None, False)
        with mp.ReadOnlyRegistry(ctx.profile.checkpoint_path) as reg:
            sched = mp.revisit_schedule(reg, ws.cfg, TODAY)
        out = rv.next_round([], sched, TODAY)
        self.assertEqual(out["decision"], "NEW_ROUND")
        self.assertIn(["Tamil Nadu", "COIMBATORE", "CGWB", "2026-12-01", "2026-12-03"], out["round"]["windows"])


if __name__ == "__main__":
    unittest.main()
