"""Offline tests of the nationwide label extension (level4_labels/nationwide). No network; temporary fixtures.

Run: .venv\\Scripts\\python.exe -B -m unittest level4_labels.tests.test_nationwide -v
"""
from __future__ import annotations

import csv
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from level4_labels.nationwide import extract, geography, inventory, list_parser, merge, states  # noqa: E402
from level4_labels.nationwide.download import Downloader  # noqa: E402
from level4_labels.nationwide.registry import Registry  # noqa: E402
from level4_labels.src.assessment_extractor import norm_category  # noqa: E402

CFG = json.loads((ROOT / "config/label_nationwide_config.json").read_text(encoding="utf-8"))


def page(*rows: str) -> str:
    head = "S. No.  State                District          Assessment Unit Name  Categorization\n\n"
    return head + "\n\n".join(rows) + "\n"


class StateIdentity(unittest.TestCase):
    def test_lgd_names_and_listed_spellings(self):
        self.assertEqual(states.match_state("Orissa")["name"], "Odisha")
        self.assertEqual(states.match_state("Chhatisgarh")["name"], "Chhattisgarh")
        self.assertEqual(states.match_state("Lakshdweep")["name"], "Lakshadweep")
        self.assertEqual(states.match_state("Andaman & Nicobar Isl")["name"], "Andaman And Nicobar Islands")
        self.assertEqual(states.match_state("Tamil  Nadu")["lgd_code"], 33)

    def test_historical_ut_flagged_not_relabelled(self):
        m = states.match_state("Daman & Diu")
        self.assertEqual(m["lgd_code"], 38)
        self.assertIn("HISTORICAL_UT_MERGED_2020", m["flags"])

    def test_no_similarity_guessing(self):
        self.assertIsNone(states.match_state("Tamil Nadu Safe"))
        self.assertIsNone(states.match_state("Rajastan Nagar"))


class CategoryNormalization(unittest.TestCase):
    def test_spellings_codes_and_saline(self):
        self.assertEqual(norm_category("over-exploited"), "Over-Exploited")
        self.assertEqual(norm_category("Semi_Critical"), "Semi-Critical")
        self.assertEqual(norm_category("OE"), "Over-Exploited")
        self.assertEqual(norm_category("salinity"), "Saline")
        self.assertEqual(norm_category("Saline"), "Saline")          # kept as its own designation
        self.assertIsNone(norm_category("poor quality"))             # never guessed


class ListParser(unittest.TestCase):
    def test_rows_all_states_and_provenance(self):
        t = page("1       Gujarat          Ahmedabad         Bavla                 Over-Exploited",
                 "2       Kerala           Idukki            Adimali               safe")
        recs, unres = list_parser.parse_list_page(t, 7, {"doc_id": "X"})
        self.assertEqual([(r["state"], r["official_category"], r["page"]) for r in recs],
                         [("Gujarat", "Over-Exploited", 7), ("Kerala", "Safe", 7)])
        self.assertEqual(recs[0]["line_no"], 3)
        self.assertEqual(unres, [])

    def test_wrapped_state_continues_and_district_not_absorbed(self):
        t = page("14       Andaman And      Nicobar            Bampooka Island       Safe",
                 "         Nicobar Islands",
                 "15       Andaman And      Nicobar            Car Nicobar Island    Safe",
                 "         Nicobar Islands")
        recs, _ = list_parser.parse_list_page(t, 1, {"doc_id": "X"})
        self.assertEqual({(r["state"], r["district"]) for r in recs}, {("Andaman And Nicobar Islands", "Nicobar")})
        self.assertTrue(all("WRAPPED_STATE" in r["flags"] for r in recs))

    def test_multiline_unit_name(self):
        t = page("1       Rajasthan        Sawai Madhopur    Chauth Ka             Safe",
                 "                                           Barwara",
                 "2       Rajasthan        Bundi             Hindoli               Critical")
        recs, _ = list_parser.parse_list_page(t, 1, {"doc_id": "X"})
        self.assertEqual(recs[0]["assessment_unit_name"], "Chauth Ka Barwara")
        self.assertIn("WRAPPED_UNIT", recs[0]["flags"])

    def test_glued_category_split_and_flagged(self):
        normal = [f"{i}    Andhra  Pradesh  East Godavari  UNIT{i:<16} safe" for i in range(4, 9)]
        t = page("1    Andhra  Pradesh  East Godavari  GANDEPALLE           safe",
                 "2    Andhra  Pradesh  East Godavari  PRATHIPADU (EAST GODAVAsafe",
                 "3    Andhra  Pradesh  East Godavari  SRI AVADHUTHA KASINAYANsemi-critical", *normal)
        recs, _ = list_parser.parse_list_page(t, 1, {"doc_id": "X"})
        self.assertEqual(recs[1]["assessment_unit_name"], "PRATHIPADU (EAST GODAVA")
        self.assertEqual(recs[2]["official_category"], "Semi-Critical")
        for r in recs[1:3]:
            self.assertIn("CATEGORY_SPLIT_FROM_NAME_CELL", r["flags"])
            self.assertIn("UNIT_NAME_TRUNCATED_IN_SOURCE", r["flags"])
        self.assertNotIn("CATEGORY_SPLIT_FROM_NAME_CELL", recs[0]["flags"])

    def test_unrecognised_state_kept_unresolved(self):
        t = page("1       Gujarat          Ahmedabad         Bavla                 Safe",
                 "2       Atlantis         Somewhere         Unit                  Safe")
        recs, unres = list_parser.parse_list_page(t, 1, {"doc_id": "X"})
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[1]["status"], "UNRESOLVED")
        self.assertEqual(unres[0]["kind"], "STATE_NOT_RECOGNISED")

    def test_page_continuation_documents(self):
        p1 = page("1       Gujarat          Ahmedabad         Bavla                 Safe")
        p2 = "S. No.  State    District   Assessment Unit Name  Categorization\n\n" \
             "2       Gujarat          Ahmedabad         Dholka                Critical\n"
        recs, _ = list_parser.parse_list_document([p1, p2], {"doc_id": "X"})
        self.assertEqual([(r["page"], r["assessment_unit_name"]) for r in recs], [(1, "Bavla"), (2, "Dholka")])


