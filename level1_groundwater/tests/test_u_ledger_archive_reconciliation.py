"""U. M2 Revision 6: ledger/archive reconciliation keeps archived source requirements enforceable.

Codex's final independent review (``docs/milestone_reports/M0_M1_M2_final_independent_20261203045102.md``)
reproduced two HIGH defects in Revision 5:

H1. LEDGER/ARCHIVE DISAGREEMENT ERASED INTACT EVIDENCE. An archived page 0 advertised ``totalPages=2``
    and ``totalRecords=20``. After its receipt was invalidated, only ``attempts.http_status`` was changed
    from 200 to 503. ``advertised_constraints`` classified the intact body with the ledger's 503, so the
    requirement disappeared; a 10 + 1 re-fetch became VERIFIED_COMPLETE, verify and audit passed, deep
    resume found nothing and 11 rows were exported as verified. A status-only change on a valid window
    was not detected at all.
H2. ACKNOWLEDGED LOSS DROPPED A REQUIREMENT. When the historical advertising body was missing or
    corrupted, ``advertised_constraints`` skipped it; the same 11-record re-fetch was certified.

Revision 6 rebuilds requirements from the archive (sidecar + body, including sidecars found in the
window's own archive folder), classifies with the checksum-verified sidecar's HTTP status, and blocks
completion on any ledger/archive disagreement or unreadable advertisement.

Test groups A-J follow the M2 critical-defect brief. All tests are offline: temporary checkpoints and
archives under ``logs/m2test_*`` and a scripted fake transport. Exported CSV files are read directly.
"""
from __future__ import annotations

import csv
import shutil
import unittest
from datetime import date
from unittest import mock

from level1_groundwater.src import collector as col
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.evidence import (ADVERTISED_EVIDENCE_UNVERIFIABLE, LEDGER_ARCHIVE_CONFLICT,
                                             advertised_constraints)
from level1_groundwater.src.transport import RawResponse

from .fakes import FakeClock, data_calls, series
from .helpers import KEY, CollectorMixin

TOTALS = {"totalPages": 2, "totalRecords": 20}


def ok_body(records, **meta) -> dict:
    return {"statusCode": 200, "message": "Data fetched successfully", "data": records, **meta}


class Base(CollectorMixin):
    page_size = 10

    # ----------------------------------------------------------------- fixtures
    def advertised_fixture(self, clock=None):
        """The Codex starting point: an archived page 0 (5 records) advertising 2 pages / 20 records."""
        self.recs = series(25, date(2024, 1, 3))[:20]
        self.make({KEY: self.recs}, clock=clock)
        self.plan()
        self.wid = self.windows()[0]["window_id"]
        self.fake.push(ok_body(self.recs[:5], **TOTALS))
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "PAGINATION_PAGES_MISSING"))
        with self.cp() as cp:
            self.adv_uid = cp.pages_of(self.wid)[0]["attempt_uid"]
            self.adv_sha = cp.pages_of(self.wid)[0]["body_sha256"]
        self.base_calls = len(data_calls(self.fake))

    def complete_fixture(self, n=25):
        """A normally collected window: pages of 10, 10, 5, no advertised totals (the live contract)."""
        self.make({KEY: series(n, date(2024, 1, 3))})
        self.plan()
        self.collect()
        self.wid = self.windows()[0]["window_id"]
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    # ----------------------------------------------------------------- actions
    def sql(self, q, *args):
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute(q, args)

    def invalidate(self, wid=None):
        self.sql("UPDATE pages SET validation_status='INVALID:OPERATOR' WHERE window_id=?", wid or self.wid)

    def fresh(self):
        """A new process: new context, the checkpoint reopened from disk."""
        self.ctx = self.context("sample")

    def refetch(self, *bodies, max_requests=None):
        self.fake.push(*bodies)
        return col.cmd_collect(self.ctx, "resume", max_requests, {}, None, False, False, True)

    def deep_resume(self):
        return col.cmd_collect(self.ctx, "resume", None, {}, None, False, revalidate=True)

    def receipt(self, page, wid=None):
        with self.cp() as cp:
            return dict(next(p for p in cp.pages_of(wid or self.wid) if p["page"] == page))

    def file(self, rel):
        return self.ctx.archive().resolve(rel)

    # ----------------------------------------------------------------- observations
    def csv_rows(self) -> list[dict]:
        """Rows actually written to the verified export CSVs (empty when nothing was written)."""
        out = []
        for mode in ("manual", "telemetric", "unclassified"):
            p = self.ctx.profile.processed_dir / f"observations_{mode}.csv"
            if p.exists():
                with open(p, newline="", encoding="utf-8") as f:
                    out += list(csv.DictReader(f))
        return out

    def history(self, wid=None) -> list[str]:
        with self.cp() as cp:
            return [r[0] for r in cp.con.execute("SELECT to_status FROM status_history WHERE window_id=? "
                                                  "ORDER BY history_id", (wid or self.wid,))]

    def constraint(self):
        with Checkpoint(self.ctx.profile.checkpoint_path, readonly=True) as cp:
            return advertised_constraints(cp, self.ctx.archive(), self.wid, self.page_size)

    def assert_requirement_preserved(self):
        """The archived 20-record requirement, with its source attempt and body digest, is still there."""
        cons = self.constraint()
        self.assertEqual((cons.total_pages, cons.total_records), (2, 20), cons.summary())
        self.assertIn((self.adv_uid, self.adv_sha), {(s["attempt_uid"], s["body_sha256"]) for s in cons.sources})

    def assert_not_certified(self, category=None):
        w = self.windows()[0]
        self.assertNotEqual(w["status"], "VERIFIED_COMPLETE", w["status_reason"])
        self.assertEqual(w["status"], "REVIEW_REQUIRED", w["status_reason"])
        if category:
            self.assertEqual(w["last_error_category"], category, w["status_reason"])
        return w

    def assert_refused_everywhere(self, needle):
        """verify FAIL naming the problem, audit refuses, no CSV is written, deep resume never certifies."""
        shutil.rmtree(self.ctx.profile.processed_dir, ignore_errors=True)
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        self.assertTrue(any(needle in i for i in v["issues"]), v["issues"])
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "FAIL")
        self.assertTrue(str(a["export"]).startswith("REFUSED"), a["export"])
        self.assertEqual(self.csv_rows(), [])
        for _ in range(2):
            self.deep_resume()
            self.assertNotEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        return v


