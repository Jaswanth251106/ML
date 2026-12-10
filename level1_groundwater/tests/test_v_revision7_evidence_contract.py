"""V. M2 Revision 7: one evidence-integrity contract for execution, requeue, recovery, resume, verify and export.

Codex's review of Revision 6 (``docs/milestone_reports/M2_Revision6_independent_r6_codex_20261203053709.md``)
reproduced four defects:

A. ARCHIVED REQUIREMENTS DISAPPEARED. Two archived HTTP 200 envelopes stated ``totalRecords=20`` but were not
   recognised (a new top-level field ``sourceRevision``) or carried an empty data list. Totals were only read
   from OK/EMPTY envelopes, so requeue lost the requirement and an 11-record re-fetch was exported.
B. A MUTABLE PAGE SIZE CREATED A FALSE COMPLETION. An 11-record page was fetched at size 11, the run was
   interrupted, ``windows.page_size`` became 12, and resume read the full page as a short, terminal one:
   VERIFIED_COMPLETE without a request, 11 rows exported.
C. A SIDECAR FROM ANOTHER ATTEMPT WAS ACCEPTED. A copy of a sidecar under a new attempt ID (HTTP 503) was
   promoted to a ledger row: the ledger was charged for a transmission that never happened and verify passed.
D. DEEP RESUME MISSED A DUPLICATE ARCHIVE. A second copy of an attempt's sidecar (another kind folder,
   different body) failed verify but deep resume left the window VERIFIED_COMPLETE.

All tests are offline: temporary checkpoints and archives under ``logs/m2test_*`` and a scripted fake transport.
Exported CSV files are read from disk. No original checkpoint or historical dataset is touched.
"""
from __future__ import annotations

import json
import shutil
import unittest
from datetime import date
from unittest import mock

from level1_groundwater.src import collector as col
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.evidence import (ARCHIVE_CLAIM_CONFLICT, LEDGER_ARCHIVE_CONFLICT,
                                             NO_ADVERTISED_REQUIREMENT, ADVERTISED_REQUIREMENT,
                                             REQUEST_IDENTITY_CONFLICT, REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE,
                                             WINDOW_IDENTITY_CONFLICT, pagination_assertion)
from level1_groundwater.src.transport import RawResponse

from .fakes import data_calls, series
from .helpers import KEY
from .test_u_ledger_archive_reconciliation import Base, ok_body

TWENTY = {"totalPages": 2, "totalRecords": 20}
NO_COOLDOWN = {"network": {"uncertain_attempt_cooldown_sec": 0}}


class V(Base):
    # ----------------------------------------------------------------- fixtures and probes
    def start(self, n=20, data_n=None, overrides=None):
        """A window whose source holds ``data_n`` records (default ``n``) of a series of ``n``."""
        self.recs = series(n + 5, date(2024, 1, 3))[:n]
        self.make({KEY: self.recs[:data_n if data_n is not None else n]}, overrides=overrides)
        self.plan()
        self.wid = self.windows()[0]["window_id"]

    def status(self):
        return self.windows()[0]["status"]

    def used(self) -> int:
        with self.cp() as cp:
            return cp.requests_used()

    def data_attempts(self) -> list[dict]:
        with self.cp() as cp:
            return [dict(r) for r in cp.con.execute("SELECT * FROM attempts WHERE kind='data' ORDER BY attempt_id")]

    def requeue(self, *bodies):
        self.fresh()
        return self.refetch(*bodies)

    def assert_charges_traceable(self):
        """Every charged data attempt is a request the fake transport received (no fictional transmissions)."""
        self.assertEqual(len(self.data_attempts()), len(data_calls(self.fake)),
                         [(a["attempt_uid"], a["classification"]) for a in self.data_attempts()])

    def assert_fails_closed(self, *, refetch_records=None, rounds=2):
        """Requeue/resume (and deep resume) never certify; verify/audit never export an incomplete window."""
        for _ in range(rounds):
            if refetch_records is not None:
                self.fake.data = {KEY: refetch_records}
            self.requeue()
            self.assertNotEqual(self.status(), "VERIFIED_COMPLETE", self.windows()[0]["status_reason"])
            self.deep_resume()
            self.assertNotEqual(self.status(), "VERIFIED_COMPLETE")
        self.assertNotIn("VERIFIED_COMPLETE", self.history())
        shutil.rmtree(self.ctx.profile.processed_dir, ignore_errors=True)
        col.cmd_verify(self.ctx)
        col.cmd_audit(self.ctx)
        self.assertEqual(self.csv_rows(), [])    # nothing certified: no row of this window in any CSV

    def files(self) -> set[str]:
        root = self.ctx.archive().root
        return {p.relative_to(root).as_posix() for p in (root / "responses").rglob("*") if p.is_file()}


