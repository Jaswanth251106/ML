"""R. M2 Revision 5: evidence provenance and persistent pagination constraints.

Codex's independent verification of Revision 4 reproduced two HIGH defects:

1. VERSION DOWNGRADE. A VERIFIED_EMPTY receipt written by 0.2.1 had its confirmation list removed
   (verify FAIL), then only ``runs.code_version`` was changed to ``0.1.0``: verify and audit
   returned PASS and deep resume found no broken window, although the archived sidecar still
   named writer 0.2.1. Mutable run metadata selected the legacy rules.
2. LOST RECORD COUNT. An archived page 0 advertised ``totalPages=2`` and ``totalRecords=20``.
   After the receipt was invalidated and the window requeued, a re-fetch without metadata
   delivered 10 + 1 records and the window became VERIFIED_COMPLETE; verify and audit passed.
   Only the page count survived re-fetch, not the record count.

Every test class reproduces the Codex case first, then checks the safe result through the real
commands (collection, resume, ``--revalidate``, verify, audit/export). All tests are offline:
temporary checkpoints and archives under ``logs/`` and a fake transport. The genuine M2 sample is
only ever read and copied into a temporary workspace; the originals are never opened for writing.
"""
from __future__ import annotations

import json
import shutil
import unittest
from datetime import date

from level1_groundwater.src import collector as col
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.config import PROJECT_ROOT
from level1_groundwater.src.evidence import advertised_constraints, attempt_provenance, empty_confirmations

from .fakes import NO_DATA, data_calls, series
from .helpers import KEY, LEGACY_CODE_VERSION, LEGACY_PARSER, CollectorMixin, make_legacy, rewrite_sidecar

SAMPLE_CHECKPOINT = PROJECT_ROOT / "data/checkpoints/groundwater_m2_sample.sqlite"
SAMPLE_RAW = PROJECT_ROOT / "data/raw/groundwater/m2_sample"


def ok_body(records, **meta) -> dict:
    return {"statusCode": 200, "message": "Data fetched successfully", "data": records, **meta}


class EvidenceAssertions:
    def assert_rejected(self, needle: str | None = None):
        """verify FAIL, audit FAIL with export refused (the same evidence, the same answer)."""
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        if needle:
            self.assertTrue(any(needle in i for i in v["issues"]), v["issues"])
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "FAIL")
        self.assertTrue(str(a["export"]).startswith("REFUSED"), a["export"])
        self.assertFalse((self.ctx.profile.processed_dir / "normalisation_summary.json").exists())
        return v

    def deep_resume(self):
        return col.cmd_collect(self.ctx, "resume", None, {}, None, False, revalidate=True)


