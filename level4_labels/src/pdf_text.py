"""Page text of official PDFs via the already-installed xpdf ``pdftotext`` (no new Python dependency).

Each page is converted on its own (``-f N -l N``) in table mode, so every extracted line keeps its page number.
Text is cached per document under text_dir/<doc_id>/page_NNNN.txt; the cache is keyed by the document sha256.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path


FORMAT = 2          # cache format: 2 = LF line endings (1 wrote CR CR LF on Windows)


def find_tool(candidates: list[str]) -> str | None:
    for c in candidates:
        p = shutil.which(c) or (c if Path(c).is_file() else None)
        if p:
            return p
    return None


def tool_version(tool: str) -> str:
    r = subprocess.run([tool, "-v"], capture_output=True, text=True)
    return (r.stderr or r.stdout).splitlines()[0].strip() if (r.stderr or r.stdout) else "unknown"


def page_count(tool: str, pdf: Path) -> int | None:
    info = shutil.which("pdfinfo") or str(Path(tool).with_name("pdfinfo.exe"))
    if Path(info).is_file() or shutil.which("pdfinfo"):
        r = subprocess.run([info, str(pdf)], capture_output=True, text=True, errors="replace")
        m = re.search(r"Pages:\s+(\d+)", r.stdout)
        if m:
            return int(m.group(1))
    # fall back: convert whole file once and count form feeds
    r = subprocess.run([tool, "-q", "-table", str(pdf), "-"], capture_output=True)
    return r.stdout.count(b"\f") or None


def extract_pages(tool: str, mode: str, pdf: Path, sha: str, out_dir: Path) -> list[str]:
    """Returns the text of each page (index 0 = page 1)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = out_dir / "_source.json"
    if stamp.is_file():
        s = json.loads(stamp.read_text(encoding="utf-8"))
        if s.get("sha256") == sha and s.get("mode") == mode and s.get("format") == FORMAT:
            return [(out_dir / f"page_{i:04d}.txt").read_text(encoding="utf-8") for i in range(1, s["pages"] + 1)]
    for old in out_dir.glob("page_*.txt"):
        old.unlink()
    r = subprocess.run([tool, "-q", mode, "-enc", "UTF-8", str(pdf), "-"], capture_output=True)
    # pdftotext writes CRLF on Windows: keep LF only, so cached line numbers equal the PDF text lines
    pages = r.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n").split("\f")
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    for i, t in enumerate(pages, 1):
        (out_dir / f"page_{i:04d}.txt").write_text(t, encoding="utf-8", newline="\n")
    stamp.write_text(json.dumps({"sha256": sha, "mode": mode, "format": FORMAT, "pages": len(pages), "tool": tool,
                                 "tool_version": tool_version(tool)}, indent=1), encoding="utf-8")
    return pages