# ============================================================================ A. archived requirements
class ArchivedRequirementTests(V, unittest.TestCase):
    def test_a_assertion_extraction_is_independent_of_acceptance(self):
        cases = {
            "recognised OK": (ok_body([{"x": 1}], **TWENTY), "ASSERTED", {"totalPages": 2, "totalRecords": 20}),
            "200 with empty data": (ok_body([], **TWENTY), "ASSERTED", {"totalPages": 2, "totalRecords": 20}),
            "new top-level field": (ok_body([], sourceRevision=1, **TWENTY), "UNVERIFIABLE",
                                    {"totalPages": 2, "totalRecords": 20}),
            "new field, no totals": (ok_body([], sourceRevision=1), "UNVERIFIABLE", {}),
            "mistyped total": (ok_body([], totalRecords="20"), "UNVERIFIABLE", {}),
            "live contract": (ok_body([{"x": 1}]), "NONE", {}),
            "no-data envelope": ({"statusCode": 500, "message": "No data found for the given criteria.", "data": []},
                                 "NONE", {}),
        }
        for name, (body, kind, meta) in cases.items():
            with self.subTest(name):
                k, m, _ = pagination_assertion(json.dumps(body).encode())
                self.assertEqual((k, m), (kind, meta))
        dup = b'{"statusCode":200,"message":"ok","data":[],"totalRecords":20,"totalRecords":11}'
        self.assertEqual(pagination_assertion(dup)[0], "UNVERIFIABLE")          # contradictory totals: never dropped
        self.assertEqual(pagination_assertion(b"\xff broken")[0], "NONE")        # nothing legible stated

    def test_a_unrecognised_envelope_requirement_survives_requeue_resume_and_refetch(self):
        self.start(20, data_n=11)
        self.fake.push(ok_body(self.recs[:5], sourceRevision=1, **TWENTY))
        self.collect()
        self.assertEqual(self.status(), "REVIEW_REQUIRED")
        sent = len(data_calls(self.fake))
        self.assert_fails_closed()
        self.assertEqual(len(data_calls(self.fake)), sent)                         # blocked before any request
        w = self.windows()[0]
        self.assertEqual(w["last_error_category"], REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE, w["status_reason"])
        cons = self.constraint()
        self.assertEqual(cons.requirement_status, REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE)
        self.assertEqual(cons.total_records, 20)                                   # readable totals kept as well
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["pagination_constraints"][self.wid]["requirement_status"],
                         REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE)
        self.assertTrue(any(REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE in x for x in v["warnings"]), v["warnings"])

    def test_a_empty_data_envelope_requirement_survives_requeue_and_blocks_11_of_20(self):
        self.start(20, data_n=11)
        self.fake.push(ok_body([], **TWENTY))
        self.collect()
        self.assertEqual(self.status(), "REVIEW_REQUIRED")
        self.assert_fails_closed()
        self.assertEqual(self.windows()[0]["last_error_category"], "PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED")
        self.assertEqual(self.constraint().total_records, 20)

    def test_a_two_archived_200s_one_recognised_one_contradictory_then_11_records(self):
        self.start(20, data_n=11)
        self.fake.push(ok_body(self.recs[:5], **TWENTY))                          # recognised: 20
        self.collect()
        self.invalidate()
        self.requeue(ok_body([], totalPages=2, totalRecords=11))                  # unaccepted, but states 11
        self.assertEqual(self.status(), "REVIEW_REQUIRED")
        self.assert_fails_closed()
        self.assertEqual(self.windows()[0]["last_error_category"], "PAGINATION_ADVERTISED_CONFLICT")
        self.assertIn("20", self.constraint().conflict()[1])
        self.assertIn("11", self.constraint().conflict()[1])

    def test_a_two_archived_200s_both_unrecognised_then_11_records(self):
        self.start(20, data_n=11)
        self.fake.push(ok_body(self.recs[:5], **TWENTY))
        self.collect()
        self.invalidate()
        self.requeue(ok_body(self.recs[:5], sourceRevision=2, **TWENTY))
        self.assert_fails_closed()
        cons = self.constraint()
        self.assertEqual(cons.requirement_status, REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE)
        self.assertEqual(len(cons.sources), 2)                                     # both archived statements kept

    def test_a_undecodable_contradiction_is_caught_by_the_completion_gate(self):
        self.start(20, data_n=11)
        dup = RawResponse(200, [("Content-Type", "application/json")],
                          b'{"statusCode":200,"message":"ok","data":[],"totalRecords":20,"totalRecords":11}', 5)
        self.fake.push(dup)                                                        # retried (invalid JSON), then 10 + 1
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]),
                         ("REVIEW_REQUIRED", REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE), w["status_reason"])
        self.assert_fails_closed()

    def test_a_genuine_20_record_completion_with_consistent_evidence_completes(self):
        self.start(20)
        self.fake.push(ok_body(self.recs[:10], **TWENTY), ok_body(self.recs[10:20], **TWENTY))
        self.collect()
        self.assertEqual(self.status(), "VERIFIED_COMPLETE", self.windows()[0]["status_reason"])
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")
        self.assertEqual(col.cmd_audit(self.ctx)["status"], "PASS")
        self.assertEqual(len(self.csv_rows()), 20)
        self.assertEqual(self.constraint().requirement_status, ADVERTISED_REQUIREMENT)
        self.deep_resume()
        self.assertEqual(self.status(), "VERIFIED_COMPLETE")

    def test_a_requirement_recovered_after_an_unaccepted_envelope_then_a_full_refetch_completes(self):
        self.start(20)
        self.fake.push(ok_body([], **TWENTY))                                      # undocumented, but legible: 20
        self.collect()
        self.assertEqual(self.status(), "REVIEW_REQUIRED")
        self.requeue()                                                             # source now serves all 20
        self.assertEqual(self.status(), "VERIFIED_COMPLETE", self.windows()[0]["status_reason"])
        self.assertEqual(col.cmd_audit(self.ctx)["status"], "PASS")
        self.assertEqual(len(self.csv_rows()), 20)