class StatewiseSummary(unittest.TestCase):
    TABLE = ("CATEGORIZATION OF BLOCKS/ MANDALS/ TALUKAS IN INDIA (2024)\n"
             "S.No.  State/Union Territories  No. of   Safe   Semi-Critical   Critical   Over-Exploited   Saline\n"
             "                     States           Nos.   %      Nos.   %      Nos.   %     Nos.  %      Nos.   %\n"
             "2      Arunachal Pradesh        42      42     100\n"
             "4      Bihar                    535     473    88.41  49     9.16   9     1.68   4     0.75\n"
             "       Dadra and Nagar\n"
             "31     Haveli and Daman and     3                                                       3     100\n"
             "       Diu\n"
             "       Daman & Diu              2       1      50.00                                    1     50.00\n")

    def test_integer_percent_wrapped_name_and_serial_less_row(self):
        rows = extract.parse_statewise_summary([self.TABLE], {"doc_id": "N"}, 2024)
        by = {r["state_original"]: r for r in rows}
        self.assertEqual(by["Arunachal Pradesh"]["count_Safe"], 42)
        self.assertEqual(by["Bihar"]["total_assessed_units"], 535)
        self.assertEqual(sum(by["Bihar"][f"count_{c}"] for c in merge.CATS), 535)
        self.assertIn("Dadra and Nagar Haveli and Daman and Diu", by)
        self.assertIn("Daman & Diu", by)
        self.assertTrue(all(r["state"] for r in rows))


class Inventory(unittest.TestCase):
    def test_classification(self):
        self.assertEqual(inventory.classify("Block wise GWRA Table 2017")[0], "national_blockwise_categorization")
        self.assertEqual(inventory.classify("Dynamic Ground Water Resources of Kerala, 2025")[0], "state_report")
        self.assertEqual(inventory.classify("Dynamic Ground Water Resources, 2025 Sikkim")[0], "state_leaflet")
        self.assertEqual(inventory.classify("Ground Water Estimation Methodology - 1997")[0], "methodology")
        self.assertEqual(inventory.classify("Summary on status of dynamic ground water resources of Goa")[0],
                         "state_summary")
        self.assertEqual(inventory.title_state("DYNAMIC GROUND WATER RESOURCES OF UT OF DAMAN, DIU AND DADRA NAGAR "
                                               "HAVELI 2024"), "The Dadra And Nagar Haveli And Daman And Diu")
        self.assertIsNone(inventory.title_year("DYNAMIC GROUND WATER RESOURCES OF CHANDIGARH (UT)"))

    def test_real_inventory_keeps_m6_documents_unrequested(self):
        docs = inventory.build(ROOT, CFG)
        m6 = [d for d in docs if d["origin"] == "M6_EXISTING"]
        self.assertEqual(len(m6), 25)
        self.assertTrue(all(d["plan_status"] == "EXISTING" for d in m6))
        self.assertEqual(len({d["doc_id"] for d in docs}), len(docs))


