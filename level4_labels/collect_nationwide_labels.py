"""Nationwide official groundwater assessment-unit labels (extension of M6; config/label_nationwide_config.json).

Steps (each idempotent; the default runs them all and is also the resume command):
  inventory  register the M6 documents and every archived CGWB 'Resource Assessment' catalogue entry, with a plan
  catalogue  (only when named) re-crawl the CGWB catalogue; archived pages are kept, the inventory is then rebuilt
  download   download planned documents (verified files are not requested again; refusals are never bypassed)
  text       page text with the installed xpdf pdftotext (cache keyed by sha256; M6 text cache reused read only)
  extract    source observations with page/line provenance, per document (re-extraction replaces, never appends)
  merge      baseline + new records -> corrected, primary, duplicate, conflict, coverage and distribution tables

Usage (from E:\\classification):
  .\\.venv\\Scripts\\python.exe -B level4_labels\\collect_nationwide_labels.py                       all steps
  .\\.venv\\Scripts\\python.exe -B level4_labels\\collect_nationwide_labels.py --steps extract merge  offline rebuild
  .\\.venv\\Scripts\\python.exe -B level4_labels\\collect_nationwide_labels.py --steps download --max-downloads 10
  .\\.venv\\Scripts\\python.exe -B level4_labels\\collect_nationwide_labels.py --status
Network: cgwb.gov.in only (3 s apart). Reads nothing of the groundwater, rainfall, ET or NWDP collectors.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level4_labels.nationwide import inventory  # noqa: E402
from level4_labels.nationwide.registry import Registry  # noqa: E402

CONFIG = ROOT / "config" / "label_nationwide_config.json"
STEPS = ("inventory", "download", "text", "extract", "merge")
DESCRIPTIVE = ("pnm_id", "title", "issuing_organization", "kind", "assessment_year", "publication_date", "coverage",
               "origin", "source_url", "resource_url", "plan_status", "plan_reason", "priority")
LOCK = "collect_nationwide_labels.lock"


def load_cfg() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def acquire_lock(log_dir: Path):
    """One writer for the nationwide checkpoint: an exclusive lock file holding the PID."""
    lock = log_dir / LOCK
    if lock.exists():
        try:
            pid = int(lock.read_text().strip() or 0)
        except ValueError:
            pid = 0
        if pid and _alive(pid):
            raise SystemExit(f"another nationwide label run is active (PID {pid}); not starting a second writer")
        lock.unlink()
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    return lock


def _alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259                                          # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def register_inventory(reg: Registry, cfg: dict, log) -> None:
    docs = inventory.build(ROOT, cfg)
    for d in docs:
        row = reg.document(d["doc_id"])
        fields = {k: d.get(k) for k in DESCRIPTIVE}
        if d["origin"] == "M6_EXISTING" or row is None:
            fields.update({k: d.get(k) for k in ("file_path", "bytes", "sha256", "download_utc", "download_status",
                                                  "file_format") if d.get(k) is not None})
        reg.upsert_document(d["doc_id"], **fields)
    log(f"inventory: {len(docs)} documents ({sum(d['plan_status'] == 'DOWNLOAD' for d in docs)} planned downloads, "
        f"{sum(d['origin'] == 'M6_EXISTING' for d in docs)} existing M6 documents)")


def status(reg: Registry) -> int:
    rows = reg.documents()
    from collections import Counter
    print(f"checkpoint: {reg.path}")
    print("download :", dict(Counter(r["download_status"] or "-" for r in rows if r["plan_status"] != "NOT_PLANNED")))
    print("extract  :", dict(Counter(r["extraction_status"] or "-" for r in rows if r["plan_status"] != "NOT_PLANNED")))
    n = reg.con.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    print(f"records  : {n}")
    pend = [r["doc_id"] for r in rows if r["plan_status"] == "DOWNLOAD" and r["download_status"] not in
            ("VERIFIED", "DUPLICATE_FILE", "ACCESS_REFUSED", "NOT_AVAILABLE", "NOT_A_DOCUMENT", "TOO_LARGE")]
    print(f"pending downloads ({len(pend)}):", " ".join(pend[:40]) + (" ..." if len(pend) > 40 else ""))
    last = reg.con.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()
    if last:
        print(f"last run : #{last['run_id']} {last['steps']} {last['started_utc']} -> {last['ended_utc']} "
              f"{last['outcome']}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--steps", nargs="+", choices=STEPS + ("catalogue",), default=list(STEPS))
    ap.add_argument("--only", nargs="+", help="limit download/text/extract to these doc_ids")
    ap.add_argument("--max-downloads", type=int, default=None, help="stop the download step after N requests")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args(argv)
    cfg = load_cfg()
    st = cfg["storage"]
    log_dir = ROOT / st["log_dir"]
    log_dir.mkdir(parents=True, exist_ok=True)
    reg = Registry(ROOT / st["checkpoint"])
    if a.status:
        return status(reg)
    lock = acquire_lock(log_dir)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=[
        logging.FileHandler(log_dir / f"run_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout)])
    log = logging.getLogger("labels_nationwide").info
    run_id = reg.start_run(a.steps)
    outcome = "OK"
    try:
        if "catalogue" in a.steps:
            from level4_labels.src import official_sources as m6src
            base = ROOT / st["raw_dir"] / f"catalogue_crawl_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
            entries = m6src.crawl_catalogue(cfg, base, m6src.Fetcher(cfg["network"], reg, log))   # new folder:
            log(f"catalogue: {len(entries)} publications archived in {base}")                      # M6 pages untouched
        if "inventory" in a.steps or "catalogue" in a.steps:
            register_inventory(reg, cfg, log)
        docs = [r for r in reg.documents() if not a.only or r["doc_id"] in a.only]
        if "download" in a.steps:
            from level4_labels.nationwide.download import Downloader, DiskSpaceLow
            dl = Downloader(cfg["network"], cfg["plan"], reg, ROOT, ROOT / st["raw_dir"], log)
            n = 0
            for r in docs:
                if r["plan_status"] != "DOWNLOAD":
                    continue
                if a.max_downloads is not None and n >= a.max_downloads:
                    log(f"download: --max-downloads {a.max_downloads} reached")
                    break
                was = r["download_status"]
                try:
                    s = dl.fetch(r["doc_id"])
                except DiskSpaceLow as exc:
                    log(f"download stopped: {exc}")
                    outcome = "STOPPED_DISK_SPACE"
                    break
                if s != "PRESENT_UNCHANGED" and s != was:
                    n += 1
                row = reg.document(r["doc_id"])
                log(f"download {r['doc_id']} ({r['coverage']} {r['assessment_year']} {r['kind']}): {s}"
                    + (f", {row['bytes'] / 2**20:.1f} MiB" if row["bytes"] else ""))
        if "text" in a.steps or "extract" in a.steps:
            from level4_labels.nationwide import extract
            docs = [r for r in reg.documents() if not a.only or r["doc_id"] in a.only]
            if "text" in a.steps:
                extract.text_step(reg, cfg, ROOT, docs, log)
            if "extract" in a.steps:
                extract.extract_step(reg, cfg, ROOT, docs, log)
        if "merge" in a.steps:
            from level4_labels.nationwide import merge
            summary = merge.build(reg, cfg, ROOT, log)
            log("merge: " + json.dumps(summary["headline"], ensure_ascii=False))
    except BaseException as exc:
        outcome = f"ERROR {type(exc).__name__}: {exc}"[:300]
        raise
    finally:
        reg.end_run(run_id, outcome)
        reg.close()
        lock.unlink(missing_ok=True)
    return 0 if outcome == "OK" else 4


if __name__ == "__main__":
    sys.exit(main())