# ============================================================================ A + J
class ExactCodexFailureTests(Base, unittest.TestCase):
    def reproduce(self):
        """Codex H1, exactly: invalidate the receipt, change only the ledger status, restart, re-fetch 10 + 1."""
        self.advertised_fixture()
        self.invalidate()
        self.sql("UPDATE attempts SET http_status=503 WHERE attempt_uid=?", self.adv_uid)
        self.fresh()
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))

    def check_fixed(self):
        w = self.assert_not_certified(LEDGER_ARCHIVE_CONFLICT)
        self.assertIn("http_status: ledger 503 != archive 200", w["status_reason"])
        self.assertEqual(len(data_calls(self.fake)), self.base_calls)    # fail closed before any request
        self.assertNotIn("VERIFIED_COMPLETE", self.history())
        self.assert_requirement_preserved()                              # the archive still states 20
        v = self.assert_refused_everywhere("LEDGER_ARCHIVE_CONFLICT")
        self.assertTrue(any("http_status: ledger 503 != archive 200" in i for i in v["issues"]), v["issues"])
        summary = v["pagination_constraints"][self.wid]
        self.assertEqual((summary["total_pages"], summary["total_records"]), (2, 20))
        self.assertEqual(summary["evidence_problems"][0]["code"], LEDGER_ARCHIVE_CONFLICT)
        self.assertNotIn("VERIFIED_COMPLETE", self.history())

    def test_a_exact_200_to_503_fault_is_fail_closed_on_every_path(self):
        self.reproduce()
        self.check_fixed()

    def test_a_requeue_again_still_blocks_without_requests(self):
        self.reproduce()
        for _ in range(3):
            self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
            self.fresh()
        self.assert_not_certified(LEDGER_ARCHIVE_CONFLICT)
        self.assertEqual(len(data_calls(self.fake)), self.base_calls)

    def test_a_mutation_after_an_honest_shortfall_and_a_forged_completion_are_rejected(self):
        self.advertised_fixture()
        self.invalidate()
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
        self.assert_not_certified("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")
        self.sql("UPDATE attempts SET http_status=503 WHERE attempt_uid=?", self.adv_uid)
        # the state the defective code produced: VERIFIED_COMPLETE with 11 records
        self.sql("UPDATE windows SET status='VERIFIED_COMPLETE', page_count=2, record_count=11 WHERE window_id=?",
                 self.wid)
        v = self.assert_refused_everywhere("LEDGER_ARCHIVE_CONFLICT")
        self.assertTrue(any("PAGINATION" in i or "LEDGER_ARCHIVE_CONFLICT" in i for i in v["issues"]))
        self.assert_requirement_preserved()

    def test_j_exact_reproduction_repeated_on_fresh_fixtures(self):
        dirs = set()
        for run in range(2):
            with self.subTest(run=run):
                self.reproduce()
                dirs.add(str(self.ws.dir))
                self.check_fixed()
        self.assertEqual(len(dirs), 2)       # two independent temporary fixtures