class FakeResponse(io.BytesIO):
    def __init__(self, body, status=200, url="https://cgwb.gov.in/x.pdf"):
        super().__init__(body)
        self.status, self._url = status, url
        self.headers = {"content-type": "application/pdf"}

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class Downloads(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.reg = Registry(self.tmp / "ck.sqlite")
        self.calls = []
        for d in ("A", "B", "C"):
            self.reg.upsert_document(d, resource_url=f"https://cgwb.gov.in/cgwbpnm/download/{d}", title=d,
                                     plan_status="DOWNLOAD", priority=1)
        net = dict(CFG["network"], min_seconds_between_requests=0, max_attempts=2)
        self.dl = Downloader(net, dict(CFG["plan"], min_free_disk_gb=0), self.reg, self.tmp, self.tmp / "raw",
                             opener=self.opener)
        self.responses = {}

    def tearDown(self):
        self.reg.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def opener(self, req, timeout):
        self.calls.append(req.full_url)
        r = self.responses[req.full_url.rsplit("/", 1)[1]]
        if isinstance(r, Exception):
            raise r
        return FakeResponse(r)

    def test_resume_verified_not_requested_again(self):
        self.responses = {"A": b"%PDF-1.4 a", "B": OSError("reset")}
        import level4_labels.nationwide.download as dlmod
        orig = dlmod.time.sleep
        dlmod.time.sleep = lambda s: None
        try:
            self.assertEqual(self.dl.fetch("A"), "VERIFIED")
            self.assertEqual(self.dl.fetch("B"), "FAILED")
            self.assertFalse((self.tmp / "raw/B/download.part").exists())     # no half file kept
            self.responses["B"] = b"%PDF-1.4 b"
            self.assertEqual(self.dl.fetch("B"), "VERIFIED")                    # resumed on the next run
            n = len(self.calls)
            self.assertEqual(self.dl.fetch("A"), "PRESENT_UNCHANGED")
            self.assertEqual(len(self.calls), n)                                # no request for a verified file
        finally:
            dlmod.time.sleep = orig

    def test_duplicate_file_detected_by_hash(self):
        self.responses = {"A": b"%PDF-1.4 same", "C": b"%PDF-1.4 same"}
        self.dl.fetch("A")
        self.assertEqual(self.dl.fetch("C"), "DUPLICATE_FILE")
        self.assertEqual(self.reg.document("C")["duplicate_of"], "A")

    def test_access_refusal_recorded_never_retried(self):
        self.responses = {"A": urllib.error.HTTPError("u", 403, "Forbidden", {}, None)}
        self.assertEqual(self.dl.fetch("A"), "ACCESS_REFUSED")
        self.assertEqual(self.dl.fetch("A"), "ACCESS_REFUSED")
        self.assertEqual(len(self.calls), 1)

    def test_not_a_document_and_foreign_host(self):
        self.responses = {"A": b"<html>login</html>"}
        self.assertEqual(self.dl.fetch("A"), "NOT_A_DOCUMENT")
        self.reg.upsert_document("B", resource_url="https://example.org/x.pdf")
        self.assertEqual(self.dl.fetch("B"), "NOT_ALLOWED_HOST")


class Checkpoint(unittest.TestCase):
    def test_reextraction_replaces_not_appends(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            reg = Registry(tmp / "c.sqlite")
            recs = [{"source_record_id": "D:p1:l1", "x": 1}, {"source_record_id": "D:p1:l3", "x": 2}]
            reg.replace_records("D", recs, [{"page": 1, "kind": "K"}])
            reg.replace_records("D", recs, [{"page": 1, "kind": "K"}])
            self.assertEqual(len(reg.records("D")), 2)
            self.assertEqual(len(reg.unresolved()), 1)
            reg.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_lock_refuses_live_writer_and_takes_over_stale(self):
        from level4_labels import collect_nationwide_labels as cli
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / cli.LOCK).write_text(str(os.getpid()))
            with self.assertRaises(SystemExit):
                cli.acquire_lock(tmp)
            (tmp / cli.LOCK).write_text("999999")                    # no such process
            lock = cli.acquire_lock(tmp)
            self.assertEqual(lock.read_text(), str(os.getpid()))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Geography(unittest.TestCase):
    def test_district_identity_rules(self):
        root = str(ROOT)
        if not geography.lgd_districts(root).get(21):
            self.skipTest("LGD archive not present")
        v = geography.district_identity(root, 21, "BALANGIR")
        self.assertEqual(v["district_identity_status"], "IDENTITY_VERIFIED")
        self.assertEqual(geography.district_identity(root, 21, "JAGATSINGHPUR")["district_identity_status"],
                         "IDENTITY_CANDIDATE")                       # LGD 'Jagatsinghapur': spelling variant
        # LGD spells Cuttack 'Kataka': a transliteration is not guessed
        self.assertEqual(geography.district_identity(root, 21, "CUTTACK")["district_identity_status"], "UNRESOLVED")
        self.assertEqual(geography.district_identity(root, 21, "Nowhere District")["district_identity_status"],
                         "UNRESOLVED")
        self.assertEqual(geography.district_identity(root, None, "X")["district_identity_status"], "UNRESOLVED")


def rec(rid, doc, year, state, district, unit, cat, kind="national_blockwise_categorization", origin="NATIONWIDE",
        flags=None):
    return {"rid": rid, "origin": origin, "doc_id": doc, "kind": kind, "year": year, "state": state,
            "state_lgd_code": states.match_state(state)["lgd_code"], "state_original": state, "district": district,
            "unit": unit, "unit_type": None, "cat_orig": cat, "cat": cat, "soe": None, "page": 1, "line": 1,
            "row_ref": "p1", "flags": list(flags or []), "status": "EXTRACTED", "original_record": "",
            "method": "", "m6_dup": "", "correction_ids": "", "source_url": "", "sha256": "", "publication": "",
            "unit_id": None, "unit_id_type": None, "m7": {}}


class SeriesAndUnitSystems(unittest.TestCase):
    def test_unit_set_change_starts_new_series(self):
        recs = [rec(f"a{i}", "L20", 2020, "Tamil Nadu", "D", f"FIRKA{i}", "Safe") for i in range(10)]
        recs += [rec(f"b{i}", "L22", 2022, "Tamil Nadu", "D", f"FIRKA{i}", "Safe") for i in range(10)]
        recs += [rec(f"c{i}", "L23", 2023, "Tamil Nadu", "D", f"TALUK{i}", "Safe") for i in range(3)]
        recs += [rec("h", "L17", 2017, "Tamil Nadu", "D", "FIRKA1", "Safe")]
        merge.assign_series(recs, CFG)
        self.assertEqual({r["series"] for r in recs if r["year"] in (2020, 2022)}, {"CGWB_NATIONAL_LIST[2020-2022]"})
        self.assertEqual({r["series"] for r in recs if r["year"] == 2023}, {"CGWB_NATIONAL_LIST[2023]"})
        self.assertEqual(recs[-1]["series"], "CGWB_NATIONAL_LIST_HISTORICAL[2017]")
        self.assertEqual(recs[-1]["cohort"], "HISTORICAL")

    def test_different_unit_system_not_compared(self):
        recs = [rec(f"n{i}", "L", 2024, "Tamil Nadu", "D", f"TALUK{i}", "Safe") for i in range(5)]
        recs += [rec(f"s{i}", "S", 2024, "Tamil Nadu", "D", f"FIRKA{i}", "Safe", kind="state_report")
                 for i in range(20)]
        merge.assign_series(recs, CFG)
        systems, _ = merge.unit_systems(recs, CFG)
        self.assertFalse(systems[("Tamil Nadu", 2024)])


class MergeBuild(unittest.TestCase):
    """merge.build on a temporary project root (empty M6 baseline, synthetic nationwide records)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        base = self.tmp / "baseline.csv"
        with open(ROOT / CFG["storage"]["m6_baseline"], encoding="utf-8") as fh:
            hdr = next(csv.reader(fh))
        base.write_text(",".join(hdr) + "\n", encoding="utf-8")
        self.cfg = json.loads(json.dumps(CFG))
        self.cfg["storage"].update({"m6_baseline": str(base), "m7_mapping_readiness": str(self.tmp / "none.csv"),
                                    "processed_dir": str(self.tmp / "out"), "audit_dir": str(self.tmp / "audit")})
        self.reg = Registry(self.tmp / "ck.sqlite")

    def tearDown(self):
        self.reg.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add_doc(self, doc_id, kind, year, coverage, records):
        self.reg.upsert_document(doc_id, kind=kind, assessment_year=year, coverage=coverage, origin="CGWB_CATALOGUE",
                                 title=doc_id, plan_status="DOWNLOAD", priority=1, source_url="u", sha256="s")
        out = []
        for i, (st, d, u, c) in enumerate(records, 1):
            sm = states.match_state(st)
            out.append({"source_record_id": f"{doc_id}:p1:l{i}", "doc_id": doc_id, "page": 1, "line_no": i,
                        "state": sm["name"], "state_lgd_code": sm["lgd_code"], "state_original": st, "district": d,
                        "assessment_unit_name": u, "category_original": c, "official_category": c, "flags": [],
                        "status": "EXTRACTED", "assessment_year": year, "original_record": f"{d} {u} {c}"})
        self.reg.replace_records(doc_id, out, [])

    def build(self, summary=None):
        audit = self.tmp / "audit"
        audit.mkdir(exist_ok=True)
        (audit / "_statewise_summaries.json").write_text(json.dumps(summary or {}), encoding="utf-8")
        merge.build(self.reg, self.cfg, self.tmp, log=lambda *a: None)
        with open(self.tmp / "out/corrected_labels.csv", encoding="utf-8") as fh:
            return {r["record_id"]: r for r in csv.DictReader(fh)}

    @staticmethod
    def summ(doc, year, state, **counts):
        row = {"doc_id": doc, "assessment_year": year, "page": 1, "line_no": 1, "state_original": state,
               "state": state, "total_assessed_units": sum(counts.values()), "flags": [], "original_record": ""}
        row.update({f"count_{c}": counts.get(c.replace("-", "_"), 0) for c in merge.CATS})
        return row

    def test_national_and_state_publication_deduplicated(self):
        self.add_doc("NL", "national_blockwise_categorization", 2024, "India",
                     [("Gujarat", "Kutch", "Anjar", "Safe"), ("Gujarat", "Kutch", "Bhuj", "Critical")])
        self.add_doc("SR", "state_report", 2024, "Gujarat",
                     [("Gujarat", "KUTCH", "ANJAR", "Safe"), ("Gujarat", "KUTCH", "BHUJ", "Critical")])
        out = self.build({"N": [self.summ("N", 2024, "Gujarat", Safe=1, Critical=1)]})
        self.assertEqual(out["NL:p1:l1"]["duplicate_group_id"], out["SR:p1:l1"]["duplicate_group_id"])
        self.assertEqual(sorted(r["primary_record"] for r in out.values()), ["NO", "NO", "YES", "YES"])
        self.assertEqual(out["SR:p1:l1"]["primary_record"], "YES")            # precedence: state report

    def test_conflict_held_out_and_same_name_other_district_not_grouped(self):
        self.add_doc("NL", "national_blockwise_categorization", 2024, "India",
                     [("Kerala", "Idukki", "Adimali", "Safe"), ("Kerala", "Ernakulam", "Adimali", "Critical"),
                      ("Kerala", "Idukki", "Adimali", "Critical")])
        out = self.build()
        self.assertEqual(out["NL:p1:l1"]["validation_status"], "CONFLICT_UNRESOLVED")
        self.assertEqual(out["NL:p1:l3"]["validation_status"], "CONFLICT_UNRESOLVED")
        self.assertNotEqual(out["NL:p1:l2"]["duplicate_group_id"], out["NL:p1:l1"]["duplicate_group_id"])
        self.assertEqual(out["NL:p1:l2"]["primary_record"], "YES")
        with open(self.tmp / "out/training_candidate_labels.csv", encoding="utf-8") as fh:
            self.assertNotIn("NL:p1:l1", fh.read())

    def test_unreconciled_state_report_never_a_second_primary(self):
        self.add_doc("NL", "national_blockwise_categorization", 2025, "India",
                     [("Bihar", "Gaya", "Bodh Gaya", "Safe"), ("Bihar", "Gaya", "Tekari", "Safe")])
        self.add_doc("SR", "state_report", 2025, "Bihar", [("Bihar", "GAYA DIST", "BODHGAYA BLOCK", "Critical")])
        out = self.build({"N": [self.summ("N", 2025, "Bihar", Safe=2)]})
        self.assertEqual(out["SR:p1:l1"]["primary_record"], "NO")
        self.assertTrue(out["SR:p1:l1"]["primary_eligibility"].startswith("NOT_ELIGIBLE"))
        self.assertEqual(out["NL:p1:l1"]["validation_status"], "VERIFIED_RECONCILED")
        self.assertEqual(out["NL:p1:l1"]["primary_record"], "YES")

    def test_reconciliation_failure_blocks_training_export(self):
        self.add_doc("NL", "national_blockwise_categorization", 2023, "India",
                     [("Assam", "Barpeta", "Chenga", "Semi-Critical")])
        out = self.build({"N": [self.summ("N", 2023, "Assam", Safe=1)]})
        self.assertEqual(out["NL:p1:l1"]["validation_status"], "EXTRACTED_NOT_RECONCILED")
        with open(self.tmp / "out/training_candidate_labels.csv", encoding="utf-8") as fh:
            self.assertEqual(len(fh.read().strip().splitlines()), 1)           # header only

    def test_historical_kept_separate_and_missing_years_reported(self):
        self.add_doc("NL17", "national_blockwise_categorization", 2017, "India", [("Goa", "North Goa", "Bardez", "Safe")])
        self.add_doc("NL24", "national_blockwise_categorization", 2024, "India", [("Goa", "North Goa", "Bardez", "Safe")])
        out = self.build()
        self.assertEqual(out["NL17:p1:l1"]["cohort"], "HISTORICAL")
        self.assertNotEqual(out["NL17:p1:l1"]["duplicate_group_id"], out["NL24:p1:l1"]["duplicate_group_id"])
        with open(self.tmp / "out/historical_labels.csv", encoding="utf-8") as fh:
            self.assertIn("NL17:p1:l1", fh.read())
        with open(self.tmp / "out/state_year_coverage.csv", encoding="utf-8") as fh:
            cov = list(csv.DictReader(fh))
        goa = {r["assessment_year"]: r["coverage_status"] for r in cov if r["state"] == "Goa"}
        self.assertEqual(goa["2024"], "COVERED")
        self.assertEqual(len([r for r in cov if r["state"] == "Kerala" and r["coverage_status"] == "COVERED"]), 0)


class RealDataRegression(unittest.TestCase):
    """Read-only checks against the project's own files (skipped when absent)."""

    def test_nationwide_parser_reproduces_m6_four_state_rows(self):
        ck = ROOT / "data/checkpoints/groundwater_labels.sqlite"
        tdir = ROOT / CFG["storage"]["m6_text_dir"] / "CGWB-BLOCK-2025"
        if not ck.is_file() or not tdir.is_dir():
            self.skipTest("M6 data not present")
        pages = extract.load_pages(tdir)
        recs, _ = list_parser.parse_list_document(pages, {"doc_id": "CGWB-BLOCK-2025"})
        mine = {(r["page"], r["line_no"]): (r["district"], r["assessment_unit_name"], r["category_original"])
                for r in recs if r["state"] in CFG["four_states"]}
        con = sqlite3.connect(f"file:{ck.as_posix()}?mode=ro", uri=True)
        m6 = {(p, l): (d, u, c) for p, l, d, u, c in con.execute(
            "SELECT page, line_no, district, assessment_unit_name, category_original FROM records WHERE doc_id=?",
            ("CGWB-BLOCK-2025",))}
        con.close()
        self.assertEqual(mine, m6)
        self.assertEqual(len(recs), 6762)

    def test_no_collector_paths_or_hosts(self):
        src = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "level4_labels/nationwide").glob("*.py"))
        src += (ROOT / "level4_labels/collect_nationwide_labels.py").read_text(encoding="utf-8")
        for forbidden in ("groundwater.sqlite\"", "rainfall.sqlite", "et.sqlite", "level1_groundwater",
                          "level2_rainfall", "level3_evapotranspiration", "level_nwdp_bulk", "indiawris",
                          "nwdp.nwic"):
            self.assertNotIn(forbidden, src)
        self.assertEqual(set(CFG["network"]["allowed_hosts"]), {"cgwb.gov.in", "ingres.iith.ac.in"})


if __name__ == "__main__":
    unittest.main()
