"""Group Q: M3 offline planning (discovery tasks, manifest, coverage matrix, budget, revisits, dry run).

All fixtures are synthetic and served by the offline fake India-WRIS; no network access. Registries
are built through the real M2 discovery code so the ledger evidence has its real shape.
"""
from __future__ import annotations

import dataclasses
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from level1_groundwater import plan_m3
from level1_groundwater.src import api_contract as ac
from level1_groundwater.src import collector as col
from level1_groundwater.src import m3_planning as mp
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.config import PROJECT_ROOT
from level1_groundwater.src.request_planner import make_window

from .fakes import NO_DATA, FakeWris, Workspace, no_sleep, series
from .helpers import TODAY
from .m3_support import DataTreeGuard

GUARD = DataTreeGuard()


def setUpModule():
    GUARD.start()


def tearDownModule():
    GUARD.check()           # regression guard: the real data/ tree (incl. data/audit/m3) must stay untouched

OK = lambda data: {"statusCode": 200, "message": "ok", "data": data}  # noqa: E731


def registry_masters(extra_districts=()):
    """Three states: Alpha (discovered), Beta (district list fails), Gamma (never requested)."""
    states = OK([{"statecode": "11", "state": "Alpha"}, {"statecode": "12", "state": "Beta"},
                 {"statecode": "13", "state": "Gamma"}])
    alpha = [{"district_id": "101", "districtname": "North"}, {"district_id": "102", "districtname": "South"},
             {"district_id": "103", "districtname": "East "},       # padded source spelling
             {"district_id": "104", "districtname": "North"},       # second ID with the same name
             *extra_districts]
    agencies = {"101": OK([{"agencyid": "1", "agencyname": "CGWB"}, {"agencyid": "2", "agencyname": "State GW"}]),
                "102": NO_DATA,                                     # documented no-data envelope
                "103": OK([{"agencyid": "1", "agencyname": "CGWB"}]),
                "104": OK([{"agencyid": "1", "agencyname": "CGWB"}]),
                "105": OK([{"agencyid": "1", "agencyname": "CGWB"}]),
                "106": OK([{"agencyid": "1", "agencyname": "CGWB"}])}

    def districts(req):
        if req.json_body["statecode"] == "11":
            return OK(alpha)
        return {"statusCode": 404, "message": "district service error", "data": None}

    return {"/masterState/StateList": states, "/masterDistrict/getDistrictbyState": districts,
            "/masterAgency/AgencyListInAnyCase": lambda req: agencies[req.json_body["district_id"]]}


class PlanningCase(unittest.TestCase):
    page_size = 10

    def setUp(self):
        ov = {"collection": {"page_size": self.page_size, "max_page_size": self.page_size}}
        self.ws = Workspace(self, budget=60, overrides=ov)

    def ctx_for(self, fake):
        return col.Context(self.ws.cfg, self.ws.cfg.profile("sample"), transport=fake, today=TODAY, sleep=no_sleep,
                           project_config=self.ws.project_cfg)

    def build_registry(self, extra_districts=(), data=None):
        self.fake = FakeWris(data=data or {}, masters=registry_masters(extra_districts))
        self.ctx = self.ctx_for(self.fake)
        names = ["North", "South", "East"] + [d["districtname"] for d in extra_districts]
        out = col.cmd_discover(self.ctx, ["Alpha"], names, None)
        self.assertEqual(out["run_status"], "COMPLETED")
        out = col.cmd_discover(self.ctx, ["Beta"], [], None)
        self.assertEqual(out["run_status"], "FAILED")          # Beta's district list is an application error
        return self.ctx.profile.checkpoint_path

    def reg(self):
        return mp.ReadOnlyRegistry(self.ctx.profile.checkpoint_path)

    def tasks(self):
        with self.reg() as reg:
            return mp.discovery_tasks(reg, self.ws.cfg.dataset_code)

    def m3_copy(self, path: Path) -> Path:
        """A copy of a test checkpoint recorded under the ``collection`` profile (fixtures record ``sample``)."""
        dst = self.ws.dir / "m3_copy" / "cp.sqlite"
        dst.parent.mkdir()
        src = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
        out = sqlite3.connect(dst)
        src.backup(out)
        out.execute("UPDATE meta SET value='collection' WHERE key='profile'")
        out.commit()
        out.close()
        src.close()
        return dst