# ============================================================================ B
class ValidControlTests(Base, unittest.TestCase):
    def test_b_consistent_history_10_plus_10_completes_and_exports_20(self):
        self.advertised_fixture()
        self.invalidate()
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:20]))
        w = self.windows()[0]
        self.assertEqual((w["status"], w["record_count"]), ("VERIFIED_COMPLETE", 20), w["status_reason"])
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "PASS", v["issues"])
        self.assertEqual(v["pagination_constraints"][self.wid]["evidence_problems"], [])
        self.assert_requirement_preserved()
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "PASS")
        rows = self.csv_rows()
        self.assertEqual(len(rows), 20)
        self.assertEqual({r["source_window_id"] for r in rows}, {self.wid})
        self.assertEqual(self.deep_resume()["revalidated"]["broken"], 0)
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    def test_b_normal_window_without_totals_is_unaffected(self):
        self.complete_fixture()
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")
        self.assertEqual(col.cmd_audit(self.ctx)["status"], "PASS")
        self.assertEqual(len(self.csv_rows()), 25)


# ============================================================================ C
class StatusMutationTests(Base, unittest.TestCase):
    def test_c_status_mutation_on_each_page_of_a_complete_window(self):
        for page, status in ((0, 503), (1, 500), (2, 404), (2, 429)):
            with self.subTest(page=page, status=status):
                self.complete_fixture()
                uid = self.receipt(page)["attempt_uid"]
                self.sql("UPDATE attempts SET http_status=? WHERE attempt_uid=?", status, uid)
                self.assert_refused_everywhere("LEDGER_ARCHIVE_CONFLICT")
                self.refetch()
                self.assert_not_certified()

    def test_c_receipt_copy_of_the_status_alone(self):
        self.complete_fixture()
        self.sql("UPDATE pages SET http_status=503 WHERE window_id=? AND page=1", self.wid)
        self.assert_refused_everywhere("ATTEMPT_MISMATCH")
        self.assert_not_certified()

    def test_c_empty_confirmation_status_mutation(self):
        self.make({KEY: []})
        self.plan()
        self.collect()
        self.wid = self.windows()[0]["window_id"]
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")
        with self.cp() as cp:
            uid = cp.con.execute("SELECT attempt_uid FROM attempts WHERE window_id=? ORDER BY attempt_id",
                                 (self.wid,)).fetchone()[0]
        self.sql("UPDATE attempts SET http_status=404 WHERE attempt_uid=?", uid)
        self.assert_refused_everywhere("LEDGER_ARCHIVE_CONFLICT")
        self.assertEqual(self.windows()[0]["status"], "REVIEW_REQUIRED")

    def test_c_genuine_error_response_relabelled_as_success(self):
        """An archived HTTP 503 whose ledger status is changed to 200 is a conflict, not new evidence."""
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.fake.push(RawResponse(503, [], b"Service Unavailable", 5))
        self.plan()
        self.collect()
        self.wid = self.windows()[0]["window_id"]
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        with self.cp() as cp:
            uid = cp.con.execute("SELECT attempt_uid FROM attempts WHERE window_id=? AND http_status=503",
                                 (self.wid,)).fetchone()[0]
        self.sql("UPDATE attempts SET http_status=200 WHERE attempt_uid=?", uid)
        self.assert_refused_everywhere("LEDGER_ARCHIVE_CONFLICT")

    def test_c_identity_mutations_of_the_advertising_attempt(self):
        mutations = {
            "moved_to_another_window": "UPDATE attempts SET window_id='ffffffffffffffffffffffff' WHERE attempt_uid=?",
            "page_changed": "UPDATE attempts SET page=1 WHERE attempt_uid=?",
            "body_checksum_changed": "UPDATE attempts SET body_sha256='" + "0" * 64 + "' WHERE attempt_uid=?",
            "body_path_changed": "UPDATE attempts SET body_rel='responses/data/x/none.body' WHERE attempt_uid=?",
        }
        for name, q in mutations.items():
            with self.subTest(mutation=name):
                self.advertised_fixture()
                self.invalidate()
                self.sql(q, self.adv_uid)
                self.fresh()
                self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
                self.assert_not_certified()
                cons = self.constraint()
                self.assertTrue(cons.blocking(), cons.summary())
                self.assertEqual(cons.total_records, 20, cons.summary())   # still read from the archive
                self.assertEqual(self.csv_rows(), [])

    def test_c_deleted_ledger_row_is_rebuilt_and_the_requirement_still_applies(self):
        self.advertised_fixture()
        self.invalidate()
        self.sql("DELETE FROM attempts WHERE attempt_uid=?", self.adv_uid)
        cons = self.constraint()                       # before any repair: blocked, requirement still read
        self.assertEqual(cons.blocking()[0], LEDGER_ARCHIVE_CONFLICT)
        self.assertEqual(cons.total_records, 20)
        self.fresh()
        out = self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
        self.assertEqual(out["recovery"]["ledger"]["unrecorded_sidecars"], 1)   # rebuilt from its sidecar
        self.assert_not_certified("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")
        self.assert_requirement_preserved()