# ============================================================================ defect 1
class VersionDowngradeTests(EvidenceAssertions, CollectorMixin, unittest.TestCase):
    """Mutable run metadata never selects weaker rules; provenance must be corroborated by the archive."""

    page_size = 10

    def setUp(self):
        self.make({})                                     # page 0 is the no-data envelope
        self.plan()
        self.wid = self.windows()[0]["window_id"]
        self.collect()
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")
        with self.cp() as cp:
            self.r = dict(cp.pages_of(self.wid)[0])
        self.conf = empty_confirmations(self.r)
        self.receipt_run = self._run_of(self.r["attempt_uid"])

    def _run_of(self, uid):
        with self.cp() as cp:
            return cp.con.execute("SELECT run_id FROM attempts WHERE attempt_uid=?", (uid,)).fetchone()[0]

    def sql(self, q, *args):
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute(q, args)

    def strip_list(self):
        self.sql("UPDATE pages SET pagination_meta_json='{}' WHERE window_id=? AND page=0", self.wid)

    def side(self, uid):
        with self.cp() as cp:
            rel = cp.con.execute("SELECT meta_rel FROM attempts WHERE attempt_uid=?", (uid,)).fetchone()[0]
        return json.loads(self.ctx.archive().resolve(rel).read_bytes().decode("utf-8"))

    # ----- the exact Codex reproduction
    def test_codex_case_run_version_downgrade_does_not_select_legacy_rules(self):
        self.strip_list()
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "FAIL")         # step 3: FAIL
        self.sql("UPDATE runs SET code_version=? WHERE run_id=?", LEGACY_CODE_VERSION, self.receipt_run)
        self.assertTrue(self.side(self.r["attempt_uid"])["collector_version"].startswith("level1_groundwater 0.2"))
        v = self.assert_rejected("PROVENANCE")                                 # step 5: still FAIL
        self.assertIn(self.wid, v["windows_with_evidence_issues"])
        out = self.deep_resume()                                              # step 6: detected
        self.assertEqual(out["revalidated"]["broken"], 1)
        self.assertEqual(self.windows()[0]["status"], "REVIEW_REQUIRED")

    def test_downgrading_every_run_is_still_rejected(self):
        self.strip_list()
        self.sql("UPDATE runs SET code_version=?", LEGACY_CODE_VERSION)
        self.assert_rejected("PROVENANCE")
        self.assertEqual(self.deep_resume()["revalidated"]["broken"], 1)

    def test_downgrading_runs_and_parser_version_is_still_rejected_by_the_sidecar(self):
        """Every mutable ledger field says 0.1.0; the archived sidecar still says 0.2.x."""
        self.strip_list()
        self.sql("UPDATE runs SET code_version=?", LEGACY_CODE_VERSION)
        self.sql("UPDATE attempts SET parser_version=?", LEGACY_PARSER)
        self.assert_rejected("PROVENANCE")
        self.assertEqual(self.deep_resume()["revalidated"]["broken"], 1)

    def test_structural_resume_also_detects_the_downgrade(self):
        self.strip_list()
        self.sql("UPDATE runs SET code_version=? WHERE run_id=?", LEGACY_CODE_VERSION, self.receipt_run)
        out = self.collect(command="resume")                                   # no --revalidate
        self.assertEqual(out["revalidated"]["broken"], 1)
        self.assertEqual(self.windows()[0]["status"], "REVIEW_REQUIRED")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "FAIL")           # the conflict stays visible

    def test_restart_after_downgrade_never_restores_verified_empty(self):
        self.strip_list()
        self.sql("UPDATE runs SET code_version=? WHERE run_id=?", LEGACY_CODE_VERSION, self.receipt_run)
        for _ in range(2):
            self.deep_resume()
            self.assertNotEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "FAIL")

    # ----- modern receipts
    def test_modern_receipt_with_intact_confirmations_passes(self):
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "PASS")
        self.assertEqual(self.deep_resume()["revalidated"]["broken"], 0)
        with self.cp() as cp:
            prov = attempt_provenance(cp, self.ctx.archive(), self.r["attempt_uid"])
        self.assertEqual((prov.era, prov.problem), ("MODERN", None))

    def test_modern_receipt_missing_confirmations_never_uses_the_legacy_path(self):
        self.strip_list()
        self.assert_rejected("confirmation list missing")

    def test_modern_intact_receipt_with_run_downgraded_fails_on_conflict(self):
        """Run says 0.1.0, sidecar says 0.2.x: a conflict even when the list is intact."""
        self.sql("UPDATE runs SET code_version=? WHERE run_id=?", LEGACY_CODE_VERSION, self.receipt_run)
        self.assert_rejected("PROVENANCE_CONFLICT")

    def test_confirmation_tampering_after_downgrade_is_still_detected(self):
        self.sql("UPDATE runs SET code_version=?", LEGACY_CODE_VERSION)
        c0, c1 = self.conf
        with self.cp() as cp:
            foreign = cp.con.execute("SELECT attempt_uid, body_sha256 FROM attempts WHERE window_id IS NULL "
                                     "OR window_id<>? LIMIT 1", (self.wid,)).fetchone()
        cases = [("altered checksum", [c0, {**c1, "body_sha256": "0" * 64}]),
                 ("duplicate", [c0, c0]),
                 ("missing attempt", [c0, {**c1, "attempt_uid": "20261202T000000_000000000000"}])]
        if foreign is not None:
            cases.append(("foreign", [c0, {"attempt_uid": foreign[0], "body_sha256": foreign[1]}]))
        for name, conf in cases:
            with self.subTest(case=name):
                meta = json.loads(self.r["pagination_meta_json"])
                meta["empty_confirmations"] = conf
                self.sql("UPDATE pages SET pagination_meta_json=? WHERE window_id=? AND page=0",
                         json.dumps(meta, sort_keys=True), self.wid)
                self.assert_rejected()