# ----------------------------------------------------------------------------- discovery
class DiscoveryTaskTests(PlanningCase):
    def test_task_statuses_come_from_the_ledger(self):
        self.build_registry()
        st = {(t["kind"], t["state_code"], t["district_id"]): t["status"] for t in self.tasks()}
        self.assertEqual(st[(mp.KIND_STATES, None, None)], mp.D_VERIFIED)
        self.assertEqual(st[(mp.KIND_DISTRICTS, "11", None)], mp.D_VERIFIED)
        self.assertEqual(st[(mp.KIND_DISTRICTS, "12", None)], mp.D_FAILED)
        self.assertEqual(st[(mp.KIND_DISTRICTS, "13", None)], mp.D_UNCHECKED)
        self.assertEqual(st[(mp.KIND_AGENCIES, "11", "101")], mp.D_VERIFIED)
        self.assertEqual(st[(mp.KIND_AGENCIES, "11", "102")], mp.D_EMPTY_UNCONFIRMED)   # one no-data response
        self.assertEqual(st[(mp.KIND_AGENCIES, "11", "103")], mp.D_VERIFIED)
        # no agency task is invented for districts of Beta or Gamma
        self.assertFalse([k for k in st if k[0] == mp.KIND_AGENCIES and k[1] != "11"])

    def test_task_ids_are_durable_and_payloads_exact(self):
        self.build_registry()
        first = self.tasks()
        ids = [t["task_id"] for t in first]
        self.assertEqual(len(ids), len(set(ids)))
        col.cmd_discover(self.ctx, ["Alpha"], ["South"], None)    # more evidence: identities must not move
        self.assertEqual(sorted(ids), sorted(t["task_id"] for t in self.tasks()))
        by = {(t["kind"], t["district_id"] or t["state_code"]): t for t in first}
        code = self.ws.cfg.dataset_code
        self.assertEqual(by[(mp.KIND_DISTRICTS, "13")]["payload"], ac.master_payload_districts(code, "13"))
        self.assertEqual(by[(mp.KIND_AGENCIES, "102")]["payload"], ac.master_payload_agencies(code, "102"))
        self.assertEqual(by[(mp.KIND_AGENCIES, "102")]["task_id"],
                         mp.task_id(mp.KIND_AGENCIES, ac.master_payload_agencies(code, "102")))

    def test_second_independent_empty_confirms_an_empty_agency_list(self):
        self.build_registry()
        col.cmd_discover(self.ctx, ["Alpha"], ["South"], None)
        t = next(t for t in self.tasks() if t["district_id"] == "102")
        self.assertEqual(t["status"], mp.D_EMPTY_CONFIRMED)
        self.assertEqual(len(t["empty_attempt_uids"]), 2)

    def test_summary_reports_unknown_work_instead_of_enumerating_it(self):
        self.build_registry()
        tasks = self.tasks()
        s = mp.discovery_summary(tasks)
        self.assertEqual(s["states_with_district_list_verified"], 1)
        self.assertEqual(s["states_without_district_list"], ["12 Beta", "13 Gamma"])
        self.assertIn("UNKNOWN", s["agency_list_tasks_unknown"])
        nxt = set(s["next_tasks"])
        by = {(t["kind"], t["district_id"] or t["state_code"]): t["task_id"] for t in tasks}
        self.assertTrue({by[(mp.KIND_DISTRICTS, "12")], by[(mp.KIND_DISTRICTS, "13")],
                         by[(mp.KIND_AGENCIES, "102")]} <= nxt)
        self.assertNotIn(by[(mp.KIND_AGENCIES, "101")], nxt)

    def test_status_rules_for_uncertain_conflicting_and_inconsistent_evidence(self):
        row = lambda c, n=1: {"classification": c, "attempt_uid": f"u{c}", "record_count": n}  # noqa: E731
        self.assertEqual(mp._task_status([row("RESERVED")], 0, 2)[0], mp.D_UNCERTAIN)
        self.assertEqual(mp._task_status([row("UNCERTAIN")], 0, 2)[0], mp.D_UNCERTAIN)
        self.assertEqual(mp._task_status([row("OK"), row("EMPTY", 0)], 1, 2)[0], mp.D_CONFLICT)
        self.assertEqual(mp._task_status([row("OK", 5)], 0, 2)[0], mp.D_INCONSISTENT)
        self.assertEqual(mp._task_status([row("RECOVERED_OK", 3)], 3, 2)[0], mp.D_VERIFIED)
        self.assertEqual(mp._task_status([row("TRANSIENT"), row("PERMANENT")], 0, 2)[0], mp.D_FAILED)
        self.assertEqual(mp._task_status([], 0, 2)[0], mp.D_UNCHECKED)


