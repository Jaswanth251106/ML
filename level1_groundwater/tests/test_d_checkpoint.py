"""Test group D: SQLite checkpoint schema, transactions, transitions, locking, integrity checks."""
import sqlite3
import unittest
from datetime import date
from pathlib import Path

from level1_groundwater.src import collector as col
from level1_groundwater.src.checkpoint import Checkpoint, CheckpointError, LockedError, TransitionError
from level1_groundwater.src.request_planner import Pair, plan

from .fakes import data_calls, series
from .helpers import KEY, TODAY, CollectorMixin


def some_windows(n_months=3):
    return plan([Pair("Tamil Nadu", "COIMBATORE", "CGWB")], "GWATERLVL", date(2020, 1, 1),
                date(2020, n_months, 28), 1, 1000, TODAY)


class CheckpointTests(CollectorMixin, unittest.TestCase):
    def setUp(self):
        self.make()
        self.path = self.ctx.profile.checkpoint_path

    def test_schema_creation_and_version(self):
        with Checkpoint(self.path, profile="sample") as cp:
            tables = {r[0] for r in cp.con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"runs", "windows", "pages", "attempts", "errors", "status_history", "geo_states",
                             "geo_districts", "geo_agencies", "meta"} <= tables)
            self.assertEqual(cp.meta("schema_version"), "1")
        self.assertFalse(Path(str(self.path) + ".lock").exists())
        self.assertFalse(any(Path(str(self.path) + s).exists() for s in ("-wal", "-shm", "-journal")))

    def test_window_creation_and_duplicate_prevention(self):
        with Checkpoint(self.path) as cp:
            self.assertEqual(cp.register_windows(some_windows()), 3)
            self.assertEqual(cp.register_windows(some_windows()), 0)
            self.assertEqual(cp.con.execute("SELECT COUNT(*) FROM windows").fetchone()[0], 3)

    def test_valid_and_invalid_transitions_and_history(self):
        with Checkpoint(self.path) as cp:
            w = some_windows(1)[0]
            cp.register_windows([w])
            with cp.tx() as c:
                cp.set_status(c, w.window_id, "IN_PROGRESS", "t", None)
            with self.assertRaises(TransitionError):
                with cp.tx() as c:
                    cp.set_status(c, w.window_id, "PENDING", "x", None)
                    cp.set_status(c, w.window_id, "VERIFIED_COMPLETE", "skip", None)
            # the whole transaction rolled back: still IN_PROGRESS
            self.assertEqual(cp.window(w.window_id)["status"], "IN_PROGRESS")
            hist = [r[0] for r in cp.con.execute("SELECT to_status FROM status_history ORDER BY history_id")]
            self.assertEqual(hist, ["PENDING", "IN_PROGRESS"])

    def test_transaction_rollback_on_error(self):
        with Checkpoint(self.path) as cp:
            with self.assertRaises(RuntimeError):
                with cp.tx() as c:
                    c.execute("INSERT INTO meta VALUES ('k','v')")
                    raise RuntimeError("boom")
            self.assertIsNone(cp.meta("k"))

    def test_reopen_keeps_state(self):
        with Checkpoint(self.path) as cp:
            cp.register_windows(some_windows())
        with Checkpoint(self.path) as cp:
            self.assertEqual(cp.status_counts(), {"PENDING": 3})

    def test_single_writer_lock(self):
        with Checkpoint(self.path):
            with self.assertRaises(LockedError):
                Checkpoint(self.path)
            with Checkpoint(self.path, readonly=True) as ro:   # read-only status still works
                self.assertEqual(ro.meta("schema_version"), "1")
        with Checkpoint(self.path):
            pass   # lock released

    def test_readonly_handle_cannot_write(self):
        Checkpoint(self.path).close()
        with Checkpoint(self.path, readonly=True) as ro:
            with self.assertRaises(CheckpointError):
                with ro.tx():
                    pass
            with self.assertRaises(sqlite3.OperationalError):
                ro.con.execute("INSERT INTO meta VALUES ('a','b')")

    def test_schema_and_profile_mismatch_refused(self):
        with Checkpoint(self.path, profile="sample") as cp:
            cp.con.execute("UPDATE meta SET value='99' WHERE key='schema_version'")
        with self.assertRaises(CheckpointError):
            Checkpoint(self.path)
        other = self.path.with_name("other.sqlite")
        Checkpoint(other, profile="sample").close()
        with self.assertRaises(CheckpointError):
            Checkpoint(other, profile="collection")

    def test_crash_recovery(self):
        with Checkpoint(self.path) as cp:
            ws = some_windows(2)
            cp.register_windows(ws)
            with cp.tx() as c:
                for w in ws:
                    cp.set_status(c, w.window_id, "IN_PROGRESS", "t", None)
                cp.record_page(c, window_id=ws[0].window_id, page=0, attempt_uid="u", outcome="OK", record_count=1,
                               meta_rel="m", meta_sha256="s", validation_status="VALID", received_utc="t")
            out = cp.recover_interrupted(None)
            self.assertEqual(out, {"to_partial": 1, "to_pending": 1})
            self.assertEqual(cp.window(ws[0].window_id)["status"], "PARTIAL")
            self.assertEqual(cp.window(ws[1].window_id)["status"], "PENDING")

    def test_valid_receipt_never_overwritten(self):
        with Checkpoint(self.path) as cp:
            w = some_windows(1)[0]
            cp.register_windows([w])
            row = dict(window_id=w.window_id, page=0, attempt_uid="u", outcome="OK", record_count=1, meta_rel="m",
                       meta_sha256="s", validation_status="VALID", received_utc="t")
            with cp.tx() as c:
                cp.record_page(c, **row)
            with self.assertRaises(CheckpointError):
                with cp.tx() as c:
                    cp.record_page(c, **row)


