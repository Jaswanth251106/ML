"""Test group G: workspace protection, safety gates, budget, host allow-list, discovery, CLI."""
import contextlib
import copy
import csv
import hashlib
import io
import json
import sys
import unittest
from datetime import date
from pathlib import Path

from level1_groundwater import collect_groundwater as cli
from level1_groundwater.src import collector as col
from level1_groundwater.src import geography as geo
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.config import (DEFAULT_CONFIG, PROJECT_ROOT, ConfigError, UnsafePathError, ensure_writable,
                                           legacy_roots, load_config, validate)
from level1_groundwater.src.request_planner import PlanError
from level1_groundwater.src.transport import HostNotAllowed, Request, urllib_transport

from .fakes import FakeWris, data_calls, series
from .helpers import KEY, PAIR, TODAY, CollectorMixin

LEGACY = [Path("E:/Aqua"), Path("E:/classification model"), Path("E:/MODEL")]


def raw_config():
    return json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))


def masters():
    states = {"statusCode": 200, "message": "ok", "data": [{"statecode": "33", "state": "Tamil Nadu"},
                                                          {"statecode": "08", "state": "Rajasthan"}]}
    districts = {
        "33": [{"district_id": "603", "districtname": "COIMBATORE"}, {"district_id": "604", "districtname": "SALEM"},
               {"district_id": "700", "districtname": "SALEM"}],
        "08": [{"district_id": "110", "districtname": "JAIPUR"}]}
    agencies = {"603": [{"agencyid": "1", "agencyname": "CGWB"}, {"agencyid": "9", "agencyname": "Tamil Nadu GW"}]}

    def d(req):
        return {"statusCode": 200, "message": "ok", "data": districts[req.json_body["statecode"]]}

    def a(req):
        rows = agencies.get(req.json_body["district_id"])
        return {"statusCode": 200, "message": "ok", "data": rows} if rows else \
            {"statusCode": 500, "message": "No data found for the given criteria.", "data": []}

    return {"/masterState/StateList": states, "/masterDistrict/getDistrictbyState": d,
            "/masterAgency/AgencyListInAnyCase": a}


class PathSafetyTests(unittest.TestCase):
    def test_writable_paths_must_be_inside_project(self):
        self.assertEqual(ensure_writable(Path("data/x"), PROJECT_ROOT, LEGACY), (PROJECT_ROOT / "data/x").resolve())
        for bad in (Path("C:/Windows/temp/x"), Path("../outside"), Path("data/../../outside")):
            with self.assertRaises(UnsafePathError, msg=str(bad)):
                ensure_writable(bad, PROJECT_ROOT, LEGACY)

    def test_legacy_folders_refused_even_if_root_were_wider(self):
        for bad in ("E:/Aqua/data/x.sqlite", "E:/classification model/level1_groundwater/out",
                    "E:/MODEL/checkpoints/a.sqlite"):
            with self.assertRaises(UnsafePathError, msg=bad):
                ensure_writable(Path(bad), Path("E:/"), LEGACY)

    def test_default_config_paths_inside_project_and_outside_legacy(self):
        cfg = load_config()
        roots = legacy_roots()
        for prof in cfg.profiles.values():
            for p in (prof.checkpoint_path, prof.raw_dir, prof.processed_dir, prof.audit_dir):
                p.relative_to(PROJECT_ROOT.resolve())
                self.assertFalse(any(str(p).lower().startswith(str(r).lower()) for r in roots), p)
        snap = cfg.raw.get("legacy_registry_snapshot")
        if snap:
            with self.assertRaises(UnsafePathError):
                ensure_writable(Path(snap), PROJECT_ROOT, roots)

    def test_config_rejections(self):
        def bad(mut):
            raw = copy.deepcopy(raw_config())
            mut(raw)
            with self.assertRaises(ConfigError):
                validate(raw, PROJECT_ROOT, LEGACY)

        bad(lambda r: r["profiles"]["sample"].update(checkpoint_path="E:/Aqua/x.sqlite"))
        bad(lambda r: r["profiles"]["sample"].update(raw_dir="D:/AquaViz_Data/raw"))
        bad(lambda r: r["profiles"]["sample"].update(request_budget=None))
        bad(lambda r: r["profiles"]["collection"].update(checkpoint_path=r["profiles"]["sample"]["checkpoint_path"]))
        bad(lambda r: r["source"].update(api_key="abc"))
        bad(lambda r: r["source"].update(base_url="http://indiawris.gov.in"))
        bad(lambda r: r["source"].update(base_url="https://example.org"))
        bad(lambda r: r["collection"].update(page_size=5000, max_page_size=5000))
        bad(lambda r: r["collection"].update(start_date="2019-12-01"))
        bad(lambda r: r["network"].update(requests_per_second=10))
        bad(lambda r: r.update(log_dir="C:/temp/logs"))
        bad(lambda r: r.pop("network"))

    def test_shipped_config_has_no_state_hardcoding_or_credentials(self):
        raw = raw_config()
        col_ = raw["collection"]
        self.assertEqual((col_["state_filters"], col_["district_filters"], col_["agency_filters"]), ([], [], []))
        self.assertEqual(raw["profiles"]["sample"]["request_budget"], 30)
        text = DEFAULT_CONFIG.read_text(encoding="utf-8").lower()
        self.assertNotIn("tamil", text)
        self.assertNotIn("rain", text)
        self.assertNotIn("evapo", text)


