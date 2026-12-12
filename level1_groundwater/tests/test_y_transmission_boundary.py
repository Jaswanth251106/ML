"""Group Y: the common transmission boundary (ADR-0015). Offline.

The pre-live check (docs/milestone_reports/M3_prelive_safety_check_20261203T152035.md, H1) showed that an edited
configuration let the legacy ``sample`` profile send budgeted India-WRIS requests without an M3 authorization.
These tests drive the command-line entry points with their *own* HTTPS transport (``transport=None`` /
``transport_factory=None``). Only ``urllib.request.OpenerDirector.open`` is replaced by an in-process fake that
counts transmissions, and real socket connections raise. Nothing leaves the machine; the real sample checkpoint
is only read (verify, status), and the data tree is hash-checked around the module.
"""
from __future__ import annotations

import ast
import contextlib
import email.message
import hashlib
import io
import json
import shutil
import socket
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from unittest import mock

from level1_groundwater import collect_groundwater as cg
from level1_groundwater import m3_collect as mc
from level1_groundwater.src import collector as col
from level1_groundwater.src import m3_gate as gate
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.config import PROJECT_ROOT
from level1_groundwater.src.transport import RawResponse, Request, TransmissionNotAuthorized, urllib_transport

from .fakes import FakeWris
from .m3_support import DataTreeGuard, integration_enabled, live_send_decision
from .test_x_m3_full_pipeline import XCase

GUARD = DataTreeGuard()
SAMPLE_CP = PROJECT_ROOT / "data/checkpoints/groundwater_m2_sample.sqlite"
BUSY = RawResponse(503, [("Content-Type", "application/json")], b'{"message":"busy"}', 3)
DATA_URL = "https://indiawris.gov.in/Dataset/Ground%20Water%20Level?page=0"
STATES_URL = "https://indiawris.gov.in/masterState/StateList"


def setUpModule():
    GUARD.start()


def tearDownModule():
    GUARD.check()


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class NetworkLayer:
    """Replaces OpenerDirector.open: answers from a FakeWris and records every transmission."""

    def __init__(self, fake, interrupt_at: int | None = None):
        self.fake, self.calls, self.interrupt_at = fake, [], interrupt_at

    def open(self, opener, r, timeout=None):
        self.calls.append(r.full_url)
        if self.interrupt_at is not None and len(self.calls) == self.interrupt_at:
            raise KeyboardInterrupt
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.full_url).query))
        body = json.loads(r.data) if r.data else None
        raw = self.fake(Request(r.get_method(), r.full_url, q, body, dict(r.header_items()), timeout or 60))
        hdrs = email.message.Message()
        for k, v in raw.headers:
            hdrs[k] = v
        if raw.http_status and raw.http_status >= 400:
            raise urllib.error.HTTPError(r.full_url, raw.http_status, "fake", hdrs, io.BytesIO(raw.body or b""))
        resp = mock.MagicMock()
        resp.__enter__.return_value = resp
        resp.read.return_value, resp.status, resp.headers = raw.body or b"", raw.http_status, hdrs
        resp.geturl.return_value = r.full_url
        return resp

    @contextlib.contextmanager
    def active(self):
        def no_socket(*a, **k):
            raise AssertionError("a real socket connection was attempted")
        with mock.patch("urllib.request.OpenerDirector.open", new=lambda o, r, timeout=None: self.open(o, r, timeout)), \
                mock.patch.object(socket, "create_connection", no_socket), \
                mock.patch.object(socket.socket, "connect", no_socket):
            yield self