class LegacyProvenanceTests(EvidenceAssertions, CollectorMixin, unittest.TestCase):
    """The narrow historical path: every independent provenance field must agree on 0.1.x."""

    page_size = 10

    def setUp(self):
        self.make({})
        self.plan()
        self.wid = self.windows()[0]["window_id"]
        self.collect()
        with self.cp() as cp:
            self.r = dict(cp.pages_of(self.wid)[0])
        self.conf = empty_confirmations(self.r)
        make_legacy(self.ctx, self.wid)

    def sql(self, q, *args):
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute(q, args)

    def other_uid(self):
        return next(c["attempt_uid"] for c in self.conf if c["attempt_uid"] != self.r["attempt_uid"])

    def test_genuine_legacy_form_verifies(self):
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")
        self.assertEqual(col.cmd_audit(self.ctx)["status"], "PASS")
        with self.cp() as cp:
            prov = attempt_provenance(cp, self.ctx.archive(), self.r["attempt_uid"])
        self.assertEqual((prov.era, prov.problem), ("LEGACY", None))

    def test_later_modern_runs_do_not_disturb_legacy_evidence(self):
        """The real sample will be resumed by modern code: a later 0.2.x run is consistent history."""
        out = self.deep_resume()
        self.assertEqual(out["revalidated"]["broken"], 0)
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_sidecar_writer_version_conflicts_with_run(self):
        rewrite_sidecar(self.ctx, self.r["attempt_uid"],
                        lambda s: s.__setitem__("collector_version", "level1_groundwater 0.2.1 (M2 evidence-integrity corrections)"))
        self.assert_rejected("PROVENANCE")
        self.assertEqual(self.deep_resume()["revalidated"]["broken"], 1)

    def test_sidecar_archive_format_conflicts(self):
        rewrite_sidecar(self.ctx, self.other_uid(), lambda s: s.__setitem__("archive_format", "aquaviz-gw-raw-2"))
        self.assert_rejected("PROVENANCE")

    def test_missing_sidecar_provenance_is_rejected(self):
        for name, mutate in (("no collector_version", lambda s: s.pop("collector_version")),
                             ("no archive_format", lambda s: s.pop("archive_format"))):
            with self.subTest(case=name):
                self.setUp()
                rewrite_sidecar(self.ctx, self.r["attempt_uid"], mutate)
                self.assert_rejected("PROVENANCE")

    def test_ambiguous_writer_versions_are_rejected(self):
        for name, value in (("bare product name", "level1_groundwater"), ("other product", "pilot 0.1.0"),
                            ("empty", "")):
            with self.subTest(case=name):
                self.setUp()
                rewrite_sidecar(self.ctx, self.r["attempt_uid"], lambda s, v=value: s.__setitem__("collector_version", v))
                self.sql("UPDATE runs SET code_version=?", value)
                self.assert_rejected("PROVENANCE")

    def test_null_run_version_is_ambiguous(self):
        self.sql("UPDATE runs SET code_version=NULL")
        self.assert_rejected("PROVENANCE")

    def test_parser_version_conflict(self):
        self.sql("UPDATE attempts SET parser_version='gw-parser-2' WHERE attempt_uid=?", self.r["attempt_uid"])
        self.assert_rejected("PROVENANCE")

    def test_legacy_run_after_a_modern_run_is_rejected(self):
        """Code never runs backwards: a 0.1.x run recorded after a 0.2.x run cannot be genuine history."""
        self.sql("UPDATE runs SET code_version='level1_groundwater 0.2.1 (M2 evidence-integrity corrections)' "
                 "WHERE run_id=(SELECT MIN(run_id) FROM runs)")
        self.assert_rejected("PROVENANCE")

    def test_missing_sidecar_file_is_rejected(self):
        with self.cp() as cp:
            rel = cp.con.execute("SELECT meta_rel FROM attempts WHERE attempt_uid=?", (self.other_uid(),)).fetchone()[0]
        self.ctx.archive().resolve(rel).unlink()
        self.assert_rejected()

    def test_damaged_confirmation_body_is_rejected(self):
        with self.cp() as cp:
            rel = cp.con.execute("SELECT body_rel FROM attempts WHERE attempt_uid=?", (self.other_uid(),)).fetchone()[0]
        self.ctx.archive().resolve(rel).write_bytes(b'{"statusCode":200,"message":"ok","data":[]}')
        self.assert_rejected("CHECKSUM_MISMATCH")

    def test_missing_ledger_confirmation_is_rejected(self):
        self.sql("DELETE FROM attempts WHERE attempt_uid=?", self.other_uid())
        self.assert_rejected()

    def test_foreign_and_duplicate_ledger_confirmations_are_rejected(self):
        with self.subTest(case="foreign window"):
            self.sql("UPDATE attempts SET window_id='other' WHERE attempt_uid=?", self.other_uid())
            self.assert_rejected()
        with self.subTest(case="duplicate archived file"):
            self.setUp()
            with self.cp() as cp:
                rel = cp.con.execute("SELECT body_rel FROM attempts WHERE attempt_uid=?",
                                     (self.r["attempt_uid"],)).fetchone()[0]
            self.sql("UPDATE attempts SET body_rel=? WHERE attempt_uid=?", rel, self.other_uid())
            self.assert_rejected()