class GateAndBudgetTests(CollectorMixin, unittest.TestCase):
    def test_profile_budget_is_hard_cap(self):
        self.make({KEY: series(200, date(2024, 1, 1))}, budget=5)
        self.plan(end="2024-06-30")
        out = self.collect()
        self.assertEqual(out["run_status"], "BUDGET_EXHAUSTED")
        self.assertEqual(len(self.fake.calls), 5)
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 5)

    def test_max_requests_above_budget_refused(self):
        self.make()
        self.plan()
        with self.assertRaises(col.Refused):
            self.collect(max_requests=31)
        self.assertEqual(self.fake.calls, [])

    def test_collection_profile_refused_without_m3(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        ctx = self.context("collection")
        for authorize in (False, True):         # M3 NOT STARTED: the flag alone is not enough
            with self.assertRaises(col.Refused):
                col.cmd_collect(ctx, "start", None, {}, None, False, authorize)
            with self.assertRaises(col.Refused):
                col.cmd_plan(ctx, [], [], [], [PAIR], "2024-01-01", "2024-01-31", True, False, authorize)
        self.ws.set_m3("IN PROGRESS")
        with self.assertRaises(col.Refused):    # M3 in progress but no explicit flag
            col.cmd_collect(ctx, "start", None, {}, None, False, False)
        self.assertEqual(self.fake.calls, [])
        self.assertFalse(ctx.profile.checkpoint_path.exists())
        col.cmd_plan(ctx, [], [], [], [PAIR], "2024-01-01", "2024-01-31", True, False, True)
        # M3 integration (ADR-0014, IR-1): before it, this call ran an unbounded 'collection' start (no
        # cumulative budget) and completed. It is now refused before any request: M3 data runs need an
        # allowed phase C/D gate decision through m3_collect.py, whatever M3's status and the flag.
        for command in ("start", "resume"):
            with self.assertRaises(col.Refused):
                col.cmd_collect(ctx, command, None, {}, None, False, True)
            with self.assertRaises(col.Refused):
                col.cmd_collect(ctx, command, 1000, {}, None, False, True)
        self.assertEqual(self.fake.calls, [])

    def test_sample_and_collection_never_share_state(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        self.collect()
        coll = self.context("collection")
        self.assertNotEqual(coll.profile.checkpoint_path, self.ctx.profile.checkpoint_path)
        self.assertFalse(coll.profile.checkpoint_path.exists())
        with self.assertRaises(Exception):
            Checkpoint(self.ctx.profile.checkpoint_path, profile="collection")

    def test_dry_run_sends_nothing_and_writes_nothing(self):
        self.make()
        res = col.cmd_plan(self.ctx, [], [], [], [PAIR], "2020-01-01", None, True, True)
        self.assertEqual(res["windows"], 84)    # 2020-01 .. 2026-12 (clipped to today)
        self.assertFalse(self.ctx.profile.checkpoint_path.exists())
        self.assertEqual(col.cmd_collect(self.ctx, "sample", None, {}, None, True)["runnable_windows"], 0)
        self.assertEqual(self.fake.calls, [])


class HostAndEndpointTests(CollectorMixin, unittest.TestCase):
    def test_transport_refuses_foreign_host_before_sending(self):
        send = urllib_transport(["indiawris.gov.in"])
        with self.assertRaises(HostNotAllowed):
            send(Request("GET", "https://example.org/x"))

    def test_client_stops_when_host_refused(self):
        self.make()

        def refuse(_req):
            raise HostNotAllowed("host 'evil.example' not allowed")

        self.fake.push(refuse)
        self.plan()
        out = self.collect()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        # M2 correction (Codex defect 1): this refusal comes from inside the transport, i.e. after the
        # attempt was reserved. A reservation is never refunded automatically, so the ledger charges 1
        # (it was 0 before the correction). The fake transport is the component that refused.
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 1)
        self.assertEqual(self.windows()[0]["status"], "PENDING")

    def test_destination_refused_before_reservation_is_not_charged(self):
        """The client checks host, scheme and port before reserving; a refused URL costs nothing."""
        self.make()
        self.plan()
        self.ctx.cfg.source["allowed_hosts"] = ["other.example"]   # the configured host is now off the list
        out = self.collect()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 0)
        self.assertEqual(self.fake.calls, [])

    def test_only_groundwater_endpoints_are_called(self):
        self.make({KEY: series(25, date(2024, 1, 3))}, masters=masters())
        col.cmd_discover(self.ctx, ["Tamil Nadu"], ["COIMBATORE"], None)
        self.plan()
        self.collect()
        allowed = {"/Dataset/Ground%20Water%20Level", "/masterState/StateList", "/masterDistrict/getDistrictbyState",
                   "/masterAgency/AgencyListInAnyCase"}
        for c in self.fake.calls:
            self.assertTrue(c.url.startswith("https://indiawris.gov.in/"), c.url)
            self.assertIn(c.url.split("indiawris.gov.in", 1)[1].split("?")[0], allowed)
            self.assertNotRegex(c.url.lower(), "rain|evapo|\\bet\\b")