class Base(XCase):
    """XCase with the integration flag patched ON: the legacy refusals must hold even after it is enabled."""

    def setUp(self):
        super().setUp()
        self.net = NetworkLayer(self.fake)

    def alt_config(self, name="alt", **edits) -> Path:
        raw = json.loads(self.ws.config_path.read_text(encoding="utf-8"))
        for dotted, value in edits.items():
            node = raw
            *path, last = dotted.split("__")
            for k in path:
                node = node[k]
            node[last] = value
        p = self.ws.dir / f"{name}.json"
        p.write_text(json.dumps(raw), encoding="utf-8")
        return p

    def legacy(self, argv, config=None):
        """collect_groundwater.py with its own transport (none injected), output captured."""
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), self.net.active():
            code = cg.main(argv + ["--config", str(config or self.ws.config_path)], transport=None,
                           sleep=self.clock.sleep, today=date(2026, 12, 3), project_config=self.ws.project_cfg)
        return code, buf.getvalue()

    def sample_copy(self, config=None) -> Path:
        cfg = json.loads(Path(config or self.ws.config_path).read_text(encoding="utf-8"))
        dst = PROJECT_ROOT / cfg["profiles"]["sample"]["checkpoint_path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SAMPLE_CP, dst)                 # a byte copy; the original is never opened for writing
        return dst

    def tagged(self, tag, checkpoint=None) -> int:
        cp_path = checkpoint or self.cp
        if not Path(cp_path).exists():
            return 0
        with Checkpoint(cp_path, readonly=True) as cp:
            return cp.con.execute("SELECT COUNT(*) FROM attempts a JOIN runs r ON a.run_id=r.run_id "
                                  "WHERE r.command=?", (tag,)).fetchone()[0]


ROUTES = (["sample"], ["sample", "--max-requests", "3"], ["start"], ["start", "--max-requests", "3"],
          ["resume"], ["resume", "--requeue-failed"], ["resume", "--revalidate"], ["resume", "--clear-retry-block"],
          ["start", "--window-ids", "x"], ["start", "--authorize-m3"], ["resume", "--authorize-m3"],
          ["discover"], ["discover", "--max-requests", "3"], ["discover", "--states", "Alpha"],
          ["discover", "--include-openapi"], ["discover", "--authorize-m3"])


# ============================================================================ A, C, E, F: legacy profiles
class LegacyProfileTests(Base):
    def test_a_original_bypass_edited_sample_config_sends_nothing(self):
        other = (self.ws.dir / "other" / "cp.sqlite").relative_to(PROJECT_ROOT).as_posix()
        alt = self.alt_config(profiles__sample__request_budget=1000, profiles__sample__checkpoint_path=other)
        code, text = self.legacy(["discover", "--max-requests", "3"], alt)
        self.assertEqual(code, col.EXIT_REFUSED, text)
        self.assertIn("LEGACY_ACQUISITION_DISABLED", text)
        self.assertEqual(self.net.calls, [])
        self.assertFalse((PROJECT_ROOT / other).exists(), "refused before the checkpoint was created")

    def test_c_e_every_legacy_acquisition_route_is_refused_before_the_checkpoint_is_opened(self):
        for budget in (30, 1000):
            alt = self.alt_config(f"b{budget}", profiles__sample__request_budget=budget)
            cp = self.sample_copy(alt)
            before = sha(cp)
            for argv in ROUTES:
                with self.subTest(budget=budget, argv=argv):
                    code, text = self.legacy(list(argv), alt)
                    self.assertEqual(code, col.EXIT_REFUSED, text)
                    self.assertIn("LEGACY_ACQUISITION_DISABLED", text)
                    self.assertEqual(self.net.calls, [])
                    self.assertEqual(sha(cp), before, "the sample checkpoint copy was written")

    def test_c_explicit_profile_flag_and_fresh_checkpoint(self):
        for argv in (["start", "--profile", "sample", "--max-requests", "2"], ["discover", "--profile", "sample"]):
            with self.subTest(argv):
                code, text = self.legacy(argv, self.alt_config(profiles__sample__request_budget=500))
                self.assertEqual(code, col.EXIT_REFUSED, text)
        self.assertEqual(self.net.calls, [])
        self.assertFalse(Path(self.ws.cfg.profile("sample").checkpoint_path).exists())

    def test_d_collection_profile_with_m3_in_progress_sends_nothing(self):
        self.ws.set_m3("IN PROGRESS")
        for argv in (["start", "--profile", "collection", "--authorize-m3", "--max-requests", "5"],
                     ["resume", "--profile", "collection", "--authorize-m3", "--requeue-failed"],
                     ["start", "--profile", "collection", "--authorize-m3", "--window-ids", "x"],
                     ["discover", "--profile", "collection", "--authorize-m3", "--max-requests", "5"]):
            with self.subTest(argv):
                code, text = self.legacy(argv)
                self.assertEqual(code, col.EXIT_REFUSED, text)
        self.assertEqual(self.net.calls, [])

    def test_f_configuration_substitution(self):
        cases = {
            "renamed_m3_flag": dict(profiles__sample__requires_m3_authorization=True,
                                    profiles__sample__request_budget=1000),
            "other_endpoint": dict(source__data_endpoint="/Other/Endpoint", profiles__sample__request_budget=1000),
            "other_master_paths": dict(source__master_endpoints={"states": "/x", "districts": "/y", "agencies": "/z"},
                                       profiles__sample__request_budget=1000),
            "other_host": dict(source__base_url="https://evil.example", source__allowed_hosts=["evil.example"],
                               profiles__sample__request_budget=1000),
            "other_dates": dict(collection__start_date="2001-01-01", profiles__sample__request_budget=1000),
            "other_logs": dict(log_dir=(self.ws.dir / "l2").relative_to(PROJECT_ROOT).as_posix(),
                               profiles__sample__request_budget=1000),
        }
        for name, edits in cases.items():
            alt = self.alt_config(name, **edits)   # every edited key exists in the configuration
            for argv in (["discover", "--max-requests", "3"], ["start", "--max-requests", "3"]):
                with self.subTest(name=name, argv=argv):
                    code, text = self.legacy(argv, alt)
                    self.assertIn(code, (col.EXIT_REFUSED, col.EXIT_ERROR), text)
                    self.assertEqual(self.net.calls, [])


# ============================================================================ B: the original sample, offline
class OriginalSampleTests(Base):
    def test_b_read_only_commands_on_the_real_sample_need_no_authorization_and_send_nothing(self):
        before = sha(SAMPLE_CP)
        for argv in (["verify", "--profile", "sample"], ["status", "--profile", "sample"]):
            with self.subTest(argv):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), self.net.active():
                    code = cg.main(argv, transport=None)          # the production configuration
                self.assertEqual(code, col.EXIT_OK, buf.getvalue()[-2000:])
        out = json.loads(buf.getvalue()) if buf.getvalue().strip().startswith("{") else {}
        self.assertEqual(self.net.calls, [])
        self.assertEqual(sha(SAMPLE_CP), before)
        self.assertEqual(before, "ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7")
        self.assertTrue(out == {} or out.get("requests_used", 30) == 30, out)

    def test_b_dry_run_on_a_sample_copy_still_works(self):
        cp = self.sample_copy()
        before = sha(cp)
        code, text = self.legacy(["start", "--dry-run"])
        self.assertEqual(code, col.EXIT_OK, text)
        self.assertEqual(json.loads(text)["requests_used"], 30)
        self.assertEqual((self.net.calls, sha(cp)), ([], before))