class ProvenanceOnDataReceiptsTests(EvidenceAssertions, CollectorMixin, unittest.TestCase):
    """Run/sidecar consistency applies to every attempt, not only to empty windows."""

    page_size = 10

    def setUp(self):
        self.make({KEY: series(15, date(2024, 1, 3))})
        self.plan()
        self.collect()
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_run_sidecar_version_conflict_fails_verify_audit_and_resume(self):
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE runs SET code_version=?", (LEGACY_CODE_VERSION,))
        self.assert_rejected("PROVENANCE_CONFLICT")
        self.assertEqual(self.deep_resume()["revalidated"]["broken"], 1)

    def test_relabel_within_the_same_generation_is_a_conflict(self):
        """Run says another modern (or legacy) version than the sidecar's writer: never silently accepted."""
        for name, value in (("other modern version", "level1_groundwater 0.2.0 (relabelled)"),
                            ("other legacy version", "level1_groundwater 0.1.9 (relabelled)")):
            with self.subTest(case=name):
                self.setUp()
                with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
                    c.execute("UPDATE runs SET code_version=?", (value,))
                self.assert_rejected("PROVENANCE_CONFLICT")

    def test_provenance_is_reported_by_verify(self):
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["evidence_provenance"]["conflicts"], [])
        self.assertGreater(v["evidence_provenance"]["by_era"].get("MODERN", 0), 0)