class DiscoveryTests(CollectorMixin, unittest.TestCase):
    def test_bounded_discovery_is_incomplete_and_keeps_ids(self):
        self.make(masters=masters())
        out = col.cmd_discover(self.ctx, ["Tamil Nadu"], ["COIMBATORE", "SALEM"], None)
        self.assertEqual(out["run_status"], "COMPLETED")
        reg = out["registry"]
        self.assertEqual(reg["registry_status"], "INCOMPLETE")       # Rajasthan districts not fetched
        self.assertEqual((reg["states_discovered"], reg["districts_discovered"]), (2, 3))
        self.assertEqual(reg["district_rows_sharing_a_name"], 2)     # SALEM 604 and 700 kept apart
        with self.cp() as cp:
            salem = cp.con.execute("SELECT district_id, aliases FROM geo_districts WHERE district_name_source='SALEM' "
                                   "ORDER BY district_id").fetchall()
            self.assertEqual([tuple(r) for r in salem], [("604", "700"), ("700", "604")])
            self.assertEqual([(p.state, p.district, p.agency) for p in geo.pairs(cp)],
                             [("Tamil Nadu", "COIMBATORE", "CGWB"), ("Tamil Nadu", "COIMBATORE", "Tamil Nadu GW")])
            evidence = cp.con.execute("SELECT COUNT(*) FROM geo_agencies WHERE evidence_attempt_uid IS NULL").fetchone()[0]
        self.assertEqual(evidence, 0)

    def test_explicit_pair_must_be_in_verified_registry(self):
        self.make(masters=masters())
        col.cmd_discover(self.ctx, ["Tamil Nadu"], ["COIMBATORE"], None)
        with self.assertRaises(PlanError):
            col.cmd_plan(self.ctx, [], [], [], ["Rajasthan|JAIPUR|CGWB"], "2024-01-01", "2024-01-31", False, False)
        res = col.cmd_plan(self.ctx, [], [], [], [PAIR], "2024-01-01", "2024-01-31", False, False)
        self.assertEqual(res["windows_new"], 1)

    def test_case_variant_districts_without_verified_alias_are_both_planned(self):
        """M2 correction (Codex defect 10). Until the correction this test asserted that 'Jaipur' and
        'JAIPUR' were planned once (an unconditional case-insensitive merge). They are two source
        district IDs (384 and 108116) and no verified alias joins them, so both requests are now kept
        and reported as an unverified variant group instead of being merged on a name match."""
        m = masters()
        rj = [{"district_id": "384", "districtname": "Jaipur"}, {"district_id": "108116", "districtname": "JAIPUR"}]
        m["/masterDistrict/getDistrictbyState"] = lambda req: {"statusCode": 200, "message": "ok", "data": rj}
        m["/masterAgency/AgencyListInAnyCase"] = lambda req: {"statusCode": 200, "message": "ok",
                                                             "data": [{"agencyid": "1", "agencyname": "CGWB"}]}
        self.make(masters=m)
        out = col.cmd_discover(self.ctx, ["Rajasthan"], ["JAIPUR"], None)
        self.assertEqual(len(out["agencies"]), 2)                 # both district IDs kept in the registry
        res = col.cmd_plan(self.ctx, ["Rajasthan"], [], [], [], "2024-01-01", "2024-03-31", False, False)
        self.assertEqual((res["pairs"], res["windows_new"]), (2, 6))
        self.assertEqual(res["verified_alias_pairs_dropped"], [])
        self.assertEqual(len(res["unverified_variant_groups_kept"]), 1)
        kinds = {n["kind"] for n in res["registry_variant_notes"]}
        self.assertIn("CASE_VARIANTS", kinds)
        # re-planning one spelling later is the same request: no new windows, none merged across spellings
        res = col.cmd_plan(self.ctx, [], [], [], ["Rajasthan|Jaipur|CGWB"], "2024-01-01", "2024-01-31", False, False)
        self.assertEqual((res["windows_new"], res["windows_skipped_verified_alias"]), (0, []))

    def test_malformed_master_record_fails_loudly(self):
        bad = masters()
        bad["/masterState/StateList"] = {"statusCode": 200, "message": "ok", "data": [{"state": "No Code"}]}
        self.make(masters=bad)
        out = col.cmd_discover(self.ctx, [], [], None)
        self.assertEqual(out["run_status"], "FAILED")
        self.assertIn("without code", out["error"])

    def test_legacy_snapshot_imported_read_only_and_unverified(self):
        self.make()
        src = self.ws.dir / "legacy_pairs.csv"
        with open(src, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["state_name", "district_name", "agency_name", "agency_id", "source_district_ids"])
            w.writerow(["Tamil Nadu", "COIMBATORE", "CGWB", "1", "603"])
            w.writerow(["Punjab", "Tarn Taran ", "CGWB", "1", "41;42"])
        before = hashlib.sha256(src.read_bytes()).hexdigest()
        out = col.cmd_discover(self.ctx, [], [], None, import_legacy=src)
        self.assertEqual(out["legacy_rows_imported"], 3)
        self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), before)
        self.assertEqual(self.fake.calls, [])                      # import-only discovery sends nothing
        with self.cp() as cp:
            self.assertEqual(geo.pairs(cp), [])                    # never treated as verified
            # M2 correction (Codex re-verification, geographic whitespace finding). Until Revision 4 the import
            # trimmed 'Tarn Taran ' and this asserted 2 request pairs. Source spellings are now kept exactly; the
            # padded one cannot be sent as its own request, so it is reported as unresolved instead of trimmed.
            self.assertEqual([(p.state, p.district) for p in geo.pairs(cp, include_unverified=True)],
                             [("Tamil Nadu", "COIMBATORE")])
            padded = geo.unrepresentable_rows(cp, include_unverified=True)
            self.assertEqual(sorted((r["district_name_source"], r["district_id"]) for r in padded),
                             [("Tarn Taran ", "41"), ("Tarn Taran ", "42")])
            self.assertEqual(geo.registry_summary(cp)["registry_status"], "INCOMPLETE")