# ============================================================================ G, H, I: the boundary itself
class TransportBoundaryTests(unittest.TestCase):
    def send_with(self, decision, url=DATA_URL, hosts=("indiawris.gov.in",), handler=None, n=1, flag=True):
        net = NetworkLayer(FakeWris())
        send = urllib_transport(list(hosts), https_handler=handler, authorization=decision)
        errors = []
        with contextlib.ExitStack() as st:
            # 2026-12-03: the production flag is True (M3 Phase A); flag=False still tests the closed flag, so the
            # flag is patched to the requested value in both cases
            st.enter_context(integration_enabled() if flag else mock.patch.object(gate, "M2_GATE_INTEGRATION", False))
            st.enter_context(net.active())
            for _ in range(n):
                try:
                    send(Request("POST", url, timeout=5))
                except TransmissionNotAuthorized as exc:
                    errors.append(str(exc))
        return net.calls, errors

    def test_i_valid_decision_sends(self):
        calls, errors = self.send_with(live_send_decision("D", 2))
        self.assertEqual((len(calls), errors), (1, []))
        calls, errors = self.send_with(live_send_decision("A", 2), url=STATES_URL)
        self.assertEqual((len(calls), errors), (1, []))

    def test_i_no_flag_no_decision_or_a_forged_object_never_sends(self):
        for decision, flag, frag in ((live_send_decision("D"), False, "BLOCKED_BY_M2_INTEGRATION"),
                                     (None, True, "none was supplied"),
                                     ({"allowed": True, "phase": "D"}, True, "got dict"),
                                     (live_send_decision("D").as_dict(), True, "got dict")):
            with self.subTest(frag=frag):
                calls, errors = self.send_with(decision, flag=flag)
                self.assertEqual(calls, [])
                self.assertIn(frag, errors[0])

    def test_i_wrong_phase_endpoint_host_scope_tag_or_budget_is_refused(self):
        import dataclasses
        d = live_send_decision("D", 3)
        cases = {
            "phase A decision, data endpoint": (live_send_decision("A"), DATA_URL),
            "phase B decision, state list": (live_send_decision("B"), STATES_URL),
            "phase D decision, state list": (d, STATES_URL),
            "not allowed": (dataclasses.replace(d, allowed=False), DATA_URL),
            "scope hash mismatch": (dataclasses.replace(d, authorized_window_ids=("other",)), DATA_URL),
            "run tag of another authorization": (dataclasses.replace(d, run_tag="m3-D:OTHER"), DATA_URL),
            "zero budget": (dataclasses.replace(d, max_sendable=0), DATA_URL),
            "phase outside A-D": (dataclasses.replace(d, phase="S", run_tag="m3-S:M3-T-LIVE"), DATA_URL),
        }
        for name, (decision, url) in cases.items():
            with self.subTest(name):
                calls, errors = self.send_with(decision, url=url)
                self.assertEqual(calls, [])
                self.assertTrue(errors)
        calls, errors = self.send_with(d, url="https://evil.example/Dataset/Ground%20Water%20Level",
                                       hosts=("indiawris.gov.in", "evil.example"))
        self.assertEqual(calls, [])
        self.assertIn("pinned India-WRIS source host", errors[0])

    def test_g_the_transport_never_exceeds_the_decision_ceiling(self):
        calls, errors = self.send_with(live_send_decision("D", 3), n=6)
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(errors), 3)
        self.assertIn("invocation ceiling", errors[0])

    def test_i_a_real_https_handler_is_live_and_needs_authorization(self):
        class NotAStub(urllib.request.HTTPSHandler):
            pass
        for handler in (urllib.request.HTTPSHandler(), NotAStub(), urllib.request.HTTPHandler()):
            with self.subTest(type(handler).__name__):
                calls, errors = self.send_with(None, handler=handler)
                self.assertEqual(calls, [])
                self.assertTrue(errors)