# ----------------------------------------------------------------------------- manifest
class ManifestTests(PlanningCase):
    def manifest(self, **kw):
        with self.reg() as reg:
            return mp.build_manifest(reg, self.ws.cfg, TODAY, **kw)

    def test_manifest_ids_are_the_window_ids_the_collector_registers(self):
        self.build_registry()
        m = self.manifest(start=date(2024, 1, 1), end=date(2024, 3, 31))
        self.assertEqual(m["eligibility_counts"], {mp.E_PLAN: len(m["rows"])})
        out = col.cmd_plan(self.ctx, ["Alpha"], [], [], [], "2024-01-01", "2024-03-31", False, False)
        self.assertEqual(out["windows_new"], len(m["rows"]))
        with Checkpoint(self.ctx.profile.checkpoint_path, readonly=True) as cp:
            registered = {r[0] for r in cp.con.execute("SELECT window_id FROM windows")}
        self.assertEqual(registered, {r["manifest_id"] for r in m["rows"]})
        m2 = self.manifest(start=date(2024, 1, 1), end=date(2024, 3, 31))
        self.assertEqual(m2["eligibility_counts"], {mp.E_RESUME: len(m["rows"])})
        self.assertEqual(m2["scope_id"], m["scope_id"])

    def test_unknown_and_unresolved_geography_is_never_planned(self):
        self.build_registry()
        m = self.manifest(start=date(2024, 1, 1), end=date(2024, 1, 31))
        reqs = {(r["state"], r["district"], r["agency"]) for r in m["rows"]}
        self.assertEqual(reqs, {("Alpha", "North", "CGWB"), ("Alpha", "North", "State GW")})
        north = next(r for r in m["rows"] if r["agency"] == "CGWB")
        self.assertEqual(north["source_district_ids"], ["101", "104"])     # one name-based request, both IDs
        self.assertEqual([(u["district_id"], u["coverage"]) for u in m["excluded_unknown_geography"]],
                         [("102", mp.C_UNKNOWN)])
        self.assertEqual([(u["district_name_source"], u["coverage"]) for u in m["excluded_unresolved_spellings"]],
                         [("East ", mp.C_UNRESOLVED)])
        self.assertFalse([r for r in m["rows"] if r["state"] in ("Beta", "Gamma")])

    def test_legacy_unverified_rows_are_counted_but_never_planned(self):
        self.build_registry()
        snap = self.ws.dir / "legacy_pairs.csv"
        snap.write_text("state_name,district_name,agency_name,source_district_ids,agency_id\n"
                        "Gamma,Old Town,CGWB,301,1\nAlpha,South,CGWB,102,1\n", encoding="utf-8")
        out = col.cmd_discover(self.ctx, [], [], None, import_legacy=snap)
        self.assertEqual(out["legacy_rows_imported"], 2)
        m = self.manifest(start=date(2024, 1, 1), end=date(2024, 1, 31))
        self.assertEqual({(r["state"], r["district"]) for r in m["rows"]}, {("Alpha", "North")})
        with self.reg() as reg:
            c = mp.coverage_matrix(reg, self.ws.cfg, date(2024, 1, 1), date(2024, 1, 31))
        self.assertEqual(c["legacy_unverified_rows"], 2)
        self.assertEqual(c["claim"]["claim"], mp.NO_CLAIM)

    def test_full_range_dates_leap_years_and_inclusive_end_dates(self):
        self.build_registry()
        m = self.manifest()
        self.assertEqual((m["start"], m["end"], m["end_policy"]), ("2020-01-01", "2026-11-30", "LAST_COMPLETE_MONTH"))
        rows = [r for r in m["rows"] if r["agency"] == "CGWB"]
        self.assertEqual(len(rows), 83)                                   # 2020-01 .. 2026-11
        self.assertEqual(rows[0]["api_startdate"], "2020-01-01")
        self.assertEqual(rows[-1]["api_enddate"], "2026-11-30")
        feb = {r["api_startdate"][:4]: r["api_enddate"] for r in rows if r["api_startdate"][5:7] == "02"}
        self.assertEqual((feb["2020"], feb["2023"], feb["2024"]), ("2020-02-29", "2023-02-28", "2024-02-29"))
        for a, b in zip(rows, rows[1:]):
            self.assertEqual(a["end_exclusive"], b["start_date"])        # contiguous, no gap or overlap
        for r in rows:
            self.assertEqual(date.fromisoformat(r["api_enddate"]),
                             date.fromisoformat(r["end_exclusive"]) - (date(2000, 1, 2) - date(2000, 1, 1)))
            self.assertEqual(r["open_ended"], 0)                          # no partial month in bulk collection

    def test_end_policies_and_bounds(self):
        self.build_registry()
        today = self.manifest(end_policy="TODAY")
        last = [r for r in today["rows"] if r["agency"] == "CGWB"][-1]
        self.assertEqual((last["api_startdate"], last["api_enddate"], last["open_ended"]), ("2026-12-01", "2026-12-02", 1))
        self.assertEqual(mp.planning_end(TODAY, "YESTERDAY"), date(2026, 12, 1))
        self.assertEqual(mp.planning_end(date(2024, 3, 15)), date(2024, 2, 29))
        with self.assertRaises(mp.PlanningError):
            mp.planning_end(TODAY, "NEXT_YEAR")
        with self.assertRaises(mp.PlanningError):
            self.manifest(start=date(2019, 12, 1))
        with self.assertRaises(mp.PlanningError):
            self.manifest(start=date(2024, 2, 1), end=date(2024, 1, 31))

    def test_mode_is_not_a_request_dimension(self):
        self.build_registry()
        m = self.manifest(start=date(2024, 1, 1), end=date(2024, 6, 30))
        self.assertEqual({r["mode_scope"] for r in m["rows"]}, {"ALL"})
        self.assertIn("dataAcquisitionMode", m["mode_scope"])
        self.assertEqual(len(m["rows"]), 2 * 6)                           # 2 triples x 6 months, no per-mode copies

    def test_case_variants_kept_unless_a_verified_alias_applies(self):
        self.build_registry(extra_districts=[{"district_id": "105", "districtname": "Delta"},
                                             {"district_id": "106", "districtname": "DELTA"}])
        m = self.manifest(start=date(2024, 1, 1), end=date(2024, 1, 31))
        self.assertIn(["Alpha|DELTA|CGWB", "Alpha|Delta|CGWB"], m["unverified_variant_groups_kept"])
        self.assertEqual(sum(r["district"] in ("Delta", "DELTA") for r in m["rows"]), 2)
        alias = {"state": "Alpha", "agency": "CGWB", "district_variants": ["Delta", "DELTA"], "canonical": "Delta",
                 "status": "VERIFIED", "evidence_attempt_uids": ["a", "b"], "evidence": "fixture", "scope": "fixture"}
        self.ws.cfg = dataclasses.replace(self.ws.cfg, alias_entries=[alias])
        m = self.manifest(start=date(2024, 1, 1), end=date(2024, 1, 31))
        self.assertEqual([r["district"] for r in m["rows"] if r["district"] in ("Delta", "DELTA")], ["Delta"])
        self.assertEqual(m["verified_alias_dropped"], ["Alpha|DELTA|CGWB -> Alpha|Delta|CGWB"])
        unverified = dict(alias, status="UNVERIFIED")
        self.ws.cfg = dataclasses.replace(self.ws.cfg, alias_entries=[unverified])
        m = self.manifest(start=date(2024, 1, 1), end=date(2024, 1, 31))
        self.assertEqual(sum(r["district"] in ("Delta", "DELTA") for r in m["rows"]), 2)