# ============================================================================ genuine sample
class GenuineSampleTests(EvidenceAssertions, CollectorMixin, unittest.TestCase):
    """A copy of the authorized M2 sample (30 attempts) must keep verifying; the originals are only read."""

    def setUp(self):
        if not SAMPLE_CHECKPOINT.is_file() or not SAMPLE_RAW.is_dir():
            self.skipTest("the M2 sample is not present in this workspace")
        self.make({}, budget=30, overrides={"collection": {"page_size": 1000, "max_page_size": 1000}})
        dst = self.ctx.profile.checkpoint_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SAMPLE_CHECKPOINT, dst)                       # read-only use of the original
        shutil.copytree(SAMPLE_RAW, self.ctx.profile.raw_dir)

    def empty_receipts(self):
        with self.cp() as cp:
            return [dict(r) for r in cp.con.execute("SELECT * FROM pages WHERE outcome='EMPTY' ORDER BY window_id")]

    def test_copy_verifies_and_exports_the_recorded_counts(self):
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "PASS", v["issues"])
        self.assertEqual((v["attempts"], v["valid_receipts"]), (30, 20))
        self.assertEqual(v["window_status"], {"VERIFIED_COMPLETE": 5, "VERIFIED_EMPTY": 3})
        self.assertEqual(v["evidence_provenance"]["by_era"], {"LEGACY": 30})
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "PASS")
        self.assertEqual(a["normalisation"]["records_in"], 13444)
        self.assertEqual(a["normalisation"]["rows_out_by_mode"], {"telemetric": 13012})

    def test_sample_has_no_pagination_constraints(self):
        with self.cp() as cp:
            for w in cp.con.execute("SELECT window_id, page_size FROM windows").fetchall():
                cons = advertised_constraints(cp, self.ctx.archive(), w[0], w[1])
                self.assertEqual((cons.total_pages, cons.total_records, cons.conflict()), (None, None, None))

    def test_sample_empty_receipts_are_legacy_and_pass_deep_resume(self):
        rs = self.empty_receipts()
        self.assertEqual(len(rs), 3)
        with self.cp() as cp:
            for r in rs:
                p = attempt_provenance(cp, self.ctx.archive(), r["attempt_uid"])
                self.assertEqual((p.era, p.problem), ("LEGACY", None))
        out = self.deep_resume()
        self.assertEqual(out["revalidated"], {"checked": 8, "broken": 0, "deep": True})
        self.assertEqual(out["requests_this_invocation"], 0)
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_sample_sidecar_relabelled_as_modern_is_rejected(self):
        r = self.empty_receipts()[0]
        rewrite_sidecar(self.ctx, r["attempt_uid"], lambda s: s.__setitem__(
            "collector_version", "level1_groundwater 0.2.1 (M2 evidence-integrity corrections)"))
        self.assert_rejected("PROVENANCE")

    def test_sample_parser_version_relabelled_is_rejected(self):
        r = self.empty_receipts()[0]
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE attempts SET parser_version='gw-parser-2' WHERE attempt_uid=?", (r["attempt_uid"],))
        self.assert_rejected("PROVENANCE")