class CliTests(CollectorMixin, unittest.TestCase):
    def run_cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main([args[0], "--config", str(self.ws.config_path), *args[1:]],
                            transport=self.fake, sleep=lambda s: None, today=TODAY,
                            project_config=self.ws.project_cfg)
        return code, buf.getvalue()

    def test_cli_end_to_end_offline(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        code, out = self.run_cli("status")
        self.assertEqual(code, 0)
        self.assertFalse(json.loads(out)["exists"])
        self.assertEqual(self.run_cli("plan", "--pair", PAIR, "--start", "2024-01-01", "--end", "2024-01-31",
                                      "--include-unverified-registry")[0], 0)
        self.assertEqual(self.run_cli("sample", "--max-requests", "99")[0], col_exit("EXIT_REFUSED"))
        code, out = self.run_cli("sample", "--max-requests", "2")
        self.assertEqual(json.loads(out)["run_status"], "BUDGET_EXHAUSTED")
        code, out = self.run_cli("resume")
        self.assertEqual((code, json.loads(out)["run_status"]), (0, "COMPLETED"))
        code, out = self.run_cli("verify")
        self.assertEqual((code, json.loads(out)["status"]), (0, "PASS"))
        code, out = self.run_cli("audit")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["normalisation"]["rows_out_by_mode"], {"telemetric": 25})
        self.assertEqual(self.run_cli("start", "--profile", "collection", "--authorize-m3")[0], col_exit("EXIT_REFUSED"))

    def test_status_is_read_only(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        self.collect()
        p = self.ctx.profile.checkpoint_path
        before = hashlib.sha256(p.read_bytes()).hexdigest()
        with Checkpoint(p):                     # works even while a writer holds the lock
            code, out = self.run_cli("status")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["window_status"], {"VERIFIED_COMPLETE": 1})
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), before)

    def test_second_writer_refused(self):
        self.make()
        self.plan()
        with Checkpoint(self.ctx.profile.checkpoint_path):
            self.assertEqual(self.run_cli("sample")[0], col_exit("EXIT_REFUSED"))