# ----------------------------------------------------------------------------- coverage
class CoverageTests(PlanningCase):
    def matrix(self, start, end):
        with self.reg() as reg:
            return mp.coverage_matrix(reg, self.ws.cfg, start, end)

    def test_partial_registry_never_supports_a_nationwide_claim(self):
        self.build_registry()
        c = self.matrix(date(2024, 1, 1), date(2024, 1, 31))
        geo = {s["state"]: s["geography"] for s in c["states"]}
        self.assertEqual(geo, {"Alpha": "AGENCIES_PARTIALLY_DISCOVERED", "Beta": "DISTRICTS_UNDISCOVERED",
                               "Gamma": "DISTRICTS_UNDISCOVERED"})
        self.assertEqual(c["claim"]["claim"], mp.NO_CLAIM)
        reasons = " | ".join(c["claim"]["blocking_reasons"])
        for expected in ("12 Beta: DISTRICTS_UNDISCOVERED", "13 Gamma", "UNRESOLVED", "NOT_PLANNED"):
            self.assertIn(expected, reasons)
        south = next(d for d in c["districts"] if d["district_id"] == "102")
        self.assertEqual((south["agency_list_status"], south["geography"]), (mp.D_EMPTY_UNCONFIRMED, mp.C_UNKNOWN))

    def test_month_classes_follow_window_evidence(self):
        data = {("ALPHA", "NORTH", "CGWB"): series(15, date(2024, 1, 3), district="North", state="Alpha")}
        self.build_registry(data=data)
        col.cmd_plan(self.ctx, [], [], [], ["Alpha|North|CGWB"], "2024-01-01", "2024-02-29", False, False)
        out = col.cmd_collect(self.ctx, "sample", None, {}, None, False)
        self.assertEqual(out["run_status"], "COMPLETED")
        c = self.matrix(date(2024, 1, 1), date(2024, 3, 31))
        t = next(t for t in c["triples"] if t["agency"] == "CGWB")
        months = {m["month"]: (m["status"], m["days_by_class"]) for m in t["months"]}
        self.assertEqual(months["2024-01"], (mp.C_COLLECTED, {mp.C_COLLECTED: 31}))
        self.assertEqual(months["2024-02"], (mp.C_EMPTY, {mp.C_EMPTY: 29}))
        self.assertEqual(months["2024-03"], (mp.C_NOT_PLANNED, {mp.C_NOT_PLANNED: 31}))
        other = next(t for t in c["triples"] if t["agency"] == "State GW")
        self.assertEqual(other["days_by_class"], {mp.C_NOT_PLANNED: 91})
        self.assertEqual(c["claim"]["claim"], mp.NO_CLAIM)

    def test_day_classes_for_failed_review_pending_and_conflicting_windows(self):
        def w(s, e, status, done="2026-12-01T00:00:00Z", open_ended=0):
            return {"start_date": s, "end_exclusive": e, "status": status, "completed_utc": done, "open_ended": open_ended}
        months = [(date(2024, 1, 1), date(2024, 2, 1))]
        cells = mp._month_cells([w("2024-01-01", "2024-01-11", "FAILED"), w("2024-01-11", "2024-01-21", "REVIEW_REQUIRED"),
                                 w("2024-01-21", "2024-01-26", "RETRY_PENDING")], months, 90)
        self.assertEqual(cells[0]["status"], "MIXED")
        self.assertEqual(cells[0]["days_by_class"], {mp.C_FAILED: 10, mp.C_REVIEW: 10, mp.C_PENDING: 5,
                                                     mp.C_NOT_PLANNED: 6})
        cells = mp._month_cells([w("2024-01-01", "2024-02-01", "VERIFIED_COMPLETE"),
                                 w("2024-01-01", "2024-01-02", "VERIFIED_EMPTY")], months, 90)
        self.assertEqual(cells[0]["days_by_class"], {mp.C_CONFLICT: 1, mp.C_COLLECTED: 30})
        cells = mp._month_cells([w("2024-01-01", "2024-02-01", "VERIFIED_COMPLETE", done="2024-02-10T00:00:00Z")],
                                months, 90)
        self.assertEqual(cells[0]["provisional_days"], 31)               # completed 9 days after its end

    def test_complete_listing_gives_only_a_source_limited_claim(self):
        masters = {"/masterState/StateList": OK([{"statecode": "21", "state": "Solo"}]),
                   "/masterDistrict/getDistrictbyState": OK([{"district_id": "201", "districtname": "One"}]),
                   "/masterAgency/AgencyListInAnyCase": OK([{"agencyid": "1", "agencyname": "CGWB"}])}
        self.fake = FakeWris(data={("SOLO", "ONE", "CGWB"): series(5, date(2024, 1, 2), district="One", state="Solo")},
                             masters=masters)
        self.ctx = self.ctx_for(self.fake)
        self.assertEqual(col.cmd_discover(self.ctx, ["Solo"], ["One"], None)["run_status"], "COMPLETED")
        col.cmd_plan(self.ctx, ["Solo"], [], [], [], "2024-01-01", "2024-01-31", False, False)
        self.assertEqual(col.cmd_collect(self.ctx, "sample", None, {}, None, False)["run_status"], "COMPLETED")
        c = self.matrix(date(2024, 1, 1), date(2024, 1, 31))
        self.assertEqual(c["claim"]["claim"], "COMPLETE_FOR_SOURCE_LISTED_GEOGRAPHY")
        self.assertIn("not proof of national coverage", c["claim"]["caveats"][0])
        c = self.matrix(date(2024, 1, 1), date(2024, 2, 29))            # one month beyond the evidence
        self.assertEqual(c["claim"]["claim"], mp.NO_CLAIM)

    def test_provisional_days_qualify_the_claim(self):
        tasks = [{"kind": mp.KIND_STATES, "status": mp.D_VERIFIED}]
        states = [{"state_code": "1", "state": "S", "geography": "DISCOVERED_AS_LISTED_BY_SOURCE"}]
        triples = [{"days_by_class": {mp.C_COLLECTED: 31}, "provisional_days": 31}]
        claim = mp.completeness_claim(tasks, states, [], triples, [])
        self.assertEqual(claim["claim"], "COMPLETE_FOR_SOURCE_LISTED_GEOGRAPHY_PROVISIONAL")
        self.assertEqual(mp.completeness_claim(tasks, states, [], triples, [{"x": 1}])["claim"], mp.NO_CLAIM)
        self.assertEqual(mp.completeness_claim(tasks, [], [], [], [])["claim"], mp.NO_CLAIM)


