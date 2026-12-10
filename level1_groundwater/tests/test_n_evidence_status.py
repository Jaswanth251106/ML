"""N. Shared evidence validation and run status / exit codes (M2 correction, Codex defects 7 and 8).

Defect 7: a receipt pointing at a non-existent attempt passed ``verify``, and a missing receipt
row was found by ``verify`` but not repaired by ``resume``. One validator
(``evidence.window_issues``) now serves verify, resume, the window executor and export.

Defect 8: a run that hit HTTP 404 ended COMPLETED, and a checkpoint with a window IN_PROGRESS
verified PASS. Run status now reflects the work left in scope, and the CLI exit code follows it
(0 completed, 1 error / verification failure / export refused, 3 resumable work remains,
4 failed or blocked work needs an operator).

Every tamper below is applied to an isolated temporary checkpoint and archive under ``logs/``.
"""
from __future__ import annotations

import contextlib
import io
import json
import unittest
from datetime import date

from level1_groundwater import collect_groundwater as cli
from level1_groundwater.src import collector as col
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.transport import RawResponse

from .fakes import FakeClock, data_calls, series
from .helpers import KEY, PAIR, TODAY, CollectorMixin
from .test_l_split_pagination import repeat_page0


class EvidenceMixin(CollectorMixin):
    page_size = 10

    def complete_window(self, n=25):
        self.make({KEY: series(n, date(2024, 1, 3))})
        self.plan()
        self.collect()
        self.wid = self.windows()[0]["window_id"]
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    def sql(self, statement, *params):
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute(statement, params)

    def receipt(self, page):
        with self.cp() as cp:
            return dict(cp.con.execute("SELECT * FROM pages WHERE window_id=? AND page=?", (self.wid, page)).fetchone())

    def file(self, rel):
        return self.ctx.archive().resolve(rel)

    def issues(self):
        v = col.cmd_verify(self.ctx)
        return v["status"], " | ".join(v["issues"])