# ============================================================================ D
class MissingEvidenceTests(Base, unittest.TestCase):
    def test_d_historical_advertising_evidence_damaged_before_refetch(self):
        damages = {
            "body_missing": lambda t: t.file(t.receipt(0)["body_rel"]).unlink(),
            "body_corrupt": lambda t: t.file(t.receipt(0)["body_rel"]).write_bytes(b"broken historical fixture"),
            "body_and_sidecar_missing": lambda t: (t.file(t.receipt(0)["body_rel"]).unlink(),
                                                   t.file(t.receipt(0)["meta_rel"]).unlink()),
        }
        for name, damage in damages.items():
            with self.subTest(damage=name):
                self.advertised_fixture()
                damage(self)
                self.invalidate()
                self.fresh()
                self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
                self.assert_not_certified(ADVERTISED_EVIDENCE_UNVERIFIABLE)
                self.assertEqual(len(data_calls(self.fake)), self.base_calls)
                a = col.cmd_audit(self.ctx)
                self.assertEqual(a.get("normalisation", {}).get("records_in", 0), 0)
                self.assertEqual(self.csv_rows(), [])
                for _ in range(2):
                    self.deep_resume()
                    self.assert_not_certified()
                # a forged completion over the damaged history is rejected too
                self.sql("UPDATE windows SET status='VERIFIED_COMPLETE', page_count=2, record_count=11 "
                         "WHERE window_id=?", self.wid)
                v = col.cmd_verify(self.ctx)
                self.assertEqual(v["status"], "FAIL")
                self.deep_resume()
                self.assert_not_certified()

    def test_d_missing_sidecar_with_intact_body_still_enforces_the_requirement(self):
        self.advertised_fixture()
        self.file(self.receipt(0)["meta_rel"]).unlink()
        self.invalidate()
        self.fresh()
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
        self.assert_not_certified("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")
        self.assertEqual(self.constraint().total_records, 20)
        self.assertEqual(self.csv_rows(), [])

    def test_d_damage_on_a_complete_window_never_supports_a_verified_state(self):
        self.complete_fixture()
        self.file(self.receipt(1)["body_rel"]).write_bytes(b"x")
        self.assert_refused_everywhere("CHECKSUM_MISMATCH")
        self.refetch()
        self.assert_not_certified(ADVERTISED_EVIDENCE_UNVERIFIABLE)


# ============================================================================ E
class RestartTests(Base, unittest.TestCase):
    def test_e_process_killed_during_refetch_then_reopened(self):
        clock = FakeClock()
        self.advertised_fixture(clock=clock)
        self.invalidate()

        def killed(_req):
            raise KeyboardInterrupt                # the process dies while page 1 is in flight

        out = self.refetch(ok_body(self.recs[:10]), killed)
        self.assertEqual(out["run_status"], "INTERRUPTED")
        self.assertNotEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        self.fresh()                               # SQLite reopened from disk
        self.assert_requirement_preserved()
        clock.advance(self.ctx.cfg.network["uncertain_attempt_cooldown_sec"] + 1)
        self.fake.push(ok_body(self.recs[10:11]))
        col.cmd_collect(self.ctx, "resume", None, {}, None, False)
        self.assert_not_certified("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")
        for _ in range(2):
            self.fresh()
            self.deep_resume()
            self.assert_not_certified()
        self.assert_requirement_preserved()

    def test_e_restart_and_deep_resume_after_the_status_mutation(self):
        self.advertised_fixture()
        self.sql("UPDATE attempts SET http_status=503 WHERE attempt_uid=?", self.adv_uid)
        for _ in range(3):
            self.fresh()
            col.cmd_collect(self.ctx, "resume", None, {}, None, False, False, True)
            self.deep_resume()
            self.assert_not_certified()
        self.assert_requirement_preserved()
        self.assertEqual(len(data_calls(self.fake)), self.base_calls)