def col_exit(name):
    return getattr(cli, name, getattr(col, name, None))


class NoLegacyCodeTests(unittest.TestCase):
    def test_collector_modules_load_only_from_this_project(self):
        mods = [m for n, m in sys.modules.items() if n.startswith("level1_groundwater") and getattr(m, "__file__", None)]
        self.assertTrue(mods)
        for m in mods:
            Path(m.__file__).resolve().relative_to(PROJECT_ROOT.resolve())

    # ADR-0018: collect_nationwide.py (collection-week runner) may use subprocess for exactly two calls and nothing
    # else: its gated child `m3_collect.py` (one at a time, never a legacy script) and the read-only PowerShell
    # process scan of its single-writer guard. Every other module keeps the original no-subprocess rule.
    SUBPROCESS_ALLOWED = {"collect_nationwide.py": {"child", "other_collectors"}}

    def test_source_has_no_subprocess_or_legacy_execution(self):
        src = PROJECT_ROOT / "level1_groundwater"
        for f in src.rglob("*.py"):
            if "tests" in f.parts:
                continue
            text = f.read_text(encoding="utf-8")
            self.assertNotIn("os.system", text, f)
            self.assertNotIn("runpy", text, f)
            if f.parent == src and f.name in self.SUBPROCESS_ALLOWED:
                self.assert_only_allowed_subprocess_calls(f, text, self.SUBPROCESS_ALLOWED[f.name])
            else:
                self.assertNotIn("subprocess", text, f)

    def assert_only_allowed_subprocess_calls(self, f: Path, text: str, allowed_functions: set[str]):
        import ast
        tree = ast.parse(text)
        calls = {}
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for n in ast.walk(fn):
                if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                        and isinstance(n.func.value, ast.Name) and n.func.value.id == "subprocess"):
                    calls.setdefault(fn.name, []).append(n.func.attr)
        self.assertEqual(calls, {name: ["run"] for name in allowed_functions}, f)
        # the child is always this project's gated operator command, run with the project interpreter
        self.assertIn('cmd = [sys.executable, "-B", str(M3_COLLECT), *args]', text, f)
        self.assertIn('M3_COLLECT = ROOT / "level1_groundwater" / "m3_collect.py"', text, f)
        self.assertIn('subprocess.run(cmd, cwd=ROOT', text, f)
        self.assertIn('subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps]', text, f)
        self.assertEqual(text.count("subprocess.run("), 2, f)
        self.assertNotIn("shell=True", text, f)


if __name__ == "__main__":
    unittest.main()