class SharedValidatorTests(EvidenceMixin, unittest.TestCase):
    TAMPERS = {
        # name: (tamper, expected issue text, found by the structural resume check without --revalidate)
        "missing_attempt": (lambda t: t.sql("DELETE FROM attempts WHERE attempt_uid=?", t.receipt(1)["attempt_uid"]),
                            "ATTEMPT_MISSING", True),
        "receipt_attempt_mismatch": (lambda t: t.sql("UPDATE pages SET attempt_uid=? WHERE window_id=? AND page=1",
                                                     t.receipt(0)["attempt_uid"], t.wid), "ATTEMPT_MISMATCH", True),
        "missing_receipt": (lambda t: t.sql("DELETE FROM pages WHERE window_id=? AND page=1", t.wid),
                            "receipts [0, 2] != 0..2", True),
        "invalid_page_sequence": (lambda t: t.sql("UPDATE pages SET page=7 WHERE window_id=? AND page=2", t.wid),
                                  "receipts [0, 1, 7]", True),
        "wrong_terminal_state": (lambda t: t.sql("UPDATE windows SET status='VERIFIED_EMPTY' WHERE window_id=?", t.wid),
                                 "VERIFIED_EMPTY needs exactly one page-0 no-data receipt", True),
        "corrupted_receipt_count": (lambda t: t.sql("UPDATE pages SET record_count=9 WHERE window_id=? AND page=0",
                                                    t.wid), "RECORD_COUNT", True),
        "missing_body": (lambda t: t.file(t.receipt(1)["body_rel"]).unlink(), "MISSING", False),
        "missing_sidecar": (lambda t: t.file(t.receipt(1)["meta_rel"]).unlink(), "MISSING", False),
        "checksum_mismatch": (lambda t: t.file(t.receipt(2)["body_rel"]).write_bytes(
            t.file(t.receipt(2)["body_rel"]).read_bytes() + b" "), "CHECKSUM_MISMATCH", False),
    }

    def test_verify_detects_every_tamper(self):
        for name, (tamper, expected, _structural) in self.TAMPERS.items():
            with self.subTest(tamper=name):
                self.complete_window()
                self.assertEqual(self.issues()[0], "PASS")
                tamper(self)
                status, text = self.issues()
                self.assertEqual(status, "FAIL")
                self.assertIn(expected, text)

    def test_resume_detects_structural_problems_and_revalidate_detects_the_rest(self):
        for name, (tamper, _expected, structural) in self.TAMPERS.items():
            if name in ("wrong_terminal_state", "invalid_page_sequence", "missing_attempt"):
                continue   # covered by dedicated tests below
            with self.subTest(tamper=name):
                self.complete_window()
                tamper(self)
                out = self.collect(command="resume")
                if not structural:
                    self.assertEqual(out["revalidated"]["broken"], 0)          # plain resume: structural only
                    out = col.cmd_collect(self.ctx, "resume", None, {}, None, False, revalidate=True)
                self.assertEqual(out["revalidated"]["broken"], 1)
                self.assertEqual(self.windows()[0]["status"], "REVIEW_REQUIRED")
                self.assertEqual(out["run_status"], "FAILED_WORK_REMAINS")
                sent = len(data_calls(self.fake))
                if name in ("missing_body", "checksum_mismatch"):
                    # Revision 6 (Codex H2): the damaged file is an HTTP 200 body whose advertised totals can no
                    # longer be read. Re-fetching cannot be certified against an unknown requirement, so the
                    # window stays REVIEW_REQUIRED, no request is sent, verify stays honest and nothing is
                    # exported. (Before Revision 6 this branch re-fetched and expected VERIFIED_COMPLETE.)
                    self.collect(command="resume", requeue=True)
                    w = self.windows()[0]
                    self.assertEqual((w["status"], w["last_error_category"]),
                                     ("REVIEW_REQUIRED", "ADVERTISED_EVIDENCE_UNVERIFIABLE"))
                    self.assertEqual(len(data_calls(self.fake)) - sent, 0)
                    v = col.cmd_verify(self.ctx)
                    self.assertEqual(v["window_status"], {"REVIEW_REQUIRED": 1})
                    self.assertEqual(len(v["acknowledged_evidence_losses"]), 1)
                    self.assertEqual(col.cmd_audit(self.ctx)["normalisation"]["records_in"], 0)
                    continue
                # repair: only the affected page(s) are fetched again; the window verifies again
                self.collect(command="resume", requeue=True)
                self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
                self.assertLess(len(data_calls(self.fake)) - sent, 3)
                v = col.cmd_verify(self.ctx)
                self.assertEqual(v["status"], "PASS", v["issues"])
                if name in ("missing_body", "missing_sidecar", "checksum_mismatch"):
                    # the damaged original stays visible as an acknowledged, permanent loss
                    self.assertEqual(len(v["acknowledged_evidence_losses"]), 1)
                    self.assertTrue(any("acknowledged loss" in x for x in v["warnings"]))

    def test_damaged_file_is_not_acknowledged_while_a_receipt_relies_on_it(self):
        self.complete_window()
        self.file(self.receipt(1)["body_rel"]).unlink()
        v = col.cmd_verify(self.ctx)
        self.assertEqual((v["status"], v["acknowledged_evidence_losses"]), ("FAIL", []))

    def test_missing_ledger_row_is_rebuilt_from_the_archive(self):
        self.complete_window()
        used = col.cmd_verify(self.ctx)["requests_used"]
        self.TAMPERS["missing_attempt"][0](self)
        self.assertIn("ATTEMPT_MISSING", self.issues()[1])
        out = self.collect(command="resume")
        self.assertEqual(out["recovery"]["ledger"]["unrecorded_sidecars"], 1)   # charged again, from its sidecar
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        v = col.cmd_verify(self.ctx)
        self.assertEqual((v["status"], v["requests_used"]), ("PASS", used))

    def test_invalid_states_need_an_operator(self):
        for name in ("wrong_terminal_state", "invalid_page_sequence"):
            with self.subTest(tamper=name):
                self.complete_window()
                self.TAMPERS[name][0](self)
                out = self.collect(command="resume")
                self.assertEqual(self.windows()[0]["status"], "REVIEW_REQUIRED")
                self.assertEqual(out["run_status"], "FAILED_WORK_REMAINS")

    def test_window_in_progress_never_verifies(self):
        self.complete_window()
        self.sql("UPDATE windows SET status='IN_PROGRESS' WHERE window_id=?", self.wid)
        status, text = self.issues()
        self.assertEqual(status, "FAIL")
        self.assertIn("IN_PROGRESS", text)

    def test_unfinalised_reservation_fails_verification(self):
        self.complete_window()
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp:
            cp.reserve_attempt(None, attempt_uid="dangling", run_id=None, source_id="s", kind="data", window_id=self.wid,
                               page=3, method="POST", url="https://indiawris.gov.in/x", query_json="{}", json_body=None,
                               requested_utc="2026-12-02T10:00:00.000000Z", parser_version="p")
        status, text = self.issues()
        self.assertEqual(status, "FAIL")
        self.assertIn("dangling", text)

    def test_export_refused_from_failing_evidence(self):
        self.complete_window()
        self.file(self.receipt(1)["body_rel"]).unlink()
        out = col.cmd_audit(self.ctx)
        self.assertEqual(out["status"], "FAIL")
        self.assertTrue(out["export"].startswith("REFUSED"))
        processed = self.ctx.profile.processed_dir
        self.assertFalse(processed.exists() and any(processed.iterdir()))


