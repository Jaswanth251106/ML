"""Gated OCR executor for the targeted OCR manifest. NOT authorized to run yet.

    .venv\\Scripts\\python.exe -B -m offline_followup.run_ocr --dry-run          # lists jobs only (safe)
    .venv\\Scripts\\python.exe -B -m offline_followup.run_ocr --execute --max-pages N

--execute refuses unless ALL hold:
  * config/ocr_approval.json exists with "approved": true, an approver, and tool paths (written by the operator only);
  * both tools exist inside E:/classification/tools/ocr/ (no PATH use, nothing outside the project);
  * free RAM >= 3 GiB at start and before every page (pauses the run, never the collectors).
Outputs: data/interim/ocr/<doc_id>/page_NNNN.tsv (raw OCR, kept for review) and
data/audit/offline_followup/ocr_candidates.csv (candidates compared with M6 labels; never labels).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from . import ocr_workflow as ow
from .common import OUT_REL, ROOT, load_four_state_labels, read_csv, write_csv
from .run_followup import free_ram_mib

APPROVAL = "config/ocr_approval.json"
MANIFEST = f"{OUT_REL}/ocr_priority_manifest.csv"
MIN_FREE_MIB = 3072


def gate(root: Path = ROOT, free_mib: int | None = None) -> tuple[bool, list[str], dict]:
    problems, cfg = [], {}
    p = root / APPROVAL
    if not p.is_file():
        problems.append(f"{APPROVAL} absent (operator approval required)")
    else:
        cfg = json.loads(p.read_text(encoding="utf-8"))
        if cfg.get("approved") is not True or not cfg.get("approved_by"):
            problems.append("approval file does not record approved=true and approved_by")
        for k in ("tesseract", "pdftoppm"):
            t = Path(cfg.get(k, ""))
            inside = str(t.resolve()).lower().startswith(str((root / "tools" / "ocr").resolve()).lower())
            if not t.is_file() or not inside:
                problems.append(f"{k} not found inside tools/ocr/: {t}")
    free = free_ram_mib() if free_mib is None else free_mib
    if free < MIN_FREE_MIB:
        problems.append(f"free RAM {free} MiB < {MIN_FREE_MIB} MiB")
    return not problems, problems, cfg


def jobs(root: Path = ROOT, priorities=("P1",), max_pages: int | None = None) -> list[dict]:
    out = []
    for r in read_csv(root / MANIFEST):
        if r["ocr_priority_class"] not in priorities:
            continue
        pages = ow._expand(r["scanned_table_page_ranges"] or r["page_ranges_needing_ocr"])
        for pg in pages:
            out.append({"doc": r, "page": pg})
    return out[:max_pages] if max_pages else out


def execute(root: Path, cfg: dict, todo: list[dict]) -> list[dict]:
    labels = load_four_state_labels(root)
    cands = []
    for j in todo:
        if free_ram_mib() < MIN_FREE_MIB:
            print("pausing: free RAM below threshold; rerun later (completed pages are kept)")
            break
        d, pg = j["doc"], j["page"]
        out_dir = root / "data/interim/ocr" / d["doc_id"]
        out_dir.mkdir(parents=True, exist_ok=True)
        tsv = out_dir / f"page_{pg:04d}.tsv"
        if not tsv.is_file():
            with tempfile.TemporaryDirectory(dir=root / "data/interim/ocr") as tmp:
                prefix = Path(tmp) / "pg"
                subprocess.run(ow.render_command(cfg["pdftoppm"], root / d["file_path"], pg, prefix), check=True)
                img = next(Path(tmp).glob("pg*.png"))
                subprocess.run(ow.ocr_command(cfg["tesseract"], img, out_dir / f"page_{pg:04d}"), check=True)
        lines = ow.parse_tsv(tsv.read_text(encoding="utf-8", errors="replace"))
        cands += ow.extract_candidates(lines, d, pg, "tesseract", cfg.get("tesseract_version", ""))
    rows = ow.compare_with_labels(cands, labels)
    if rows:
        write_csv(root / OUT_REL / "ocr_candidates.csv", rows, list(rows[0].keys()))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--execute", action="store_true")
    ap.add_argument("--priorities", nargs="+", default=["P1"])
    ap.add_argument("--max-pages", type=int, default=None)
    a = ap.parse_args(argv)
    todo = jobs(ROOT, tuple(a.priorities), a.max_pages)
    if a.dry_run:
        print(f"{len(todo)} page jobs; first: {[(j['doc']['doc_id'], j['page']) for j in todo[:10]]}")
        return 0
    ok, problems, cfg = gate(ROOT)
    if not ok:
        print("OCR refused:\n  " + "\n  ".join(problems))
        return 2
    rows = execute(ROOT, cfg, todo)
    print(f"{len(rows)} OCR candidates written for review (none is a label)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