# ============================================================================ G, H, L: the authorized path, live transport
class AuthorizedLivePathTests(Base):
    """m3_collect with the production transport factory (urllib) under a test register and the patched flag."""

    def test_l_phase_a_runs_through_the_real_transport_within_limits_and_reconciles(self):
        self.save(self.record_a(cap=10, per_run=2))
        with self.net.active():
            code, out = self.discover(max_requests=2, transport_factory=None)
        self.assertEqual(len(self.net.calls), 2, out)
        self.assertEqual(self.tagged("m3-A:M3-A-T"), 2)
        with self.net.active():
            code, out = self.discover(max_requests=2, transport_factory=None)
        self.assertEqual((code, out["outcome"]["outcome"]), (mc.EXIT_OK, "PHASE_COMPLETE"), out)
        self.assertEqual(len(self.net.calls), 3)                 # 1 state list + 2 district lists, none repeated
        self.assertEqual(self.tagged("m3-A:M3-A-T"), 3)
        q = self.report_json(out)["requests"]                    # the report reconciles with the ledger
        self.assertEqual((q["used_before_invocation"], q["sent_this_invocation"], q["checkpoint_total_after"]),
                         (2, 1, 3), q)
        self.assertEqual(len(self.fake.calls), 3)

    def test_g_h_retries_are_charged_and_the_cap_stops_transmission(self):
        self.save(self.record_a(cap=4, per_run=4))
        self.fake.push(*([BUSY] * 20))
        for _ in range(6):
            with self.net.active():
                code, out = self.discover(max_requests=max(1, 4 - self.tagged("m3-A:M3-A-T")), transport_factory=None)
            self.assertEqual(len(self.net.calls), self.tagged("m3-A:M3-A-T"), "every transmission is charged")
            self.assertLessEqual(len(self.net.calls), 4)
            self.clock.advance(100000)
        self.assertEqual(len(self.net.calls), 4)
        self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertIn("budget insufficient", " ".join(out["reasons"]))

    def test_l_interruption_is_charged_and_resume_repeats_nothing(self):
        self.save(self.record_a(cap=10, per_run=10))
        self.net.interrupt_at = 2
        with self.net.active():
            code, out = self.discover(max_requests=10, transport_factory=None)
        self.assertEqual(code, mc.EXIT_INTERRUPTED, out)
        self.net.interrupt_at = None
        self.clock.advance(1000)
        with self.net.active():
            code, out = self.discover(max_requests=8, transport_factory=None)
        self.assertEqual(out["outcome"]["outcome"], "PHASE_COMPLETE", out)
        self.assertEqual(len(self.net.calls), self.tagged("m3-A:M3-A-T"))      # the interrupted send is charged
        self.assertEqual(self.net.calls.count(STATES_URL), 1)

    def test_l_phase_d_collects_through_the_real_transport_and_stays_in_scope(self):
        self.discovery_done()                                   # phases A and B through the injected fake
        self.record_data("M3-D-T", "D", self.spec(), cap=30)
        self.plan("M3-D-T")
        with self.net.active():
            code, out = self.collect("D", "M3-D-T", 30, transport_factory=None)
        self.assertTrue(self.net.calls, out)
        self.assertTrue(all("Ground%20Water%20Level" in u for u in self.net.calls))
        self.assertEqual(len(self.net.calls), self.tagged("m3-D:M3-D-T"))
        authorized = {(c.query["stateName"], c.query["startdate"]) for c in self.fake.calls
                      if "Ground%20Water%20Level" in c.url}
        self.assertTrue(authorized)
        self.assertEqual(code, mc.EXIT_OK, out)
        self.assertEqual(set(out["window_outcomes"] if "window_outcomes" in out else {}) - {"VERIFIED_COMPLETE",
                         "VERIFIED_EMPTY", "SPLIT"}, set(), out.get("window_outcomes"))

    def test_i_a_discovery_authorization_cannot_send_data_requests(self):
        self.discovery_done()
        self.record_data("M3-D-T", "D", self.spec())
        self.plan("M3-D-T")
        with self.net.active():
            code, out = self.collect("D", "M3-A-T", 5, transport_factory=None)
        self.assertEqual(code, mc.EXIT_REFUSED, out)
        self.assertEqual(self.net.calls, [])


