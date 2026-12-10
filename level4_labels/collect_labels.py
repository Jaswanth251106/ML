"""M6 (Level 4): official groundwater assessment label acquisition for Madhya Pradesh, Odisha, Rajasthan and
Tamil Nadu.

Steps (each idempotent; the default runs them all and is also the resume command):
  catalogue  archive and parse the CGWB 'Resource Assessment' publication catalogue
  download   download configured official documents (unchanged files are not requested again)
  text       page text through the installed xpdf pdftotext (table mode)
  extract    assessment-unit label records with page and line provenance
  report     standardized label table, partitions, unit reference, coverage and unresolved reports

Usage (from E:\\classification):
  .\\.venv\\Scripts\\python.exe -B level4_labels\\collect_labels.py            all steps (run or resume)
  .\\.venv\\Scripts\\python.exe -B level4_labels\\collect_labels.py --steps extract report   offline rebuild
  .\\.venv\\Scripts\\python.exe -B level4_labels\\collect_labels.py --status
It reads and writes nothing belonging to the groundwater, rainfall or ET collectors.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level4_labels.src import official_sources as src  # noqa: E402
from level4_labels.src import pdf_text  # noqa: E402
from level4_labels.src.label_registry import Registry  # noqa: E402

CONFIG = ROOT / "config" / "label_four_state_config.json"
STEPS = ("catalogue", "download", "text", "extract", "report")


def load_cfg() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def p(rel: str) -> Path:
    return ROOT / rel


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--steps", nargs="+", choices=STEPS, default=list(STEPS))
    ap.add_argument("--only", nargs="+", help="limit download/text/extract to these doc_ids")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args(argv)
    cfg = load_cfg()
    st = cfg["storage"]
    log_dir = p(st["log_dir"])
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[
        logging.FileHandler(log_dir / f"run_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout)])
    log = logging.getLogger("labels").info
    reg = Registry(p(st["checkpoint"]))
    if a.status:
        for d in reg.documents():
            n = reg.con.execute("SELECT COUNT(*) FROM records WHERE doc_id=?", (d["doc_id"],)).fetchone()[0]
            print(f"{d['doc_id']:<20} {d['assessment_year']} {str(d['download_status']):<18} pages {d['pages']}  "
                  f"extraction {d['extraction_status']}  records {n}")
        return 0
    docs = [d for d in cfg["documents"] if not a.only or d["doc_id"] in a.only]
    raw = p(st["raw_dir"])
    fetch = src.Fetcher(cfg["network"], reg, log)
    cat_by_id = {}
    cat_file = raw / "catalogue" / "catalogue_parsed.json"
    if "catalogue" in a.steps:
        entries = src.crawl_catalogue(cfg, raw, fetch)
        log(f"catalogue: {len(entries)} publications archived")
    if cat_file.is_file():
        cat_by_id = {e["pnm_id"]: e for e in json.loads(cat_file.read_text(encoding="utf-8"))["entries"]}
    if "download" in a.steps:
        for d in docs:
            s = src.download_document(d, raw, fetch, reg, cat_by_id)
            log(f"download {d['doc_id']}: {s}")
    if "text" in a.steps:
        tool = pdf_text.find_tool(cfg["pdf_text_tool"]["candidates"])
        if not tool:
            log("text: pdftotext not found; text and extraction steps cannot run")
            return 3
        for d in docs:
            row = reg.document(d["doc_id"])
            if not row or not row["file_path"] or row["file_format"] != "pdf":
                continue
            pages = pdf_text.extract_pages(tool, cfg["pdf_text_tool"]["mode"], Path(row["file_path"]), row["sha256"],
                                           p(st["text_dir"]) / d["doc_id"])
            nonempty = sum(1 for t in pages if t.strip())
            reg.upsert_document(d["doc_id"], pages=len(pages),
                                text_status=f"{nonempty}/{len(pages)} pages with text" + (
                                    "; scanned pages without a text layer" if nonempty < len(pages) else ""))
            log(f"text {d['doc_id']}: {len(pages)} pages, {nonempty} with text")
    if "extract" in a.steps:
        from level4_labels.src import assessment_extractor as ex
        for d in docs:
            row = reg.document(d["doc_id"])
            if not row or not row["pages"]:
                continue
            res = ex.extract_document(d, row, p(st["text_dir"]) / d["doc_id"], cfg)
            reg.replace_records(d["doc_id"], res["records"], res["unresolved"])
            reg.upsert_document(d["doc_id"], has_unit_level=res["has_unit_level"], has_categories=res["has_categories"],
                                has_soe_pct=res["has_soe_pct"], extraction_status=res["status"],
                                extraction_note=res["note"])
            log(f"extract {d['doc_id']}: {res['status']}, {len(res['records'])} records, "
                f"{len(res['unresolved'])} unresolved ({res['note'][:120]})")
    if "report" in a.steps:
        from level4_labels.src import coverage_report
        summary = coverage_report.build(reg, cfg, ROOT, cat_by_id)
        log("report: " + json.dumps(summary["totals"], ensure_ascii=False))
    reg.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
