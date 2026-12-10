"""Test group E: resume after budget stop, interruption, restart; no duplicates; failure history kept."""
import csv
import unittest
from datetime import date

from level1_groundwater.src import collector as col
from level1_groundwater.src.transport import RawResponse

from .fakes import FakeClock, data_calls, series
from .helpers import KEY, CollectorMixin


def pages(fake, since=0):
    return [(c.query["startdate"], int(c.query["page"])) for c in data_calls(fake)[since:]]


def csv_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class ResumeTests(CollectorMixin, unittest.TestCase):
    def test_budget_stop_mid_window_then_resume_skips_received_pages(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan()
        out = self.collect(max_requests=2)
        self.assertEqual(out["run_status"], "BUDGET_EXHAUSTED")
        w = self.windows()[0]
        self.assertEqual(w["status"], "PARTIAL")
        n = len(data_calls(self.fake))
        out = self.collect(command="resume")
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertEqual(pages(self.fake, n), [("2024-01-01", 2)])
        w = self.windows()[0]
        self.assertEqual((w["status"], w["page_count"], w["record_count"]), ("VERIFIED_COMPLETE", 3, 25))

    def test_profile_budget_is_cumulative_across_invocations(self):
        self.make({KEY: series(25, date(2024, 1, 3))}, budget=2)
        self.plan()
        self.collect()
        out = self.collect(command="resume")
        self.assertEqual(out["run_status"], "BUDGET_EXHAUSTED")
        self.assertEqual(out["requests_this_invocation"], 0)
        self.assertEqual(len(data_calls(self.fake)), 2)
        self.assertEqual(col.cmd_verify(self.ctx)["requests_used"], 2)

    def test_keyboard_interrupt_leaves_resumable_state(self):
        """M2 correction (Codex defects 1 and 2): Ctrl+C arrives while page 1 is being transmitted.
        Page 1 was reserved first, so the attempt stays charged and is marked UNCERTAIN on resume (it may
        have reached the server). Before the correction, resume re-sent page 1 at once; now it waits for
        ``uncertain_attempt_cooldown_sec`` and then continues from page 1."""
        clock = FakeClock()
        self.make({KEY: series(25, date(2024, 1, 3))}, clock=clock)

        def interrupt(_req):
            raise KeyboardInterrupt

        self.fake.push(None, interrupt)       # page 0 normal, then the operator presses Ctrl+C
        self.plan()
        out = self.collect()
        self.assertEqual(out["run_status"], "INTERRUPTED")
        self.assertEqual(self.windows()[0]["status"], "PARTIAL")
        self.assertNotIn("IN_PROGRESS", out["window_status"])
        n = len(data_calls(self.fake))
        out = self.collect(command="resume")
        self.assertEqual((out["run_status"], out["recovery"]["ledger"]["uncertain"]), ("DEFERRED_RETRY_AFTER", 1))
        self.assertEqual(len(data_calls(self.fake)), n)                 # nothing re-sent during the cooldown
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 2)                     # the uncertain attempt stays charged
        clock.advance(self.ctx.cfg.network["uncertain_attempt_cooldown_sec"] + 1)
        self.collect(command="resume")
        self.assertEqual(pages(self.fake, n), [("2024-01-01", 1), ("2024-01-01", 2)])
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    def test_crashed_run_is_closed_and_recovered_on_restart(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan()
        self.collect(max_requests=1)
        # simulate a hard crash: the process died with the run open and the window IN_PROGRESS
        from level1_groundwater.src.checkpoint import Checkpoint
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp:
            wid = self.windows()[0]["window_id"]
            with cp.tx() as c:
                cp.set_status(c, wid, "IN_PROGRESS", "simulated crash", None)
                c.execute("UPDATE runs SET status='RUNNING', ended_utc=NULL WHERE run_id=(SELECT MAX(run_id) FROM runs)")
        out = self.collect(command="resume")
        self.assertEqual(out["interrupted_runs_closed"], 1)
        self.assertEqual(out["recovered"], {"to_partial": 1, "to_pending": 0})
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    def test_no_duplicate_observations_after_resume(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan(end="2024-02-29")
        self.collect(max_requests=2)
        self.collect(command="resume", max_requests=1)
        self.collect(command="resume")
        res = col.cmd_audit(self.ctx)
        self.assertEqual(res["verify"]["status"], "PASS", res["verify"]["issues"])
        rows = csv_rows(self.ctx.profile.processed_dir / "observations_telemetric.csv")
        self.assertEqual(len(rows), 25)
        self.assertEqual(len({r["obs_key"] for r in rows}), 25)
        self.assertEqual(res["normalisation"]["exact_duplicates_dropped"], 0)

    def test_failure_history_preserved_and_requeue(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.fake.push(RawResponse(400, [], b"Bad Request", 3))
        self.plan()
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("FAILED", "HTTP_PERMANENT"))
        # a FAILED window is not retried by a plain resume
        n = len(data_calls(self.fake))
        self.collect(command="resume")
        self.assertEqual(len(data_calls(self.fake)), n)
        out = self.collect(command="resume", requeue=True)
        self.assertEqual(out["requeued"], 1)
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        with self.cp() as cp:
            hist = [r[0] for r in cp.con.execute("SELECT to_status FROM status_history ORDER BY history_id")]
            att = [r[0] for r in cp.con.execute("SELECT http_status FROM attempts ORDER BY attempt_id")]
            errs = cp.con.execute("SELECT COUNT(*) FROM errors").fetchone()[0]
        self.assertEqual(hist, ["PENDING", "IN_PROGRESS", "FAILED", "RETRY_PENDING", "IN_PROGRESS", "VERIFIED_COMPLETE"])
        self.assertEqual(att, [400, 200])
        self.assertGreaterEqual(errs, 1)

    def test_transient_window_retried_on_next_invocation_only(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        timeout = RawResponse(None, [], None, 60000, "TIMEOUT", "timed out")
        self.fake.push(*[timeout] * 4)       # 1 attempt + 3 retries in one invocation
        self.plan()
        self.collect()
        self.assertEqual(len(data_calls(self.fake)), 4)
        self.assertEqual(self.windows()[0]["status"], "RETRY_PENDING")
        self.collect(command="resume")
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    def test_replanning_does_not_duplicate_or_reset(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        self.collect()
        out = self.plan()
        self.assertEqual((out["windows_new"], out["windows_already_present"]), (0, 1))
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    def test_coverage_attributes_by_provenance_and_groups_case_variants(self):
        data = {KEY: series(12, date(2024, 1, 3)),
                ("TAMIL NADU", "COIMBATORE", "TN GW"): series(4, date(2024, 1, 5), agency="TN GW", mode="Manual",
                                                            dtype="HGZ")}
        self.make(data)
        self.plan()
        variant = self.plan(pair="Tamil Nadu|Coimbatore|CGWB")    # case variant of an existing request
        self.plan(pair="Tamil Nadu|COIMBATORE|TN GW")
        self.plan(pair="Rajasthan|JAIPUR|CGWB")
        self.collect()
        res = col.cmd_audit(self.ctx)
        cov = csv_rows(self.ctx.profile.audit_dir / "year_wise_coverage.csv")
        got = sorted((r["district"].upper(), r["agency_requested"], r["mode"], r["observations"]) for r in cov)
        self.assertEqual(got, [("COIMBATORE", "CGWB", "telemetric", "12"), ("COIMBATORE", "TN GW", "manual", "4"),
                               ("JAIPUR", "CGWB", "", "0")])
        self.assertTrue(all(r["days_requested"] == "31" and r["note"].startswith("partial year") for r in cov))
        # M2 correction (Codex defect 10): the variant is skipped only because a VERIFIED alias with archived
        # evidence covers Tamil Nadu / CGWB / Coimbatore (config/groundwater_request_aliases.json); the key was
        # windows_skipped_case_variant when any case variant was merged. Unverified variants are covered in
        # test_o_identity_geo_redirect.
        self.assertEqual((variant["windows_new"], len(variant["windows_skipped_verified_alias"])), (0, 1))
        self.assertEqual(res["normalisation"]["exact_duplicates_dropped"], 0)      # never requested twice


if __name__ == "__main__":
    unittest.main()