# ============================================================================ B. planned identity
class PlannedIdentityTests(V, unittest.TestCase):
    def interrupted(self, size_from, size_to, n=20):
        self.page_size = size_from
        self.start(n)
        self.collect(max_requests=1)
        self.assertEqual(self.status(), "PARTIAL")
        with self.cp() as cp:
            self.receipt0 = dict(cp.pages_of(self.wid)[0])
        self.sql("UPDATE windows SET page_size=? WHERE window_id=?", size_to, self.wid)

    def check_blocked_without_request(self, category=WINDOW_IDENTITY_CONFLICT):
        sent = len(data_calls(self.fake))
        self.fresh()
        self.collect(command="resume", requeue=True)
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", category), w["status_reason"])
        self.assertEqual(len(data_calls(self.fake)), sent)                         # no unexpected request
        self.assertEqual(dict(self.receipt(0)), self.receipt0)                     # evidence preserved, not reset
        self.assert_fails_closed()
        self.assertEqual(len(data_calls(self.fake)), sent)

    def test_b_page_size_11_to_12_after_interruption(self):
        self.interrupted(11, 12)
        self.check_blocked_without_request()

    def test_b_page_size_12_to_11_after_interruption(self):
        self.interrupted(12, 11)
        self.check_blocked_without_request()

    def test_b_page_size_change_on_a_completed_window_is_found_by_every_path(self):
        self.page_size = 11
        self.start(11)
        self.collect()
        self.assertEqual(self.status(), "VERIFIED_COMPLETE")
        self.sql("UPDATE windows SET page_size=12 WHERE window_id=?", self.wid)
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        self.assertTrue(any(WINDOW_IDENTITY_CONFLICT in i for i in v["issues"]), v["issues"])
        self.assertTrue(col.cmd_audit(self.ctx)["export"].startswith("REFUSED"))
        self.fresh()
        out = self.collect(command="resume")                                       # structural resume, no --revalidate
        self.assertEqual(out["revalidated"]["broken"], 1)
        self.assertEqual(self.status(), "REVIEW_REQUIRED")

    def test_b_restart_after_interrupted_pagination_without_change_completes(self):
        self.start(25)
        self.collect(max_requests=1)
        self.assertEqual(self.status(), "PARTIAL")
        self.fresh()
        self.collect(command="resume")
        self.assertEqual(self.status(), "VERIFIED_COMPLETE")
        self.assertEqual(len(data_calls(self.fake)), 3)                            # page 0 reused, pages 1 and 2 sent
        self.assertEqual(col.cmd_audit(self.ctx)["status"], "PASS")
        self.assertEqual(len(self.csv_rows()), 25)

    def test_b_requeue_with_changed_request_parameters(self):
        changes = {
            "district": ("UPDATE windows SET district_name='SALEM' WHERE window_id=?", WINDOW_IDENTITY_CONFLICT),
            "end date": ("UPDATE windows SET api_enddate='2024-01-15' WHERE window_id=?", WINDOW_IDENTITY_CONFLICT),
            "ledger query": ("UPDATE attempts SET query_json='{\"page\": \"0\", \"size\": \"12\"}' WHERE window_id=?",
                             LEDGER_ARCHIVE_CONFLICT),
        }
        for name, (q, category) in changes.items():
            with self.subTest(name):
                self.start(20, data_n=11)
                self.fake.push(ok_body(self.recs[:5], **TWENTY))
                self.collect()
                self.receipt0 = dict(self.receipt(0))
                self.sql(q, self.wid)
                self.check_blocked_without_request(category)

    def test_b_archived_request_that_is_not_the_planned_request(self):
        """A sidecar whose request was for another page/size (all checksums re-signed) is never judged as this page."""
        from .helpers import rewrite_sidecar
        self.start(11)
        self.collect()
        uid = self.receipt(0)["attempt_uid"]

        def other_size(side):
            side["request"]["query"]["size"] = "12"
        rewrite_sidecar(self.ctx, uid, other_size)
        self.sql("UPDATE attempts SET query_json=? WHERE attempt_uid=?",
                 json.dumps({**json.loads(self.data_attempts()[0]["query_json"]), "size": "12"}, sort_keys=True), uid)
        v = col.cmd_verify(self.ctx)
        self.assertTrue(any(REQUEST_IDENTITY_CONFLICT in i for i in v["issues"]), v["issues"])
        self.deep_resume()
        self.assertEqual(self.status(), "REVIEW_REQUIRED")

    def test_b_page_count_and_record_count_contradictions(self):
        for name, meta in {"pages vs records": {"totalPages": 3, "totalRecords": 20},
                           "two record totals": {"totalRecords": 20, "totalElements": 21}}.items():
            with self.subTest(name):
                self.start(20)
                self.fake.push(ok_body(self.recs[:10], **meta))
                self.collect()
                self.assertEqual(self.status(), "REVIEW_REQUIRED")
                self.assert_fails_closed()

    def test_b_missing_source_totals_is_no_requirement_and_completes(self):
        self.start(25)
        self.collect()
        self.assertEqual(self.status(), "VERIFIED_COMPLETE")
        self.assertEqual(self.constraint().requirement_status, NO_ADVERTISED_REQUIREMENT)
        self.assertEqual(col.cmd_audit(self.ctx)["status"], "PASS")
        self.assertEqual(len(self.csv_rows()), 25)

    def test_b_valid_final_short_page_with_consistent_totals_completes(self):
        self.start(15)
        meta = {"totalPages": 2, "totalRecords": 15}
        self.fake.push(ok_body(self.recs[:10], **meta), ok_body(self.recs[10:15], **meta))
        self.collect()
        self.assertEqual(self.status(), "VERIFIED_COMPLETE", self.windows()[0]["status_reason"])
        self.assertEqual(col.cmd_audit(self.ctx)["status"], "PASS")
        self.assertEqual(len(self.csv_rows()), 15)