# ============================================================================ J: every route to the network
SKIP_DIRS = {".venv", ".venv_geo", ".venv_ml", ".venv_graphify", ".python313", "logs", "data", "__pycache__", ".git",
             "tests"}  # .venv_graphify: third-party tool env, exempt like .venv_ml (operator ruling 2026-12-12)
# ADR-0018: the clients of the other sources, each built and gated under its own milestone (M4 rainfall, M5 ET,
# ADR-0016 NWDP bulk, M6 labels, M7 geography). Pinned by path AND by the exact network modules they import, so any
# new network import anywhere in the project, or a new library in one of these files, still fails group Y.
# None of them may build the groundwater transport (test_j_every_live_transport_is_built_with_an_authorization).
APPROVED_OTHER_SOURCE_CLIENTS = {
    "level2_rainfall/src/rainfall_client.py": {"http.client", "ssl", "socket"},
    "level3_evapotranspiration/src/et_client.py": {"http.client", "ssl", "socket"},
    "level4_geography/src/official_boundary_sources.py": {"urllib.request", "ssl"},
    "level4_labels/nationwide/download.py": {"urllib.request"},
    "level4_labels/src/official_sources.py": {"urllib.request"},
    "level_nwdp_bulk/download.py": {"http.client", "urllib.request", "ssl"},
    # Level 7B operator approval 2026-12-11: IMD 0.25 deg gridded daily rainfall only (docs/handoffs/LEVEL7B_MORE_DATA.md);
    # allowlisted here by operator decision 2026-12-12.
    "level7b_more_data/imd_download.py": {"urllib.request"},
    # Level 7C operator approval (as stated by the operator 2026-12-12): ESA WorldCover and WorldPop static layers,
    # plan config/level7c_static_layers_plan.json (docs/handoffs/LEVEL7C_FEATURES_V2.md section 3); allowlisted 2026-12-12.
    "level7c_features/static_download.py": {"urllib.request"},
}
NETWORK_MODULES = {"urllib.request", "http.client", "socket", "ssl", "requests", "httpx", "urllib3", "aiohttp",
                   "http", "ftplib", "smtplib", "asyncio"}


