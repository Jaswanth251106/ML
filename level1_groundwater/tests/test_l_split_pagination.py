"""L. Atomic window splitting and pagination completeness (M2 correction, Codex defects 3 and 4).

Defect 3: the parent was marked SPLIT and its children were inserted in separate transactions, so
a crash could strand a SPLIT parent without (all of) its children, losing part of its range.
Defect 4: a response advertising ``totalPages=2`` with a single record was accepted as complete.

All responses are scripted in memory (``FakeWris``); nothing touches the network.
"""
from __future__ import annotations

import dataclasses
import sqlite3
import unittest
from datetime import date
from unittest import mock

from level1_groundwater.src import collector as col
from level1_groundwater.src import pagination
from level1_groundwater.src.checkpoint import Checkpoint, Window
from level1_groundwater.src.request_planner import make_window, split_window

from .fakes import NO_DATA, FakeClock, FakeWris, data_calls, series
from .helpers import KEY, TODAY, CollectorMixin


def repeat_page0(fake: FakeWris):
    """A scripted page that returns page 0's records again (unstable pagination: forces a split)."""
    def respond(req):
        return fake._data(dataclasses.replace(req, query={**req.query, "page": "0"}))
    return respond


def env(records, **meta):
    return {"statusCode": 200, "message": "Data fetched successfully", "data": records, **meta}