# ============================================================================ defect 2
class AdvertisedRecordConstraintTests(EvidenceAssertions, CollectorMixin, unittest.TestCase):
    """Every total an archived response advertised stays a requirement through requeue, re-fetch and resume."""

    page_size = 10

    def setUp(self):
        self.recs = series(25, date(2024, 1, 3))[:20]
        self.extra = series(25, date(2024, 1, 3))[20:]
        self.make({KEY: self.recs})
        self.plan()
        self.wid = self.windows()[0]["window_id"]
        # the original archived page 0: a short page while the source advertises 2 pages / 20 records
        self.fake.push(ok_body(self.recs[:5], totalPages=2, totalRecords=20))
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "PAGINATION_PAGES_MISSING"))
        self.base_calls = len(data_calls(self.fake))

    def sql(self, q, *args):
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute(q, args)

    def invalidate(self):
        self.sql("UPDATE pages SET validation_status='INVALID:OPERATOR' WHERE window_id=?", self.wid)

    def refetch(self, *bodies, max_requests=None):
        self.fake.push(*bodies)
        return col.cmd_collect(self.ctx, "resume", max_requests, {}, None, False, False, True)

    def forge_complete(self, pages: int, records: int):
        self.sql("UPDATE windows SET status='VERIFIED_COMPLETE', page_count=?, record_count=? WHERE window_id=?",
                 pages, records, self.wid)

    def assert_review(self, category: str | None = None):
        w = self.windows()[0]
        self.assertNotEqual(w["status"], "VERIFIED_COMPLETE")
        self.assertEqual(w["status"], "REVIEW_REQUIRED", w["status_reason"])
        if category:
            self.assertEqual(w["last_error_category"], category, w["status_reason"])
        return w

    # ----- A. the exact Codex reproduction
    def test_codex_case_20_advertised_11_received(self):
        self.invalidate()
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
        self.assertEqual(len(data_calls(self.fake)), self.base_calls + 2)
        w = self.assert_review("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")
        self.assertIn("totalRecords=20", w["status_reason"])
        # the honest review state: nothing from this window is exported
        a = col.cmd_audit(self.ctx)
        if a["status"] == "PASS":
            self.assertEqual(a["normalisation"]["records_in"], 0)
        shutil.rmtree(self.ctx.profile.processed_dir, ignore_errors=True)   # so a refused export is observable
        # the state the defective code produced (VERIFIED_COMPLETE, 11 records) is rejected everywhere
        self.forge_complete(2, 11)
        self.assert_rejected("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")
        self.assertEqual(self.deep_resume()["revalidated"]["broken"], 1)
        self.assertNotEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    # ----- B. control
    def test_control_20_advertised_20_received(self):
        self.invalidate()
        self.refetch()                                          # the fake serves 10, 10, then the no-data EOF
        w = self.windows()[0]
        self.assertEqual((w["status"], w["record_count"]), ("VERIFIED_COMPLETE", 20), w["status_reason"])
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "PASS")
        self.assertEqual(a["normalisation"]["records_in"], 20)             # no page counted twice
        self.assertEqual(self.deep_resume()["revalidated"]["broken"], 0)
        v = col.cmd_verify(self.ctx)
        cons = v["pagination_constraints"][self.wid]
        self.assertEqual((cons["total_pages"], cons["total_records"]), (2, 20))
        self.assertEqual(len(cons["sources"]), 1)
        self.assertEqual(cons["sources"][0]["page"], 0)

    # ----- C. regressions
    def test_removed_receipt_metadata_then_refetch(self):
        self.sql("UPDATE pages SET pagination_meta_json='{}' WHERE window_id=?", self.wid)
        self.invalidate()
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
        self.assert_review("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")

    def test_removed_receipt_row_then_refetch(self):
        self.sql("DELETE FROM pages WHERE window_id=?", self.wid)
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
        self.assert_review("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")

    def test_corrupted_receipt_then_refetch(self):
        self.sql("UPDATE pages SET record_count=99 WHERE window_id=?", self.wid)
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:11]))
        self.assert_review("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")

    def test_restart_after_the_first_refetched_page(self):
        self.invalidate()
        out = self.refetch(ok_body(self.recs[:10]), max_requests=1)
        self.assertEqual(out["requests_this_invocation"], 1)
        self.assertNotEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        self.fake.push(ok_body(self.recs[10:11]))
        col.cmd_collect(self.ctx, "resume", None, {}, None, False)
        self.assert_review("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")

    def test_partial_collection_then_resume_completes_when_all_records_arrive(self):
        self.invalidate()
        self.refetch(ok_body(self.recs[:10]), max_requests=1)
        col.cmd_collect(self.ctx, "resume", None, {}, None, False)        # the fake serves page 1 and the EOF
        w = self.windows()[0]
        self.assertEqual((w["status"], w["record_count"]), ("VERIFIED_COMPLETE", 20), w["status_reason"])
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_contradictory_total_records(self):
        """Source shrinking: the new response advertises 11 and delivers 11; the archive said 20."""
        self.invalidate()
        self.refetch(ok_body(self.recs[:10], totalPages=2, totalRecords=11),
                     ok_body(self.recs[10:11], totalPages=2, totalRecords=11))
        self.assert_review("PAGINATION_ADVERTISED_CONFLICT")
        self.forge_complete(2, 11)
        self.assert_rejected("PAGINATION_ADVERTISED_CONFLICT")

    def test_contradictory_total_pages(self):
        self.invalidate()
        self.refetch(ok_body(self.recs[:10], totalPages=3), ok_body(self.recs[10:20], totalPages=3),
                     ok_body(self.extra[:1], totalPages=3))
        self.assert_review("PAGINATION_ADVERTISED_CONFLICT")
        self.forge_complete(3, 21)
        self.assert_rejected("PAGINATION_ADVERTISED_CONFLICT")

    def test_source_growing(self):
        self.invalidate()
        self.refetch(ok_body(self.recs[:10], totalPages=3, totalRecords=25),
                     ok_body(self.recs[10:20], totalPages=3, totalRecords=25),
                     ok_body(self.extra, totalPages=3, totalRecords=25))
        self.assert_review("PAGINATION_ADVERTISED_CONFLICT")

    def test_more_records_than_previously_advertised(self):
        self.invalidate()
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[10:20]), ok_body(self.extra))
        self.assert_review()
        self.forge_complete(3, 25)
        self.assert_rejected("PREVIOUSLY_ADVERTISED")

    def test_more_pages_than_previously_advertised(self):
        """Only totalPages was advertised: a re-fetch delivering more pages is not complete either."""
        recs = series(21, date(2024, 1, 3))
        self.make({KEY: recs})
        self.plan()
        self.wid = self.windows()[0]["window_id"]
        self.fake.push(ok_body(recs[:5], totalPages=2))
        self.collect()
        self.assert_review("PAGINATION_PAGES_MISSING")
        self.invalidate()
        self.refetch()                                     # the fake now serves 10, 10, 1 without metadata
        self.assert_review("PAGINATION_PREVIOUSLY_ADVERTISED")
        self.forge_complete(3, 21)
        self.assert_rejected("PAGINATION_PREVIOUSLY_ADVERTISED")

    def test_missing_advertised_page(self):
        self.invalidate()
        self.refetch(ok_body(self.recs[:10]), NO_DATA)
        self.assert_review("PAGINATION_PREVIOUSLY_ADVERTISED")

    def test_requeue_after_invalidation_with_empty_refetch(self):
        """The window can also not become VERIFIED_EMPTY against an archived advertisement."""
        self.invalidate()
        self.refetch(NO_DATA, NO_DATA)
        self.assertNotEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")
        self.assert_review()

    def test_repeated_page_body_does_not_split_away_the_requirement(self):
        self.invalidate()
        self.refetch(ok_body(self.recs[:10]), ok_body(self.recs[:10]))
        self.assert_review()
        self.assertEqual(len(self.windows()), 1)                 # no child windows that would lose the total

    def test_duplicate_page_evidence_is_rejected(self):
        self.invalidate()
        self.refetch()
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        with self.cp() as cp:
            p0 = dict(cp.con.execute("SELECT * FROM pages WHERE window_id=? AND page=0 AND validation_status='VALID'",
                                     (self.wid,)).fetchone())
        self.sql("UPDATE pages SET attempt_uid=?, body_rel=?, body_sha256=?, meta_rel=?, meta_sha256=?, "
                 "page_signature=? WHERE window_id=? AND page=1",
                 p0["attempt_uid"], p0["body_rel"], p0["body_sha256"], p0["meta_rel"], p0["meta_sha256"],
                 p0["page_signature"], self.wid)
        self.assert_rejected()

    def test_constraints_are_rebuilt_from_the_archive_alone(self):
        self.sql("DELETE FROM pages WHERE window_id=?", self.wid)
        with self.cp() as cp:
            cons = advertised_constraints(cp, self.ctx.archive(), self.wid, self.page_size)
        self.assertEqual((cons.total_pages, cons.total_records), (2, 20))
        self.assertIsNone(cons.conflict())
        self.assertIsNotNone(cons.end_problem(2, 11))
        self.assertIsNone(cons.end_problem(2, 20))


if __name__ == "__main__":
    unittest.main()