# ============================================================================ F
class RefetchWithoutTotalsTests(Base, unittest.TestCase):
    def test_f_requirement_survives_a_refetch_that_omits_totals(self):
        self.advertised_fixture()
        self.invalidate()
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))     # no totalPages / totalRecords
        w = self.assert_not_certified("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")
        self.assertIn("totalRecords=20", w["status_reason"])
        self.assert_requirement_preserved()
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["normalisation"]["records_in"], 0)
        self.assertEqual(self.csv_rows(), [])
        excluded = {x["window_id"]: x for x in a["normalisation"]["windows_excluded_from_verified_export"]}
        self.assertEqual(excluded[self.wid]["reason_category"], "PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")


# ============================================================================ G
class ConflictingRequirementTests(Base, unittest.TestCase):
    def test_g_contradictory_archived_totals_need_review(self):
        self.advertised_fixture()
        self.invalidate()
        self.refetch(ok_body(self.recs[:10], totalPages=3, totalRecords=30))
        self.assert_not_certified("PAGINATION_ADVERTISED_CONFLICT")
        calls = len(data_calls(self.fake))
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:20]))     # a later "complete" answer
        self.assert_not_certified("PAGINATION_ADVERTISED_CONFLICT")
        self.assertEqual(len(data_calls(self.fake)), calls)                   # no favourable total is picked
        cons = self.constraint()
        self.assertIsNone(cons.total_records)
        self.assertEqual(cons.blocking()[0], "PAGINATION_ADVERTISED_CONFLICT")

    def test_g_conflict_plus_ledger_mutation_still_needs_review(self):
        self.advertised_fixture()
        self.invalidate()
        self.refetch(ok_body(self.recs[:10], totalPages=2, totalRecords=30))
        self.sql("UPDATE attempts SET http_status=503 WHERE attempt_uid=?", self.adv_uid)
        self.fresh()
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:20]))
        self.assert_not_certified()
        cons = self.constraint()
        self.assertEqual({p["code"] for p in cons.problems}, {LEDGER_ARCHIVE_CONFLICT})
        self.assertIsNotNone(cons.conflict())        # both contradictory totals are still read and reported


