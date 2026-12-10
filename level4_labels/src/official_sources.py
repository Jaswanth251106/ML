"""Official source discovery and download (CGWB). Standard library HTTP only; paced; resumable.

* The CGWB publications catalogue (category Resource Assessment) is read page by page and every page is archived
  under raw_dir/catalogue/. It supplies the posting date of each listed publication and lets the run report
  newer assessment publications that are not yet in the configured document list.
* A document is downloaded from its configured direct URL, or from /cgwbpnm/download/<id>. It is written to
  raw_dir/<doc_id>/<server file name> with a .meta.json sidecar (URL, HTTP status, headers kept, sha256, time).
  A document already present whose file still matches its recorded sha256 is not requested again.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .label_registry import Registry, utcnow

KEEP_HEADERS = ("content-type", "content-length", "last-modified", "content-disposition", "etag", "date")


class Fetcher:
    def __init__(self, net: dict, registry: Registry, log=print) -> None:
        self.net, self.reg, self.log = net, registry, log
        self._last = 0.0

    def get(self, url: str) -> tuple[int, dict, bytes, str]:
        host = urllib.parse.urlsplit(url).hostname or ""
        if not any(host == h or host.endswith("." + h) for h in self.net["allowed_hosts"]):
            raise ValueError(f"host not allowed: {host}")
        err = None
        for attempt in range(1, int(self.net["max_attempts"]) + 1):
            wait = float(self.net["min_seconds_between_requests"]) - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            req = urllib.request.Request(url, headers={"User-Agent": self.net["user_agent"]})
            try:
                with urllib.request.urlopen(req, timeout=float(self.net["timeout_sec"])) as r:
                    body = r.read()
                    hdr = {k.lower(): v for k, v in r.headers.items() if k.lower() in KEEP_HEADERS}
                    self.reg.log_request(url, r.status, len(body))
                    return r.status, hdr, body, r.geturl()
            except urllib.error.HTTPError as exc:
                self.reg.log_request(url, exc.code, None, "http error")
                if exc.code in (401, 403, 404, 410):
                    return exc.code, {}, b"", url               # access refused or absent: recorded, not bypassed
                err = exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                self.reg.log_request(url, None, None, f"{type(exc).__name__}: {exc}"[:200])
                err = exc
            time.sleep(min(60, 5 * attempt))
        raise RuntimeError(f"GET {url} failed after {self.net['max_attempts']} attempts: {err}")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def crawl_catalogue(cfg: dict, raw_dir: Path, fetch: Fetcher) -> list[dict]:
    """Archive and parse the CGWB 'Resource Assessment' catalogue. Returns [{pnm_id, title, posted_on, page}]."""
    out, seen = [], set()
    cdir = raw_dir / "catalogue"
    cdir.mkdir(parents=True, exist_ok=True)
    for page in range(1, int(cfg["catalogue"]["max_pages"]) + 1):
        url = cfg["catalogue"]["search_url"].format(page=page)
        status, _, body, _ = fetch.get(url)
        if status != 200:
            break
        (cdir / f"resource_assessment_page_{page:02d}.html").write_bytes(body)
        t = body.decode("utf-8", errors="replace")
        new = 0
        for m in re.finditer(r"Posted on : ([^<]+)<(.*?)publication-detail/(\d+)", t, flags=re.S):
            pid = int(m.group(3))
            if pid in seen:
                continue
            seen.add(pid)
            new += 1
            txt = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", m.group(2)))).strip()
            title = re.sub(r"\s*Download Counter.*$", "", txt)
            out.append({"pnm_id": pid, "posted_on": m.group(1).strip(), "title_and_description": title[:400],
                        "page": page})
        if not new:
            break
    (cdir / "catalogue_parsed.json").write_text(json.dumps({"retrieved_utc": utcnow(), "entries": out}, indent=1,
                                                           ensure_ascii=False), encoding="utf-8")
    return out


def download_document(doc: dict, raw_dir: Path, fetch: Fetcher, reg: Registry, cat_by_id: dict) -> str:
    """Returns the download status recorded for the document."""
    did = doc["doc_id"]
    meta = {k: doc.get(k) for k in ("pnm_id", "title", "assessment_year", "coverage", "kind")}
    meta["publisher"] = "Central Ground Water Board (CGWB), Ministry of Jal Shakti, Government of India"
    if doc.get("pnm_id") in cat_by_id:
        meta["catalogue_posted_on"] = cat_by_id[doc["pnm_id"]]["posted_on"]
    reg.upsert_document(did, **meta)
    row = reg.document(did)
    if row["file_path"] and row["sha256"] and Path(row["file_path"]).is_file() \
            and sha256_file(Path(row["file_path"])) == row["sha256"]:
        return "PRESENT_UNCHANGED"
    url = doc.get("url") or f"https://cgwb.gov.in/cgwbpnm/download/{doc['pnm_id']}"
    try:
        status, hdr, body, final = fetch.get(url)
        if status != 200 and doc.get("url") and doc.get("pnm_id"):
            url = f"https://cgwb.gov.in/cgwbpnm/download/{doc['pnm_id']}"      # documented alternative route
            status, hdr, body, final = fetch.get(url)
    except Exception as exc:  # network failure: recorded, the run continues with other documents
        reg.upsert_document(did, url=url, download_status="FAILED", download_error=str(exc)[:300],
                            retrieved_utc=utcnow())
        return "FAILED"
    if status != 200 or not body:
        reg.upsert_document(did, url=url, http_status=status, download_status="ACCESS_REFUSED" if status in (401, 403)
                            else "NOT_AVAILABLE", retrieved_utc=utcnow())
        return "ACCESS_REFUSED" if status in (401, 403) else "NOT_AVAILABLE"
    # PDF readers accept the header anywhere in the first 1024 bytes (some servers prepend whitespace)
    fmt = "pdf" if b"%PDF-" in body[:1024] else ("xlsx" if body[:2] == b"PK" else "unknown")
    if fmt == "unknown":
        reg.upsert_document(did, url=url, http_status=status, download_status="NOT_A_DOCUMENT",
                            download_error=f"content-type {hdr.get('content-type')}", retrieved_utc=utcnow())
        return "NOT_A_DOCUMENT"
    m = re.search(r'filename="?([^";]+)', hdr.get("content-disposition", ""))
    fname = m.group(1) if m else Path(urllib.parse.urlsplit(final).path).name or f"{did}.{fmt}"
    fname = re.sub(r"[^A-Za-z0-9._-]+", "_", fname)
    ddir = raw_dir / did
    ddir.mkdir(parents=True, exist_ok=True)
    fp = ddir / fname
    if fp.exists() and fp.read_bytes() != body:
        fp = ddir / f"{fp.stem}_{utcnow()[:10]}{fp.suffix}"             # changed upstream: keep both versions
    fp.write_bytes(body)
    digest = hashlib.sha256(body).hexdigest()
    side = {**meta, "doc_id": did, "requested_url": url, "final_url": final, "http_status": status, "headers": hdr,
            "bytes": len(body), "sha256": digest, "retrieved_utc": utcnow()}
    fp.with_name(fp.name + ".meta.json").write_text(json.dumps(side, indent=1, ensure_ascii=False), encoding="utf-8")
    reg.upsert_document(did, url=url, final_url=final, server_filename=fname, file_path=str(fp), file_format=fmt,
                        bytes=len(body), sha256=digest, http_status=status, last_modified=hdr.get("last-modified"),
                        retrieved_utc=side["retrieved_utc"], download_status="DOWNLOADED", download_error=None)
    return "DOWNLOADED"