# ============================================================================ C. attempts, sidecars, accounting
class AttemptIntegrityTests(V, unittest.TestCase):
    def completed(self, n=11):
        self.start(n, overrides=NO_COOLDOWN)
        self.collect()
        self.assertEqual(self.status(), "VERIFIED_COMPLETE")
        self.att = self.data_attempts()[0]
        self.arch = self.ctx.archive()
        self.meta_p = self.arch.resolve(self.att["meta_rel"])
        self.side = json.loads(self.meta_p.read_bytes())

    def plant(self, path, side):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(side), encoding="utf-8")

    def rejected_count(self) -> int:
        with self.cp() as cp:
            return cp.con.execute("SELECT COUNT(*) FROM errors WHERE category='ARCHIVE_ORPHAN_REJECTED'").fetchone()[0]

    def check_rejected_orphan(self, needle=None, window_blocked=True):
        before_used, before_files = self.used(), self.files()
        sent = len(data_calls(self.fake))
        self.fresh()
        out = self.deep_resume()
        self.assertEqual(out["recovery"]["ledger"]["unrecorded_sidecars"], 0)    # never promoted
        self.assertEqual(self.used(), before_used)                                 # never charged
        self.assertEqual(len(data_calls(self.fake)), sent)
        self.assertEqual(self.files(), before_files)                               # nothing deleted
        if window_blocked:
            self.assertEqual(self.status(), "REVIEW_REQUIRED")
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        if needle:
            self.assertTrue(any(needle in i for i in v["issues"]), v["issues"])
        self.assertTrue(col.cmd_audit(self.ctx)["export"].startswith("REFUSED"))
        n = self.rejected_count()
        self.assertGreater(n, 0)
        self.assert_charges_traceable()
        self.fresh()
        self.deep_resume()                                                         # survives restart, recorded once
        self.assertEqual(self.rejected_count(), n)
        self.assertEqual(self.used(), before_used)

    def test_c_codex_sidecar_copy_under_a_new_valid_id_with_503(self):
        self.completed()
        s = dict(self.side, attempt_uid="20261203T123456_abcdefabcdef", http_status=503)
        self.plant(self.meta_p.with_name(s["attempt_uid"] + ".meta.json"), s)
        self.check_rejected_orphan()

    def test_c_sidecar_from_another_window(self):
        self.completed()
        other = "0" * 24
        s = dict(self.side, attempt_uid="20261203T123456_abcdefabcde0", window_id=other)
        self.plant(self.arch.root / "responses" / "data" / other / (s["attempt_uid"] + ".meta.json"), s)
        self.check_rejected_orphan("not referenced", window_blocked=False)

    def test_c_duplicate_attempt_ids_in_two_folders(self):
        self.completed()
        s = dict(self.side, attempt_uid="20261203T123456_abcdefabcde1")
        body = self.arch.resolve(self.att["body_rel"]).read_bytes()
        for kind in ("data", "copy"):
            d = self.arch.root / "responses" / kind / self.wid
            d.mkdir(parents=True, exist_ok=True)
            (d / (s["attempt_uid"] + ".body")).write_bytes(body)
            self.plant(d / (s["attempt_uid"] + ".meta.json"),
                       dict(s, kind=kind, body_file=f"responses/{kind}/{self.wid}/{s['attempt_uid']}.body"))
        self.check_rejected_orphan()

    def test_c_body_without_a_sidecar(self):
        self.completed()
        self.arch.resolve(self.att["body_rel"]).with_name("20261203T123456_abcdefabcde2.body").write_bytes(b"{}")
        before = self.used()
        self.fresh()
        self.deep_resume()
        self.assertEqual(self.used(), before)
        self.assertEqual(self.status(), "REVIEW_REQUIRED")
        self.assertEqual(self.windows()[0]["last_error_category"], "ARCHIVE_EVIDENCE_BROKEN")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "FAIL")

    def test_c_re_pointed_sidecar_path(self):
        """The ledger (and receipt) point at another attempt's intact sidecar, checksums re-signed."""
        self.start(25, overrides=NO_COOLDOWN)
        self.collect()
        a0, a1 = self.data_attempts()[:2]
        for t in ("attempts", "pages"):
            self.sql(f"UPDATE {t} SET meta_rel=?, meta_sha256=? WHERE attempt_uid=?", a1["meta_rel"], a1["meta_sha256"],
                     a0["attempt_uid"])
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        self.assertTrue(any(ARCHIVE_CLAIM_CONFLICT in i for i in v["issues"]), v["issues"])
        self.deep_resume()
        self.assertEqual(self.status(), "REVIEW_REQUIRED")
        self.assert_charges_traceable()

    def test_c_missing_ledger_attempt_is_rebuilt_once_and_charged_once(self):
        self.completed(25)
        before = self.used()
        uid = self.data_attempts()[1]["attempt_uid"]
        self.sql("DELETE FROM attempts WHERE attempt_uid=?", uid)
        self.fresh()
        out = self.deep_resume()
        self.assertEqual(out["recovery"]["ledger"]["unrecorded_sidecars"], 1)    # reconciliation, not a new send
        self.assertEqual(self.used(), before)
        self.fresh()
        self.assertEqual(self.deep_resume()["recovery"]["ledger"]["unrecorded_sidecars"], 0)
        self.assertEqual(self.used(), before)
        self.assert_charges_traceable()

    def crash_after_transmission(self):
        def boom(*a, **k):
            raise KeyboardInterrupt
        with mock.patch.object(Checkpoint, "finalize_attempt", boom):
            out = self.collect()
        self.assertEqual(out["run_status"], "INTERRUPTED")
        reserved = self.data_attempts()[-1]
        self.assertEqual(reserved["classification"], "RESERVED")
        return reserved

    def test_c_crash_after_transmission_before_receipt_is_recovered_not_recharged(self):
        self.start(11, overrides=NO_COOLDOWN)
        r = self.crash_after_transmission()
        self.fresh()
        self.collect(command="resume")
        att = {a["attempt_uid"]: a for a in self.data_attempts()}
        self.assertEqual(att[r["attempt_uid"]]["classification"], "RECOVERED_OK")
        self.assertEqual(self.status(), "VERIFIED_COMPLETE")
        self.assert_charges_traceable()                                            # the recovered send counted once
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_c_crash_after_transmission_then_a_substituted_sidecar_is_not_trusted(self):
        for name, mutate in {"another attempt": lambda s: s.update(attempt_uid="20261203T000000_000000000000"),
                             "another window": lambda s: s.update(window_id="0" * 24),
                             "another page": lambda s: s.update(page=1),
                             "another body": lambda s: s.update(body_file="responses/data/x/y.body"),
                             "another request": lambda s: s["request"]["query"].update(size="12")}.items():
            with self.subTest(name):
                self.start(11, overrides=NO_COOLDOWN)
                r = self.crash_after_transmission()
                p = self.ctx.archive().paths_for("data", self.wid, r["attempt_uid"])[1]
                s = json.loads(p.read_bytes())
                mutate(s)
                p.write_text(json.dumps(s))
                self.fresh()
                self.collect(command="resume")
                att = {a["attempt_uid"]: a for a in self.data_attempts()}[r["attempt_uid"]]
                self.assertEqual(att["classification"], "UNCERTAIN")                  # charged, not "confirmed"
                self.assertNotEqual(self.status(), "VERIFIED_COMPLETE")
                self.assertTrue(p.exists())                                            # kept as evidence
                with self.cp() as cp:
                    self.assertTrue(cp.con.execute("SELECT 1 FROM errors WHERE category='ARCHIVE_SIDECAR_REJECTED' "
                                                   "AND attempt_uid=?", (r["attempt_uid"],)).fetchone())
                self.assert_charges_traceable()
                self.assertEqual(self.csv_rows(), [])

    def test_c_crash_before_transmission_completes_stays_charged(self):
        self.start(5, overrides=NO_COOLDOWN)

        def crash(_req):
            raise KeyboardInterrupt
        self.fake.push(crash)
        out = self.collect()
        self.assertEqual(out["run_status"], "INTERRUPTED")
        uid = self.data_attempts()[-1]["attempt_uid"]
        self.fresh()
        self.collect(command="resume")
        att = {a["attempt_uid"]: a for a in self.data_attempts()}
        self.assertEqual(att[uid]["classification"], "UNCERTAIN")                  # reserve-before-send: still charged
        self.assertEqual(self.status(), "VERIFIED_COMPLETE")
        self.assertEqual(self.used(), 2)
        self.assert_charges_traceable()