class SplitAtomicityTests(CollectorMixin, unittest.TestCase):
    page_size = 10

    def setup_split(self):
        self.make({KEY: series(25, date(2024, 1, 3), per_day=1)})
        self.plan()
        self.parent_id = self.windows()[0]["window_id"]
        self.fake.push(None, repeat_page0(self.fake))     # page 0 normal, page 1 repeats it

    def rows(self):
        with self.cp() as cp:
            parent = dict(cp.window(self.parent_id))
            kids = [dict(k) for k in cp.children_of(self.parent_id)]
        return parent, kids

    def assert_tiles(self, parent, kids):
        self.assertEqual(len(kids), 2)
        self.assertEqual(len({k["window_id"] for k in kids}), 2)
        self.assertEqual(kids[0]["start_date"], parent["start_date"])
        self.assertEqual(kids[-1]["end_exclusive"], parent["end_exclusive"])
        self.assertEqual(kids[0]["end_exclusive"], kids[1]["start_date"])

    def test_split_commits_parent_and_both_children_together(self):
        self.setup_split()
        out = self.collect()
        self.assertEqual(out["run_status"], "COMPLETED")
        parent, kids = self.rows()
        self.assertEqual(parent["status"], "SPLIT")
        self.assert_tiles(parent, kids)
        self.assertTrue(all(k["status"] in ("VERIFIED_COMPLETE", "VERIFIED_EMPTY") for k in kids))
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def _faulty_insert(self, after_first: bool, exc):
        original = Checkpoint.insert_windows

        def insert(cp, c, windows, run_id=None, reason="planned"):
            if not reason.startswith("child of"):
                return original(cp, c, windows, run_id, reason)
            if after_first:
                original(cp, c, windows[:1], run_id, reason)
                raise exc
            original(cp, c, windows[:1], run_id, reason)
            c.execute("INSERT INTO windows (window_id) VALUES (NULL)")   # the second insert fails half-way
            return 2
        return insert

    def test_failures_during_the_split_roll_back_everything(self):
        cases = {"before_split": None, "after_first_child": (True, sqlite3.OperationalError("disk I/O error")),
                 "during_second_child": (False, None), "interrupt_after_first_child": (True, KeyboardInterrupt())}
        for name, how in cases.items():
            with self.subTest(fault=name):
                self.setup_split()
                if how is None:
                    patch = mock.patch.object(pagination, "split_window", side_effect=sqlite3.OperationalError("boom"))
                else:
                    patch = mock.patch.object(Checkpoint, "insert_windows", self._faulty_insert(*how))
                with patch:
                    out = self.collect()
                self.assertIn(out["run_status"], ("FATAL_LOCAL_ERROR", "INTERRUPTED"))
                parent, kids = self.rows()
                self.assertNotEqual(parent["status"], "SPLIT")          # rolled back: never SPLIT without children
                self.assertEqual(kids, [])
                self.assertEqual(parent["status"], "PARTIAL")           # page 0 receipt kept, resumable
                # restart: the same instability splits cleanly this time
                self.fake.push(repeat_page0(self.fake))
                out = self.collect(command="resume")
                parent, kids = self.rows()
                self.assertEqual(parent["status"], "SPLIT")
                self.assert_tiles(parent, kids)
                self.assertEqual(out["run_status"], "COMPLETED")
                self.collect(command="resume")                          # restarting again adds nothing
                self.assertEqual(len(self.rows()[1]), 2)
                self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def _strand(self, children):
        """What the pre-correction code could leave: a SPLIT parent with only some children."""
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp:
            row = cp.window(self.parent_id)
            w = Window(**{k: row[k] for k in Window.__dataclass_fields__})
            with cp.tx() as c:
                cp.set_status(c, self.parent_id, "IN_PROGRESS", "test", None)
                cp.set_status(c, self.parent_id, "SPLIT", "test: stranded", None)
                cp.insert_windows(c, children(w), None, reason=f"child of {self.parent_id}")

    def test_stranded_parent_is_repaired_on_restart(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        self.parent_id = self.windows()[0]["window_id"]
        self._strand(lambda w: split_window(w, 1, TODAY)[:1])
        verdict = col.cmd_verify(self.ctx)
        self.assertEqual(verdict["status"], "FAIL")
        self.assertTrue(any("do not tile" in i for i in verdict["issues"]), verdict["issues"])
        out = self.collect(command="resume")
        self.assertEqual(out["recovery"]["splits"], {"repaired": 1, "review": 0})
        parent, kids = self.rows()
        self.assert_tiles(parent, kids)
        out = self.collect(command="resume")
        self.assertEqual(out["recovery"]["splits"], {"repaired": 0, "review": 0})
        self.assertEqual(len(self.rows()[1]), 2)                       # no duplicate children
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_parent_with_no_children_is_repaired(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        self.parent_id = self.windows()[0]["window_id"]
        self._strand(lambda w: [])
        verdict = col.cmd_verify(self.ctx)
        self.assertEqual(verdict["status"], "FAIL")
        self.assertTrue(any("no child windows" in i for i in verdict["issues"]))
        out = self.collect(command="resume")
        self.assertEqual(out["recovery"]["splits"]["repaired"], 1)
        self.assert_tiles(*self.rows())

    def test_children_that_cannot_tile_go_to_review(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        self.parent_id = self.windows()[0]["window_id"]
        self._strand(lambda w: [make_window(w.dataset_code, w.state_name, w.district_name, w.agency_name,
                                            date(2024, 1, 1), date(2024, 1, 10), w.page_size, TODAY,
                                            parent=w.window_id, depth=1)])
        out = self.collect(command="resume")
        self.assertEqual(out["recovery"]["splits"]["review"], 1)
        self.assertEqual(self.rows()[0]["status"], "REVIEW_REQUIRED")
        self.assertEqual(out["run_status"], "FAILED_WORK_REMAINS")


class PaginationCompletenessTests(CollectorMixin, unittest.TestCase):
    page_size = 10

    def setup_window(self, n=0):
        self.recs = series(n, date(2024, 1, 3)) if n else []
        self.clock = FakeClock()
        self.make({}, clock=self.clock)
        self.plan()

    def after_cooldown(self):
        self.clock.advance(self.ctx.cfg.network["uncertain_attempt_cooldown_sec"] + 1)

    def result(self):
        w = self.windows()[0]
        return w["status"], w["last_error_category"]

    def test_one_page(self):
        self.setup_window(5)
        self.fake.push(env(self.recs))
        self.collect()
        self.assertEqual(self.result(), ("VERIFIED_COMPLETE", None))
        self.assertEqual(len(data_calls(self.fake)), 1)

    def test_two_pages_with_consistent_metadata(self):
        self.setup_window(15)
        meta = dict(totalPages=2, totalElements=15, size=10)
        self.fake.push(env(self.recs[:10], number=0, numberOfElements=10, **meta),
                       env(self.recs[10:], number=1, numberOfElements=5, **meta))
        self.collect()
        self.assertEqual(self.result(), ("VERIFIED_COMPLETE", None))
        self.assertEqual(self.windows()[0]["record_count"], 15)
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_exact_multiple_without_metadata_needs_the_no_data_page(self):
        self.setup_window(20)
        self.fake.push(env(self.recs[:10]), env(self.recs[10:]), NO_DATA)
        self.collect()
        self.assertEqual(self.result(), ("VERIFIED_COMPLETE", None))
        self.assertEqual(len(data_calls(self.fake)), 3)

    def test_exact_multiple_ends_at_the_advertised_last_page(self):
        self.setup_window(20)
        self.fake.push(env(self.recs[:10], totalPages=2, number=0), env(self.recs[10:], totalPages=2, number=1))
        self.collect()
        self.assertEqual(self.result(), ("VERIFIED_COMPLETE", None))
        self.assertEqual(len(data_calls(self.fake)), 2)                 # no extra request past the last page
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_codex_case_total_pages_two_with_one_record(self):
        self.setup_window(1)
        self.fake.push(env(self.recs, totalPages=2))
        out = self.collect()
        self.assertEqual(self.result(), ("REVIEW_REQUIRED", "PAGINATION_PAGES_MISSING"))
        self.assertEqual(out["run_status"], "FAILED_WORK_REMAINS")

    def test_advertised_extra_page_not_delivered(self):
        self.setup_window(20)
        self.fake.push(env(self.recs[:10], totalPages=3), env(self.recs[10:], totalPages=3), NO_DATA)
        self.collect()
        self.assertEqual(self.result(), ("REVIEW_REQUIRED", "PAGINATION_PAGES_MISSING"))

    def test_missing_middle_page(self):
        self.setup_window(25)
        self.fake.push(env(self.recs[:10], number=0, totalPages=3),
                       env(self.recs[20:], number=2, totalPages=3))   # page 1 requested, page 2 served
        self.collect()
        self.assertEqual(self.result(), ("REVIEW_REQUIRED", "PAGINATION_PAGE_INDEX"))

    def test_contradictory_totals(self):
        self.setup_window(25)
        self.fake.push(env(self.recs[:10], totalElements=25), env(self.recs[10:20], totalElements=30))
        self.collect()
        self.assertEqual(self.result(), ("REVIEW_REQUIRED", "PAGINATION_METADATA_CONFLICT"))

    def test_total_records_not_matching_received(self):
        self.setup_window(15)
        self.fake.push(env(self.recs[:10], totalElements=16), env(self.recs[10:], totalElements=16))
        self.collect()
        self.assertEqual(self.result(), ("REVIEW_REQUIRED", "PAGINATION_TOTAL_MISMATCH"))

    def test_duplicate_page_reported_by_index(self):
        self.setup_window(25)
        self.fake.push(env(self.recs[:10], number=0), env(self.recs[:10], number=0))
        self.collect()
        self.assertEqual(self.result(), ("REVIEW_REQUIRED", "PAGINATION_PAGE_INDEX"))

    def test_duplicate_page_without_metadata_splits(self):
        self.setup_window(25)
        self.fake.push(env(self.recs[:10]), env(self.recs[:10]))
        self.collect(limit_windows=1)
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("SPLIT", "PAGINATION_REPEATED"))

    def test_repeated_body_splits(self):
        self.setup_window(25)
        first = FakeWris.ok(env(self.recs[:10]))
        self.fake.push(first, first)
        self.collect(limit_windows=1)
        self.assertEqual(self.windows()[0]["status"], "SPLIT")

    def test_interrupted_traversal_resumes_from_the_last_verified_page(self):
        self.setup_window(25)
        meta = dict(totalPages=3, totalElements=25)

        def die(_req):
            raise KeyboardInterrupt
        self.fake.push(env(self.recs[:10], number=0, **meta), env(self.recs[10:20], number=1, **meta), die)
        out = self.collect()
        self.assertEqual((out["run_status"], self.windows()[0]["status"]), ("INTERRUPTED", "PARTIAL"))
        sent = len(data_calls(self.fake))
        # resume (after the uncertain-attempt cooldown): only page 2 is requested; pages 0-1 come from receipts
        self.after_cooldown()
        self.fake.push(env(self.recs[20:], number=2, **meta))
        out = self.collect(command="resume")
        self.assertEqual(out["run_status"], "COMPLETED")
        new = data_calls(self.fake)[sent:]
        self.assertEqual([c.query["page"] for c in new], ["2"])
        self.assertEqual(self.windows()[0]["record_count"], 25)

    def test_earlier_metadata_is_never_replaced_on_resume(self):
        self.setup_window(25)
        meta = dict(totalPages=3, totalElements=25)

        def die(_req):
            raise KeyboardInterrupt
        self.fake.push(env(self.recs[:10], number=0, **meta), env(self.recs[10:20], number=1, **meta), die)
        self.collect()
        self.after_cooldown()
        self.fake.push(env(self.recs[20:], number=2, totalPages=4, totalElements=25))   # contradicts pages 0-1
        self.collect(command="resume")
        self.assertEqual(self.result(), ("REVIEW_REQUIRED", "PAGINATION_METADATA_CONFLICT"))


if __name__ == "__main__":
    unittest.main()