# ----------------------------------------------------------------------------- budget and estimates
class BudgetTests(PlanningCase):
    def test_discovery_budget_from_pending_tasks(self):
        self.build_registry()
        b = mp.discovery_budget(self.tasks())
        a = b["phase_A_district_lists"]
        self.assertEqual((a["state_list_refresh"], a["district_lists"], a["base_requests"], a["cap"]), (1, 2, 3, 6))
        p = b["phase_B_agency_lists_known_now"]
        self.assertEqual((p["agency_lists"], p["empty_list_confirmations_pending"]), (0, 1))
        self.assertFalse(p["complete"])
        self.assertIn("recompute after phase A", p["note"])

    def test_used_requests_come_from_the_durable_ledger_including_discovery(self):
        path = self.m3_copy(self.build_registry())
        with Checkpoint(path, readonly=True) as cp:
            used = cp.requests_used()
        self.assertEqual(used, 8)                                         # 6 + 2 discovery requests
        st = mp.budget_ledger_status([{"phase": "A", "checkpoint": str(path), "authorized_requests": 10,
                                       "authorized_by": "user", "date": "2026-12-02"}])
        self.assertEqual((st["checkpoints"][0]["used"], st["requests_allowed_now"]), (8, 2))
        st = mp.budget_ledger_status([{"phase": "A", "checkpoint": str(path), "authorized_requests": 5,
                                       "authorized_by": "user", "date": "2026-12-02"}])
        self.assertTrue(st["checkpoints"][0]["over_budget"])
        self.assertEqual(st["requests_allowed_now"], 0)

    def test_no_authorization_or_the_sample_budget_allows_nothing(self):
        path = self.build_registry()
        self.assertEqual(mp.budget_ledger_status([])["requests_allowed_now"], 0)
        st = mp.budget_ledger_status([{"phase": "A", "checkpoint": str(path), "authorized_requests": 100,
                                       "authorized_by": "user", "date": "2026-12-02"}], forbidden_checkpoints=[path])
        self.assertEqual(st["requests_allowed_now"], 0)
        self.assertIn("never reused", st["refused"][0]["refused"])
        for bad in ({"authorized_requests": -1, "authorized_by": "user"}, {"authorized_requests": 5},
                    {"authorized_requests": True, "authorized_by": "user"}, {"authorized_requests": "5", "authorized_by": "u"}):
            st = mp.budget_ledger_status([{"phase": "A", "checkpoint": str(path), "date": "x", **bad}])
            self.assertEqual(st["requests_allowed_now"], 0, bad)

    def test_request_estimate_arithmetic(self):
        e = mp.estimate_requests(10, self.ws.cfg, {"half": {"share_empty": 0.5, "mean_pages_with_data": 3.0}})
        self.assertEqual((e["minimum_requests"], e["ceiling_without_splits"]), (10, 200))
        self.assertEqual(e["scenarios"]["half"]["requests"], 25)          # 5 x 2 confirmations + 5 x 3 pages


# ----------------------------------------------------------------------------- revisits
class RevisitTests(unittest.TestCase):
    def test_revisit_classes(self):
        tmp = tempfile.TemporaryDirectory(prefix="m3test_", dir=PROJECT_ROOT / "logs")
        self.addCleanup(tmp.cleanup)
        ws = Workspace(self)
        path = Path(tmp.name) / "cp.sqlite"
        spec = {"waiting": (date(2026, 11, 1), date(2026, 12, 1), "2026-12-01T10:00:00Z"),
                "current": (date(2026, 12, 1), date(2026, 12, 3), "2026-12-02T10:00:00Z"),
                "due": (date(2026, 8, 1), date(2026, 9, 1), "2026-09-05T10:00:00Z"),
                "final": (date(2024, 1, 1), date(2024, 2, 1), "2026-12-01T10:00:00Z")}
        ids = {}
        with Checkpoint(path) as cp:
            for name, (s, e, done) in spec.items():
                w = make_window("GWATERLVL", "Alpha", "North", "CGWB", s, e, 1000, TODAY)
                cp.register_windows([w])
                ids[w.window_id] = name
                with cp.tx() as c:
                    c.execute("UPDATE windows SET status='VERIFIED_COMPLETE', completed_utc=? WHERE window_id=?",
                              (done, w.window_id))
        with mp.ReadOnlyRegistry(path) as reg:
            r = mp.revisit_schedule(reg, ws.cfg, TODAY)
        got = {ids[w["window_id"]]: cls for cls, ws_ in r["windows"].items() for w in ws_}
        self.assertEqual(got, {"waiting": "WAITING", "current": "CURRENT_PERIOD", "due": "DUE_FINAL_REVISIT",
                               "final": "FINAL"})