def project_sources():
    for p in sorted(PROJECT_ROOT.rglob("*.py")):
        if not SKIP_DIRS & set(p.relative_to(PROJECT_ROOT).parts):
            yield p


class StaticBoundaryTests(unittest.TestCase):
    def test_j_only_the_transport_module_imports_a_network_library(self):
        found = {}
        for p in project_sources():
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for n in ast.walk(tree):
                names = ([a.name for a in n.names] if isinstance(n, ast.Import)
                         else [n.module or ""] if isinstance(n, ast.ImportFrom) else [])
                for name in names:
                    if name in NETWORK_MODULES or name.split(".")[0] in {"requests", "httpx", "urllib3", "aiohttp"}:
                        found.setdefault(p.relative_to(PROJECT_ROOT).as_posix(), set()).add(name)
        others = {k: v for k, v in found.items() if k != "level1_groundwater/src/transport.py"}
        self.assertIn("level1_groundwater/src/transport.py", found)
        self.assertEqual(others, APPROVED_OTHER_SOURCE_CLIENTS, "a network import outside the reviewed clients")
        self.assertFalse([k for k in others if k.startswith("level1_groundwater/")],
                         "inside the groundwater package only the transport module may import a network library")

    def test_j_every_live_transport_is_built_with_an_authorization(self):
        calls = []
        for p in project_sources():
            for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) == "urllib_transport":
                    calls.append((p.relative_to(PROJECT_ROOT).as_posix(), [k.arg for k in n.keywords]))
        self.assertEqual(sorted(c[0] for c in calls),
                         ["level1_groundwater/m3_collect.py", "level1_groundwater/src/collector.py"], calls)
        for where, kws in calls:
            self.assertIn("authorization", kws, where)

    def test_j_the_check_precedes_the_send_and_clients_are_built_in_two_places(self):
        import inspect
        from level1_groundwater.src import transport
        src = inspect.getsource(transport.urllib_transport)
        self.assertLess(src.index("transmission_problems("), src.index("opener.open("))
        self.assertLess(src.index("raise TransmissionNotAuthorized"), src.index("opener.open("))
        builders = sorted({p.relative_to(PROJECT_ROOT).as_posix() for p in project_sources()
                           for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
                           if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "WrisClient"})
        self.assertEqual(builders, ["level1_groundwater/src/collector.py", "level1_groundwater/src/m3_discovery.py"])

    def test_j_the_production_flag_and_register_are_the_recorded_phase_a_state(self):
        # 2026-12-03: the user enabled live execution for M3 Phase A only (was: flag False, no register). The
        # open state is accepted only as exactly the recorded M3-A-0001 activation of the reviewed rev2 draft.
        from level1_groundwater.tests.test_w_m3_integration import assert_recorded_phase_a_authorization
        assert_recorded_phase_a_authorization(self)


if __name__ == "__main__":
    unittest.main()