class IntegrityTests(CollectorMixin, unittest.TestCase):
    def _collected(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan()
        self.collect()
        with self.cp() as cp:
            return [dict(r) for r in cp.pages_of(self.windows()[0]["window_id"])]

    def test_verify_passes_on_clean_run(self):
        self._collected()
        res = col.cmd_verify(self.ctx)
        self.assertEqual(res["status"], "PASS", res["issues"])

    def _recover(self):
        """revalidate -> REVIEW_REQUIRED, then requeue -> only the broken page is fetched again."""
        before = len(data_calls(self.fake))
        out = col.cmd_collect(self.ctx, "resume", None, {}, None, False, False, True, True)
        return out, [int(c.query["page"]) for c in data_calls(self.fake)[before:]]

    def test_missing_archive_detected_and_refetched(self):
        pages = self._collected()
        body = self.ctx.archive().resolve(pages[1]["body_rel"])
        body.rename(body.with_suffix(".quarantined"))   # test fixture: simulate a lost file
        res = col.cmd_verify(self.ctx)
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(any("MISSING" in i for i in res["issues"]))
        out, fetched = self._recover()
        self.assertEqual(out["revalidated"], {"checked": 1, "broken": 1, "deep": True})   # deep: --revalidate
        # Revision 6 (Codex H2): the lost body was an HTTP 200 response; what it advertised can no longer be
        # read, so a re-fetch could never be certified against it. Previously this test expected a re-fetch
        # of page 1 and VERIFIED_COMPLETE, which is the false-completion path Codex reproduced. Now the
        # window stays in review, no request is spent, the receipt stays INVALID and nothing is exported.
        self.assertEqual(fetched, [])
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "ADVERTISED_EVIDENCE_UNVERIFIABLE"))
        with self.cp() as cp:
            hist = [r[0] for r in cp.con.execute("SELECT to_status FROM status_history ORDER BY history_id")]
            errs = [r[0] for r in cp.con.execute("SELECT category FROM errors")]
            st = {p["page"]: p["validation_status"] for p in cp.pages_of(w["window_id"])}
        self.assertIn("REVIEW_REQUIRED", hist)
        self.assertNotIn("VERIFIED_COMPLETE", hist[hist.index("REVIEW_REQUIRED"):])
        self.assertIn("ARCHIVE_MISSING", errs)
        self.assertTrue(st[1].startswith("INVALID:"), st)
        # no verified export: the renamed (quarantined) file is also an unreferenced archive file, so verify
        # fails and audit refuses to write anything
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "FAIL")
        self.assertIn("REFUSED", a["export"])

    def test_checksum_mismatch_detected_and_receipt_rejected_on_resume(self):
        pages = self._collected()
        body = self.ctx.archive().resolve(pages[1]["body_rel"])
        body.write_bytes(body.read_bytes() + b" ")   # test fixture: simulated corruption
        self.assertTrue(any("CHECKSUM_MISMATCH" in i for i in col.cmd_verify(self.ctx)["issues"]))
        out, fetched = self._recover()
        # Revision 6 (Codex H2): a corrupted HTTP 200 body may have advertised totals that can no longer be
        # read; the window is not re-fetched into VERIFIED_COMPLETE (previously expected: [1], complete).
        self.assertEqual(fetched, [])
        with self.cp() as cp:
            errs = [r[0] for r in cp.con.execute("SELECT category FROM errors")]
        self.assertIn("ARCHIVE_CHECKSUM_MISMATCH", errs)
        self.assertEqual((self.windows()[0]["status"], self.windows()[0]["last_error_category"]),
                         ("REVIEW_REQUIRED", "ADVERTISED_EVIDENCE_UNVERIFIABLE"))
        self.assertTrue(body.exists())   # the corrupted file is kept, never deleted

    def test_without_revalidate_verified_windows_are_not_rerun(self):
        self._collected()
        n = len(data_calls(self.fake))
        self.collect(command="resume")
        self.assertEqual(len(data_calls(self.fake)), n)

    def test_sensitive_headers_redacted_in_archive_and_checkpoint(self):
        from level1_groundwater.src.transport import RawResponse
        self.make()
        self.fake.push(RawResponse(200, [("Set-Cookie", "JSESSIONID=secret123"), ("Content-Type", "application/json")],
                                   b'{"statusCode":200,"message":"ok","data":[]}', 5))
        self.plan()
        self.collect(max_requests=1)
        with self.cp() as cp:
            hdr = cp.con.execute("SELECT response_headers_json, meta_rel FROM attempts").fetchone()
        self.assertNotIn("secret123", hdr[0])
        self.assertIn("[REDACTED]", hdr[0])
        meta = self.ctx.archive().resolve(hdr[1]).read_text(encoding="utf-8")
        self.assertNotIn("secret123", meta)
        self.assertIn("[REDACTED]", meta)


if __name__ == "__main__":
    unittest.main()