class RunStatusTests(CollectorMixin, unittest.TestCase):
    page_size = 10

    def run_cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main([args[0], "--config", str(self.ws.config_path), *args[1:]], transport=self.fake,
                            sleep=lambda s: None, today=TODAY, project_config=self.ws.project_cfg)
        return code, json.loads(buf.getvalue())

    def plan_cli(self, pair=PAIR, start="2024-01-01", end="2024-01-31"):
        self.assertEqual(self.run_cli("plan", "--pair", pair, "--start", start, "--end", end,
                                      "--include-unverified-registry")[0], 0)

    def test_full_plan_completes_with_exit_0(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan_cli(end="2024-02-29")
        code, out = self.run_cli("sample")
        self.assertEqual((code, out["run_status"]), (0, "COMPLETED"))
        self.assertEqual(self.run_cli("verify")[0], 0)
        self.assertEqual(self.run_cli("audit")[0], 0)

    def test_plan_with_empty_windows_completes(self):
        self.make({})
        self.plan_cli()
        code, out = self.run_cli("sample")
        self.assertEqual((code, out["run_status"], out["outcome"]), (0, "COMPLETED", {"VERIFIED_EMPTY": 1}))

    def test_http_404_is_not_completed(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan_cli()
        self.fake.push(RawResponse(404, [], b"not found", 3))
        code, out = self.run_cli("sample")
        self.assertEqual((code, out["run_status"]), (col.EXIT_REVIEW, "FAILED_WORK_REMAINS"))
        self.assertEqual(out["outcome"], {"FAILED": 1})

    def test_http_429_is_deferred_with_exit_3(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan_cli()
        self.fake.push(RawResponse(429, [("Retry-After", "600")], b"", 3))
        code, out = self.run_cli("sample")
        self.assertEqual((code, out["run_status"]), (col.EXIT_STOPPED, "DEFERRED_RETRY_AFTER"))

    def test_failed_page_after_data_is_not_completed(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan_cli()
        self.fake.push(None, RawResponse(400, [], b"bad request", 3))
        code, out = self.run_cli("sample")
        self.assertEqual((code, out["run_status"]), (col.EXIT_REVIEW, "FAILED_WORK_REMAINS"))

    def test_incomplete_split_leaves_pending_work(self):
        self.make({KEY: series(25, date(2024, 1, 3), per_day=1)})
        self.plan_cli()
        self.fake.push(None, repeat_page0(self.fake))
        code, out = self.run_cli("sample", "--limit-windows", "1")
        self.assertEqual((code, out["run_status"]), (col.EXIT_STOPPED, "PENDING_WORK_REMAINS"))
        self.assertIn("SPLIT", out["outcome"])
        self.assertIn("PENDING", out["outcome"])
        code, out = self.run_cli("resume")
        self.assertEqual((code, out["run_status"]), (0, "COMPLETED"))

    def test_window_filter_scope_includes_split_children(self):
        self.make({KEY: series(25, date(2024, 1, 3), per_day=1)})
        self.plan()
        wid = self.windows()[0]["window_id"]
        self.fake.push(None, repeat_page0(self.fake))
        out = col.cmd_collect(self.ctx, "sample", None, {"window_ids": [wid]}, 1, False)
        self.assertEqual(out["run_status"], "PENDING_WORK_REMAINS")    # children of the selected window still pending
        out = col.cmd_collect(self.ctx, "resume", None, {"window_ids": [wid]}, None, False)
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertTrue(all(w["status"] in ("SPLIT", "VERIFIED_COMPLETE", "VERIFIED_EMPTY") for w in self.windows()))

    def test_interrupted_run(self):
        clock = FakeClock()
        self.make({KEY: series(25, date(2024, 1, 3))}, clock=clock)
        self.plan()

        def die(_req):
            raise KeyboardInterrupt
        self.fake.push(None, die)
        out = self.collect()
        self.assertEqual(out["run_status"], "INTERRUPTED")
        self.assertEqual(col.RUN_EXIT["INTERRUPTED"], col.EXIT_STOPPED)

    def test_broken_receipt_fails_verify_and_audit_with_exit_1(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan_cli()
        self.run_cli("sample")
        with self.cp() as cp:
            rel = cp.con.execute("SELECT body_rel FROM pages WHERE page=1").fetchone()[0]
        self.ctx.archive().resolve(rel).write_bytes(b"{}")
        code, out = self.run_cli("verify")
        self.assertEqual((code, out["status"]), (col.EXIT_ERROR, "FAIL"))
        code, out = self.run_cli("audit")
        self.assertEqual((code, out["status"]), (col.EXIT_ERROR, "FAIL"))
        self.assertTrue(out["export"].startswith("REFUSED"))

    def test_every_run_status_has_an_exit_code(self):
        statuses = ["COMPLETED", "PENDING_WORK_REMAINS", "FAILED_WORK_REMAINS", "BUDGET_EXHAUSTED",
                    "DEFERRED_RETRY_AFTER", "CIRCUIT_OPEN", "INTERRUPTED", "STOPPED_BLOCKED", "BLOCKED_OPERATOR_REVIEW",
                    "FATAL_LOCAL_ERROR", "ERROR", "FAILED"]
        self.assertEqual(sorted(col.RUN_EXIT), sorted(statuses))
        self.assertEqual([s for s in statuses if col.RUN_EXIT[s] == col.EXIT_OK], ["COMPLETED"])


if __name__ == "__main__":
    unittest.main()