# ============================================================================ D. archive claims, one contract
class ArchiveClaimTests(V, unittest.TestCase):
    def two_claims(self):
        """Codex finding 4: a second copy of an attempt (another kind folder) with a different, advertising body."""
        self.start(11)
        self.collect()
        r = self.receipt(0)
        arch = self.ctx.archive()
        side = json.loads(arch.resolve(r["meta_rel"]).read_bytes())
        d = arch.root / "responses" / "extra" / self.wid
        d.mkdir(parents=True)
        body = json.dumps(ok_body(self.recs[:5], **TWENTY)).encode()
        (d / (r["attempt_uid"] + ".body")).write_bytes(body)
        import hashlib
        side.update(body_file=f"responses/extra/{self.wid}/{r['attempt_uid']}.body",
                    body_sha256=hashlib.sha256(body).hexdigest())
        (d / (r["attempt_uid"] + ".meta.json")).write_text(json.dumps(side))

    def test_d_duplicate_archive_conflict_is_consistent_everywhere_and_survives_restart(self):
        self.two_claims()
        files = self.files()
        v = col.cmd_verify(self.ctx)
        self.assertTrue(any(ARCHIVE_CLAIM_CONFLICT in i for i in v["issues"]), v["issues"])
        out = self.deep_resume()
        self.assertEqual(out["revalidated"]["broken"], 1)
        w = self.windows()[0]
        self.assertEqual(w["status"], "REVIEW_REQUIRED")
        self.assertIn(ARCHIVE_CLAIM_CONFLICT, w["status_reason"])
        sent = len(data_calls(self.fake))
        for _ in range(2):                                                         # requeue + restart: still blocked
            self.requeue()
            w = self.windows()[0]
            self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", ARCHIVE_CLAIM_CONFLICT))
        self.assertEqual(len(data_calls(self.fake)), sent)
        self.assertEqual(self.files(), files)                                      # no automatic deletion
        self.assertTrue(col.cmd_audit(self.ctx)["export"].startswith("REFUSED"))
        self.assertEqual(self.csv_rows(), [])

    def test_d_executor_and_deep_resume_and_verify_report_the_same_codes(self):
        """One contract: each tamper is blocked by the executor, deep resume and verify with the same code."""
        tampers = {
            "copy in another kind folder": (self.two_claims, ARCHIVE_CLAIM_CONFLICT),
        }
        for name, (make, code) in tampers.items():
            with self.subTest(name):
                make()
                v = col.cmd_verify(self.ctx)
                self.assertIn(code, v["windows_with_evidence_issues"][self.wid])
                self.deep_resume()
                self.assertIn(code, self.windows()[0]["last_error_detail"])
                self.requeue()
                self.assertEqual(self.windows()[0]["last_error_category"], code)