# ----------------------------------------------------------------------------- read-only safety and CLI
class SafetyTests(PlanningCase):
    def listing(self, path: Path):
        return sorted(p.name for p in path.parent.iterdir())

    def test_planning_never_changes_the_checkpoint_or_creates_side_files(self):
        path = self.build_registry()
        before, files = mp.file_sha256(path), self.listing(path)
        run = mp.dry_run(path, self.ws.cfg, TODAY)
        self.assertEqual(run.summary["network_requests_sent"], 0)
        self.assertEqual(mp.file_sha256(path), before)
        self.assertEqual(self.listing(path), files)
        self.assertEqual(run.summary["checkpoint_sha256_before"], run.summary["checkpoint_sha256_after"])
        n = len(self.fake.calls)                                         # the fake server sees no new call
        mp.dry_run(path, self.ws.cfg, TODAY)
        self.assertEqual(len(self.fake.calls), n)

    def test_missing_or_foreign_checkpoint_is_refused(self):
        tmp = tempfile.TemporaryDirectory(prefix="m3test_", dir=PROJECT_ROOT / "logs")
        self.addCleanup(tmp.cleanup)
        with self.assertRaises(mp.PlanningError):
            mp.ReadOnlyRegistry(Path(tmp.name) / "missing.sqlite")
        other = Path(tmp.name) / "other.sqlite"
        con = sqlite3.connect(other)
        con.execute("CREATE TABLE t (x)")
        con.close()
        with self.assertRaises(mp.PlanningError):
            mp.ReadOnlyRegistry(other)

    def test_planning_code_has_no_network_path(self):
        for path in (Path(mp.__file__), Path(plan_m3.__file__)):
            text = path.read_text(encoding="utf-8")
            for token in ("transport", "api_client", "WrisClient", "urllib", "http.client", "socket"):
                self.assertNotIn(f"import {token}", text, f"{path.name} imports {token}")
                self.assertNotIn(f".{token} import", text, f"{path.name} imports from {token}")

    def test_cli_writes_only_its_output_folder_and_refuses_data_and_outside_paths(self):
        path = self.build_registry()
        before = mp.file_sha256(path)
        # The CLI resolves relative output paths against a stand-in project root inside this test's
        # temporary workspace, so even a regression can never write into the real project's data/.
        fake_root = self.ws.dir / "fake_project"
        fake_root.mkdir()
        patcher = mock.patch.object(plan_m3, "PROJECT_ROOT", fake_root)
        patcher.start()
        self.addCleanup(patcher.stop)
        code = plan_m3.main(["--checkpoint", str(path), "--today", "2026-12-02", "--out", "plan_out"])
        self.assertEqual(code, 0)
        out = fake_root / "plan_out"
        self.assertEqual(sorted(os.listdir(out)), ["collection_manifest.json", "coverage_matrix.json",
                                                   "discovery_tasks.json", "dry_run_report.md", "dry_run_summary.json"])
        summary = json.loads((out / "dry_run_summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["claim"]["claim"], mp.NO_CLAIM)
        self.assertEqual(mp.file_sha256(path), before)
        outside = self.ws.dir / "outside_fake_project"
        for bad in ("data/audit/m3/plan", "data/raw/groundwater/collection/x", "E:/Aqua/x", str(outside)):
            self.assertEqual(plan_m3.main(["--checkpoint", str(path), "--today", "2026-12-02", "--out", bad]), 2, bad)
        self.assertFalse((fake_root / "data").exists())
        self.assertFalse(outside.exists())
        self.assertFalse((PROJECT_ROOT / "data/audit/m3/plan").exists())  # discovery/ exists since live Phase A
        self.assertEqual(plan_m3.main(["--checkpoint", str(self.ws.dir / "none.sqlite"), "--out", "plan_out"]), 2)
        self.assertEqual(plan_m3.safe_output_dir(Path("docs/x"), PROJECT_ROOT), PROJECT_ROOT / "docs/x")


# ----------------------------------------------------------------------------- self-audit corrections (2026-12-02)
class SelfAuditDiscoveryTests(PlanningCase):
    def test_empty_confirmations_need_distinct_archived_files(self):
        row = lambda c, uid, body, n=0: {"classification": c, "attempt_uid": uid, "record_count": n,  # noqa: E731
                                         "body_rel": body}
        st, info = mp._task_status([row("EMPTY", "u1", "r/x.body"), row("EMPTY", "u2", "r/x.body")], 0, 2)
        self.assertEqual((st, info["independent_empty_confirmations"]), (mp.D_EMPTY_UNCONFIRMED, 1))
        st, info = mp._task_status([row("EMPTY", "u1", "r/x.body"), row("EMPTY", "u2", "r/y.body")], 0, 2)
        self.assertEqual((st, info["independent_empty_confirmations"]), (mp.D_EMPTY_CONFIRMED, 2))
        st, info = mp._task_status([row("EMPTY", "u1", None), row("EMPTY", "u2", None)], 0, 2)
        self.assertEqual((st, info["independent_empty_confirmations"]), (mp.D_EMPTY_UNCONFIRMED, 0))
        self.assertEqual(mp._task_status([row("OK", "u1", None, 3)], 3, 2)[0], mp.D_INCONSISTENT)
        self.assertEqual(mp._task_status([row("OK", "u1", "r/z.body", 3)], 3, 2)[0], mp.D_VERIFIED)

    def test_real_empty_confirmations_have_distinct_archived_files(self):
        self.build_registry()
        col.cmd_discover(self.ctx, ["Alpha"], ["South"], None)
        t = next(t for t in self.tasks() if t["district_id"] == "102")
        self.assertEqual((t["status"], t["independent_empty_confirmations"]), (mp.D_EMPTY_CONFIRMED, 2))

    def test_one_district_id_listed_under_two_states_is_one_agency_task(self):
        masters = {"/masterState/StateList": OK([{"statecode": "11", "state": "Alpha"},
                                                 {"statecode": "12", "state": "Beta"}]),
                   "/masterDistrict/getDistrictbyState": OK([{"district_id": "101", "districtname": "North"}]),
                   "/masterAgency/AgencyListInAnyCase": OK([{"agencyid": "1", "agencyname": "CGWB"}])}
        self.fake = FakeWris(data={}, masters=masters)
        self.ctx = self.ctx_for(self.fake)
        self.assertEqual(col.cmd_discover(self.ctx, ["Alpha", "Beta"], ["North"], None)["run_status"], "COMPLETED")
        ag = [t for t in self.tasks() if t["kind"] == mp.KIND_AGENCIES]
        self.assertEqual(len(ag), 1)                                     # one request payload, one task
        self.assertEqual((ag[0]["state_code"], [s["state_code"] for s in ag[0]["other_scopes"]]), ("11", ["12"]))
        self.assertEqual(ag[0]["attempts"], 2)

    def test_discovery_queue_is_resumable_capped_and_skips_review(self):
        self.build_registry()
        tasks = self.tasks()
        qa = mp.discovery_queue(tasks, "A", 10)
        self.assertEqual([(q["kind"], q["payload"].get("statecode"), q["purpose"]) for q in qa["queue"]],
                         [(mp.KIND_STATES, None, "refresh state list"), (mp.KIND_DISTRICTS, "12", "discover"),
                          (mp.KIND_DISTRICTS, "13", "discover")])
        capped = mp.discovery_queue(tasks, "A", 2)
        self.assertEqual((len(capped["queue"]), capped["deferred_by_cap"]), (2, 1))
        qb = mp.discovery_queue(tasks, "B", 10)
        self.assertEqual([(q["payload"]["district_id"], q["purpose"]) for q in qb["queue"]],
                         [("102", "confirm empty agency list")])
        col.cmd_discover(self.ctx, ["Alpha"], ["South"], None)           # the queued confirmation is done
        self.assertEqual(mp.discovery_queue(self.tasks(), "B", 10)["queue"], [])
        review = [dict(t, status=mp.D_CONFLICT) if t["state_code"] == "12" and t["kind"] == mp.KIND_DISTRICTS else t
                  for t in tasks]
        qa = mp.discovery_queue(review, "A", 10)
        self.assertNotIn("12", [q["payload"].get("statecode") for q in qa["queue"]])
        self.assertEqual(len(qa["excluded_for_review"]), 1)
        for bad in (("C", 1), ("A", -1), ("A", True)):
            with self.assertRaises(mp.PlanningError):
                mp.discovery_queue(tasks, *bad)

    def test_registry_drift_detects_a_renamed_district(self):
        self.build_registry()
        raw = self.ctx.profile.raw_dir
        with self.reg() as reg:
            d = mp.registry_drift(reg, raw)
            self.assertEqual((d["status"], d["tasks_checked"]), ("CONSISTENT", 5))   # states, Alpha, 101, 103, 104
            self.assertEqual(mp.registry_drift(reg, None)["status"], "NOT_CHECKED")
        masters = registry_masters()
        old = masters["/masterDistrict/getDistrictbyState"]

        def renamed(req):
            r = old(req)
            if req.json_body["statecode"] != "11":
                return r
            return OK([dict(x, districtname="Northern") if x["district_id"] == "101" else x for x in r["data"]])
        masters["/masterDistrict/getDistrictbyState"] = renamed
        self.fake = FakeWris(data={}, masters=masters)
        self.ctx = self.ctx_for(self.fake)
        self.assertEqual(col.cmd_discover(self.ctx, ["Alpha"], [], None)["run_status"], "COMPLETED")
        with self.reg() as reg:
            d = mp.registry_drift(reg, raw)
            names = {r["district_name_source"] for r in reg.con.execute("SELECT * FROM geo_districts")}
        self.assertIn("North", names)                                    # INSERT OR IGNORE kept the old name
        self.assertNotIn("Northern", names)
        self.assertEqual(d["status"], "DRIFT_OR_ARCHIVE_PROBLEM")
        p = next(p for p in d["problems"] if p["kind"] == mp.KIND_DISTRICTS)
        self.assertEqual((p["missing_from_registry"], p["not_in_latest_response"]),
                         ([["101", "Northern"]], [["101", "North"]]))


class SelfAuditManifestTests(PlanningCase):
    def manifest(self, **kw):
        with self.reg() as reg:
            return mp.build_manifest(reg, self.ws.cfg, TODAY, **kw)

    def registered(self):
        with Checkpoint(self.ctx.profile.checkpoint_path, readonly=True) as cp:
            return {r[0] for r in cp.con.execute("SELECT window_id FROM windows")}

    def test_manifest_matches_cmd_plan_with_existing_windows(self):
        self.build_registry()
        col.cmd_plan(self.ctx, [], [], [], ["Alpha|North|CGWB"], "2024-01-01", "2024-01-01", False, False)
        before = self.registered()
        self.assertEqual(len(before), 1)                                 # one existing day window
        m = self.manifest(start=date(2024, 1, 1), end=date(2024, 3, 31))
        self.assertEqual(len(m["windows_overlap_adjusted"]), 1)
        self.assertEqual((m["windows_generated_before_reduction"], m["windows_from_plan"],
                          m["windows_existing_covering"], m["windows"]), (6, 6, 1, 7))
        jan = [(r["api_startdate"], r["api_enddate"], r["origin"], r["eligibility"]) for r in m["rows"]
               if r["agency"] == "CGWB" and r["start_date"] < "2024-02-01"]
        self.assertEqual(jan, [("2024-01-01", "2024-01-01", "EXISTING", mp.E_RESUME),
                               ("2024-01-02", "2024-01-31", "PLAN", mp.E_PLAN)])
        to_register = {r["manifest_id"] for r in m["rows"] if r["eligibility"] == mp.E_PLAN}
        out = col.cmd_plan(self.ctx, ["Alpha"], [], [], [], "2024-01-01", "2024-03-31", False, False)
        self.assertEqual(self.registered() - before, to_register)        # exactly the IDs cmd_plan registers
        self.assertEqual(out["windows_new"], len(to_register))
        again = self.manifest(start=date(2024, 1, 1), end=date(2024, 3, 31))
        self.assertEqual(again["scope_id"], m["scope_id"])               # stable across registration
        self.assertEqual(again["windows_to_register"], 0)

    def test_confirmed_empty_agency_list_makes_the_district_unavailable(self):
        self.build_registry()
        col.cmd_discover(self.ctx, ["Alpha"], ["South"], None)
        m = self.manifest(start=date(2024, 1, 1), end=date(2024, 1, 31))
        self.assertEqual([(u["district_id"], u["coverage"]) for u in m["unavailable_geography"]],
                         [("102", mp.C_UNAVAILABLE)])
        self.assertEqual(m["excluded_unknown_geography"], [])
        with self.reg() as reg:
            c = mp.coverage_matrix(reg, self.ws.cfg, date(2024, 1, 1), date(2024, 1, 31))
        south = next(d for d in c["districts"] if d["district_id"] == "102")
        self.assertEqual(south["geography"], mp.C_UNAVAILABLE)
        alpha = next(s for s in c["states"] if s["state"] == "Alpha")
        self.assertEqual((alpha["geography"], alpha["districts_unavailable"]), ("DISCOVERED_AS_LISTED_BY_SOURCE", 1))
        self.assertEqual(c["claim"]["claim"], mp.NO_CLAIM)                # Beta and Gamma are still undiscovered
        north = next(d for d in c["districts"] if d["district_id"] == "101")
        self.assertEqual(north["triple_days_by_class"], {mp.C_NOT_PLANNED: 62})    # district-level rollup

    def test_job_scope_overlaps_are_detected_across_scopes(self):
        a = {"label": "A", "requests": [["Alpha", "North", "CGWB", "2024-01-01", "2024-02-01"]]}
        b = {"label": "B", "requests": [["Alpha", "North", "CGWB", "2024-01-31", "2024-03-01"],
                                        ["Alpha", "North", "CGWB", "2024-02-01", "2024-03-01"],   # adjacent only
                                        ["Alpha", "NORTH", "CGWB", "2024-01-01", "2024-02-01"]]}  # unverified variant
        self.assertEqual([c["new"] for c in mp.scope_conflicts(b, [a])], [["2024-01-31", "2024-03-01"]])
        alias = mp.AliasMap([{"state": "Alpha", "agency": "CGWB", "district_variants": ["North", "NORTH"],
                              "canonical": "North", "status": "VERIFIED"}])
        self.assertEqual(len(mp.scope_conflicts(b, [a], alias)), 2)
        self.build_registry()
        m = self.manifest(start=date(2024, 1, 1), end=date(2024, 3, 31))
        scope = mp.job_scope(m, "batch-1")
        self.assertEqual((scope["scope_id"], len(scope["requests"])), (m["scope_id"], len(m["rows"])))
        later = mp.job_scope(self.manifest(start=date(2024, 3, 1), end=date(2024, 4, 30)), "batch-2")
        self.assertEqual(len(mp.scope_conflicts(later, [scope])), 2)    # March of both triples
        self.assertEqual(mp.scope_conflicts(later, []), [])


class SelfAuditVocabularyTests(unittest.TestCase):
    def test_coverage_words_match_the_collector(self):
        from level1_groundwater.src.checkpoint import STATUSES
        self.assertEqual(set(mp.WINDOW_CLASS), set(STATUSES) - {"SPLIT"})
        for s in ("VERIFIED_EMPTY", "FAILED", "REVIEW_REQUIRED", "BLOCKED"):
            self.assertEqual(mp.WINDOW_CLASS[s], s)
        self.assertEqual((mp.C_EMPTY, mp.C_REVIEW, mp.C_BLOCKED, mp.D_UNCHECKED, mp.C_UNAVAILABLE),
                         ("VERIFIED_EMPTY", "REVIEW_REQUIRED", "BLOCKED", "NOT_CHECKED", "UNAVAILABLE"))
        self.assertLessEqual({"COLLECTED", "VERIFIED_EMPTY", "PENDING", "FAILED", "REVIEW_REQUIRED", "UNKNOWN",
                              "UNAVAILABLE", "NOT_CHECKED"}, set(mp.COVERAGE_CLASSES))
        for s in STATUSES:
            self.assertIn(mp.eligibility(s), (mp.E_RESUME, mp.E_RECOVER, mp.E_DONE, mp.E_SPLIT, mp.E_OPERATOR))
        w = {"start_date": "2024-01-01", "end_exclusive": "2024-01-03", "status": "BLOCKED",
             "completed_utc": None, "open_ended": 0}
        cells = mp._month_cells([w], [(date(2024, 1, 1), date(2024, 1, 3))], 90)
        self.assertEqual(cells[0]["days_by_class"], {mp.C_BLOCKED: 2})


class SelfAuditBudgetTests(PlanningCase):
    def auth(self, path, n, phase="A"):
        return {"phase": phase, "checkpoint": str(path), "authorized_requests": n, "authorized_by": "user",
                "date": "2026-12-02"}

    def test_sample_checkpoint_is_refused_by_its_recorded_profile(self):
        path = self.build_registry()                                     # fixtures record profile 'sample'
        st = mp.budget_ledger_status([self.auth(path, 100)])              # no path list given
        self.assertEqual(st["requests_allowed_now"], 0)
        self.assertIn("never reused", st["refused"][0]["refused"])

    def test_a_phase_is_authorized_once_per_checkpoint(self):
        path = self.m3_copy(self.build_registry())
        st = mp.budget_ledger_status([self.auth(path, 10), self.auth(str(path).upper(), 10)])
        self.assertEqual((st["checkpoints"][0]["authorized"], len(st["refused"])), (10, 1))
        self.assertIn("already authorized", st["refused"][0]["refused"])
        st = mp.budget_ledger_status([self.auth(path, 10), self.auth(path, 5, "B")])
        self.assertEqual((st["checkpoints"][0]["authorized"], st["requests_allowed_now"]), (15, 7))

    def test_review_tasks_are_not_counted_as_requests(self):
        self.build_registry()
        tasks = [dict(t, status=mp.D_CONFLICT) if t["state_code"] == "12" and t["kind"] == mp.KIND_DISTRICTS else t
                 for t in self.tasks()]
        b = mp.discovery_budget(tasks)
        self.assertEqual(b["phase_A_district_lists"]["base_requests"], 2)
        self.assertEqual(len(b["tasks_needing_review_not_counted"]), 1)

    def test_live_budget_preflight_fails_closed(self):
        sample = self.build_registry()
        cp = self.m3_copy(sample)                                        # 8 requests already in its ledger
        auths = [self.auth(cp, 20)]
        ok = mp.live_budget_preflight("collection", 20, 5, cp, auths)
        self.assertEqual((ok["allowed"], ok["max_sendable_this_invocation"]), (True, 5))
        self.assertEqual(mp.live_budget_preflight("collection", 20, 50, cp, auths)["max_sendable_this_invocation"], 12)
        refused = {"null budget": ("collection", None, 5, cp, auths), "zero budget": ("collection", 0, 5, cp, auths),
                   "bool budget": ("collection", True, 5, cp, auths), "no max": ("collection", 20, None, cp, auths),
                   "zero max": ("collection", 20, 0, cp, auths), "sample profile": ("sample", 20, 5, cp, auths),
                   "budget differs": ("collection", 25, 5, cp, auths), "no authorization": ("collection", 20, 5, cp, []),
                   "used up": ("collection", 8, 5, cp, [self.auth(cp, 8)]),
                   "sample checkpoint": ("collection", 20, 5, sample, [self.auth(sample, 20)])}
        for name, args in refused.items():
            r = mp.live_budget_preflight(*args)
            self.assertFalse(r["allowed"], name)
            self.assertEqual(r["max_sendable_this_invocation"], 0, name)
            self.assertTrue(r["reasons"], name)
        self.assertIn("null", " ".join(mp.live_budget_preflight("collection", None, 5, cp, auths)["reasons"]))

    def test_storage_estimate_and_disk_preflight(self):
        e = mp.storage_estimate(1000)
        self.assertEqual(e["estimated_bytes"], -(-1000 * 6_944_363 // 13_444))
        self.assertEqual(e["required_with_safety_factor"], 2 * e["estimated_bytes"])
        d = mp.disk_preflight(self.ws.dir / "not" / "yet", 1)
        self.assertTrue(d["ok"])
        self.assertEqual(Path(d["measured_at"]), self.ws.dir)
        self.assertFalse((self.ws.dir / "not").exists())                 # read-only: nothing created
        self.assertFalse(mp.disk_preflight(self.ws.dir, 10 ** 18)["ok"])


class SelfAuditSafetyTests(PlanningCase):
    def test_planning_is_refused_while_a_collector_holds_the_writer_lock(self):
        path = self.build_registry()
        with Checkpoint(path):
            self.assertTrue(mp.writer_active(path))
            with self.assertRaises(mp.PlanningError):
                mp.ReadOnlyRegistry(path)
            with self.assertRaises(mp.PlanningError):
                mp.dry_run(path, self.ws.cfg, TODAY)
        self.assertFalse(mp.writer_active(path))
        with mp.ReadOnlyRegistry(path):
            pass


if __name__ == "__main__":
    unittest.main()