# ============================================================================ H
class ExportSafetyTests(Base, unittest.TestCase):
    def build_mixture(self):
        jan = series(5, date(2024, 1, 3))
        feb = series(20, date(2024, 2, 3))
        mar = series(20, date(2024, 3, 3))
        apr = series(25, date(2024, 4, 3))
        self.make({KEY: jan + feb + mar + apr})
        wids = {}
        # Jan: fully verified
        self.plan("2024-01-01", "2024-01-31")
        self.collect()
        # Feb: incomplete (20 advertised, 11 received)
        self.plan("2024-02-01", "2024-02-29")
        self.fake.push(ok_body(feb[:5], **TOTALS))
        self.collect()
        # Mar: conflicting advertised totals
        self.plan("2024-03-01", "2024-03-31")
        self.fake.push(ok_body(mar[:5], **TOTALS))
        self.collect()
        # Apr: complete, then its evidence is damaged (review required)
        self.plan("2024-04-01", "2024-04-30")
        self.collect()
        for w in self.windows():
            wids[w["start_date"][:7]] = w["window_id"]
        self.invalidate(wids["2024-02"])
        self.invalidate(wids["2024-03"])
        self.fake.push(ok_body(feb[:10]), ok_body(feb[10:11]),                  # Feb re-fetch: short
                       ok_body(mar[:10], totalPages=3, totalRecords=30))        # Mar re-fetch: contradicts
        col.cmd_collect(self.ctx, "resume", None, {}, None, False, False, True)
        apr_page1 = self.receipt(1, wids["2024-04"])["body_rel"]
        self.file(apr_page1).write_bytes(b"damaged")
        self.deep_resume()
        col.cmd_collect(self.ctx, "resume", None, {}, None, False, False, True)
        return wids

    def test_h_only_fully_verified_observations_are_exported(self):
        wids = self.build_mixture()
        status = {w["window_id"]: (w["status"], w["last_error_category"]) for w in self.windows()}
        self.assertEqual(status[wids["2024-01"]][0], "VERIFIED_COMPLETE")
        self.assertEqual(status[wids["2024-02"]], ("REVIEW_REQUIRED", "PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED"))
        self.assertEqual(status[wids["2024-03"]], ("REVIEW_REQUIRED", "PAGINATION_ADVERTISED_CONFLICT"))
        self.assertEqual(status[wids["2024-04"]], ("REVIEW_REQUIRED", ADVERTISED_EVIDENCE_UNVERIFIABLE))
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "PASS", a.get("verify", {}).get("issues"))
        rows = self.csv_rows()
        self.assertEqual(len(rows), 5)
        self.assertEqual({r["source_window_id"] for r in rows}, {wids["2024-01"]})
        excluded = {x["window_id"]: x["reason_category"]
                    for x in a["normalisation"]["windows_excluded_from_verified_export"]}
        self.assertEqual(excluded, {wids["2024-02"]: "PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED",
                                    wids["2024-03"]: "PAGINATION_ADVERTISED_CONFLICT",
                                    wids["2024-04"]: ADVERTISED_EVIDENCE_UNVERIFIABLE})
        # coverage never claims those months verified
        with open(self.ctx.profile.audit_dir / "year_wise_coverage.csv", newline="", encoding="utf-8") as f:
            notes = {r["note"] for r in csv.DictReader(f)}
        self.assertTrue(any("incomplete" in n for n in notes), notes)

    def test_h_a_ledger_conflict_anywhere_refuses_the_whole_export(self):
        wids = self.build_mixture()
        uid = self.receipt(0, wids["2024-01"])["attempt_uid"]
        self.sql("UPDATE attempts SET http_status=503 WHERE attempt_uid=?", uid)
        shutil.rmtree(self.ctx.profile.processed_dir, ignore_errors=True)
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "FAIL")
        self.assertEqual(self.csv_rows(), [])


# ============================================================================ I
class CrashSafetyTests(Base, unittest.TestCase):
    def crash_on(self, target_status):
        real = Checkpoint.set_status
        fired = []

        def set_status(cp, c, window_id, status, *args, **kw):
            if status == target_status and not fired:
                fired.append(window_id)
                raise KeyboardInterrupt
            return real(cp, c, window_id, status, *args, **kw)
        return mock.patch.object(Checkpoint, "set_status", set_status), fired

    def test_i_crash_while_deep_resume_demotes_a_tampered_window(self):
        self.complete_fixture()
        self.sql("UPDATE attempts SET http_status=503 WHERE attempt_uid=?", self.receipt(1)["attempt_uid"])
        patch, fired = self.crash_on("REVIEW_REQUIRED")
        with patch:
            try:
                self.deep_resume()
            except KeyboardInterrupt:
                pass
        self.assertTrue(fired)
        # the demotion was rolled back, but the evidence still refuses certification everywhere
        self.fresh()
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        self.assertEqual(col.cmd_audit(self.ctx)["status"], "FAIL")
        self.deep_resume()
        self.assert_not_certified()

    def test_i_crash_while_the_executor_records_the_block(self):
        self.advertised_fixture()
        self.invalidate()
        self.sql("UPDATE attempts SET http_status=503 WHERE attempt_uid=?", self.adv_uid)
        self.fresh()
        patch, fired = self.crash_on("REVIEW_REQUIRED")
        with patch:
            try:
                self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
            except KeyboardInterrupt:
                pass
        self.assertTrue(fired)
        self.assertNotEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        for _ in range(2):
            self.fresh()
            self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
            self.deep_resume()
            self.assert_not_certified(LEDGER_ARCHIVE_CONFLICT)
        self.assertNotIn("VERIFIED_COMPLETE", self.history())
        self.assertEqual(len(data_calls(self.fake)), self.base_calls)

    def test_i_crash_mid_refetch_of_an_honest_shortfall(self):
        self.advertised_fixture()
        self.invalidate()
        patch, fired = self.crash_on("REVIEW_REQUIRED")
        with patch:
            try:
                self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
            except KeyboardInterrupt:
                pass
        self.assertTrue(fired)
        self.assertNotEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        self.fresh()
        self.refetch(ok_body(self.recs[10:11]))
        self.assert_not_certified()
        self.assert_requirement_preserved()
        self.assertNotIn("VERIFIED_COMPLETE", self.history())


if __name__ == "__main__":
    unittest.main()