# ============================================================================ combinations
class CombinedFaultTests(V, unittest.TestCase):
    def test_e_page_size_change_plus_unrecognised_envelope(self):
        self.page_size = 11
        self.start(20, data_n=11)
        self.fake.push(ok_body(self.recs[:11], sourceRevision=1, **TWENTY))
        self.collect()
        self.sql("UPDATE windows SET page_size=12 WHERE window_id=?", self.wid)
        self.assert_fails_closed()
        cons = self.constraint()
        self.assertEqual({p["code"] for p in cons.problems} >= {WINDOW_IDENTITY_CONFLICT,
                                                                 REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE}, True)

    def test_e_orphan_copy_plus_duplicate_claim_plus_ledger_status_change(self):
        self.start(20, data_n=11)
        self.fake.push(ok_body(self.recs[:5], **TWENTY))
        self.collect()
        uid = self.receipt(0)["attempt_uid"]
        arch = self.ctx.archive()
        m = arch.resolve(self.receipt(0)["meta_rel"])
        side = json.loads(m.read_bytes())
        (m.with_name("20261203T123456_abcdefabcde3.meta.json")
         .write_text(json.dumps(dict(side, attempt_uid="20261203T123456_abcdefabcde3", http_status=503))))
        self.invalidate()
        self.sql("UPDATE attempts SET http_status=503 WHERE attempt_uid=?", uid)
        before = self.used()
        self.assert_fails_closed(refetch_records=self.recs[:11])
        self.assertEqual(self.used(), before)
        self.assertEqual(self.constraint().total_records, 20)

    def test_e_three_codex_11_of_20_false_exports_on_fresh_fixtures(self):
        """window-size, new-envelope and empty-envelope, exactly as Codex built them, all fail closed."""
        for case in ("window-size", "new-envelope", "empty-envelope"):
            with self.subTest(case):
                allrec = series(20, date(2024, 1, 7))
                self.page_size = 11 if case == "window-size" else 10
                short = case != "window-size"
                self.make({KEY: allrec[:11] if short else allrec})
                self.plan()
                self.wid = self.windows()[0]["window_id"]
                if short:
                    adv = dict(statusCode=200, message="Data fetched successfully", data=allrec[:5], totalPages=2,
                               totalRecords=20)
                    if case == "new-envelope":
                        adv["sourceRevision"] = 1
                    else:
                        adv["data"] = []
                    self.fake.push(adv)
                self.collect(max_requests=1 if case == "window-size" else None)
                if case == "window-size":
                    self.sql("UPDATE windows SET page_size=12 WHERE window_id=?", self.wid)
                self.fresh()
                self.collect(command="resume", requeue=short)
                self.assertNotEqual(self.status(), "VERIFIED_COMPLETE")
                shutil.rmtree(self.ctx.profile.processed_dir, ignore_errors=True)
                col.cmd_audit(self.ctx)
                self.assertEqual(self.csv_rows(), [])
                self.deep_resume()
                self.assertNotEqual(self.status(), "VERIFIED_COMPLETE")


if __name__ == "__main__":
    unittest.main()
