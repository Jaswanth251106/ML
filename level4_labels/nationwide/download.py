"""Paced, resumable downloads of inventoried official documents (standard library HTTP only).

* Only hosts in config network.allowed_hosts are contacted; one request at a time, at least
  min_seconds_between_requests apart.
* 401/403/404/410 are recorded as ACCESS_REFUSED / NOT_AVAILABLE and never retried or bypassed.
* The body is streamed to <file>.part and renamed only when complete, so an interrupted download leaves no file
  that could be taken as finished; the next run starts that document again.
* A document whose file still matches its stored sha256 is never requested again (VERIFIED).
* A body identical (sha256) to another inventoried document is not stored twice: DUPLICATE_FILE, duplicate_of set.
* Free disk below plan.min_free_disk_gb stops the step before the request (STOPPED_DISK_SPACE).
* A sidecar <file>.meta.json records URL, final URL, status, kept headers, bytes, sha256 and time.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .registry import Registry, utcnow

KEEP_HEADERS = ("content-type", "content-length", "last-modified", "content-disposition", "etag", "date")


class DiskSpaceLow(RuntimeError):
    pass


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Downloader:
    def __init__(self, net: dict, plan: dict, reg: Registry, root: Path, raw_dir: Path, log=print, opener=None):
        self.net, self.plan, self.reg, self.root, self.raw_dir, self.log = net, plan, reg, root, raw_dir, log
        self.opener = opener or urllib.request.urlopen
        self._last = 0.0

    def _allowed(self, url: str) -> bool:
        host = urllib.parse.urlsplit(url).hostname or ""
        return any(host == h or host.endswith("." + h) for h in self.net["allowed_hosts"])

    def _pace(self) -> None:
        wait = float(self.net["min_seconds_between_requests"]) - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def _check_disk(self) -> None:
        free_gb = shutil.disk_usage(self.raw_dir.anchor or self.root).free / 2 ** 30
        if free_gb < float(self.plan["min_free_disk_gb"]):
            raise DiskSpaceLow(f"free disk {free_gb:.1f} GiB below reserve {self.plan['min_free_disk_gb']} GiB")

    def verified(self, row) -> bool:
        fp = row["file_path"]
        return bool(fp and row["sha256"] and (self.root / fp).is_file() and sha256_file(self.root / fp) == row["sha256"])

    def fetch(self, doc_id: str) -> str:
        row = self.reg.document(doc_id)
        if row["download_status"] in ("VERIFIED", "PRESENT_M6") and self.verified(row):
            return "PRESENT_UNCHANGED"
        if row["download_status"] in ("ACCESS_REFUSED", "NOT_AVAILABLE"):
            return row["download_status"]                     # recorded refusal: never retried automatically
        url = row["resource_url"]
        if not url or not self._allowed(url):
            self.reg.upsert_document(doc_id, download_status="NOT_ALLOWED_HOST", download_error=str(url))
            return "NOT_ALLOWED_HOST"
        self._check_disk()
        ddir = self.raw_dir / doc_id
        ddir.mkdir(parents=True, exist_ok=True)
        part = ddir / "download.part"
        max_bytes = int(float(self.plan["max_document_mb"]) * 2 ** 20)
        err = None
        for attempt in range(1, int(self.net["max_attempts"]) + 1):
            self._pace()
            self.reg.upsert_document(doc_id, attempts=(row["attempts"] or 0) + attempt)
            req = urllib.request.Request(url, headers={"User-Agent": self.net["user_agent"]})
            try:
                with self.opener(req, timeout=float(self.net["timeout_sec"])) as r:
                    hdr = {k.lower(): v for k, v in r.headers.items() if k.lower() in KEEP_HEADERS}
                    h, n = hashlib.sha256(), 0
                    with open(part, "wb") as fh:
                        while True:
                            chunk = r.read(1 << 20)
                            if not chunk:
                                break
                            n += len(chunk)
                            if n > max_bytes:
                                raise ValueError(f"larger than max_document_mb {self.plan['max_document_mb']}")
                            h.update(chunk)
                            fh.write(chunk)
                    status, final = r.status, r.geturl()
                self.reg.log_request(url, status, n)
                break
            except urllib.error.HTTPError as exc:
                self.reg.log_request(url, exc.code, None, "http error")
                part.unlink(missing_ok=True)
                if exc.code in (401, 403, 404, 410):
                    st = "ACCESS_REFUSED" if exc.code in (401, 403) else "NOT_AVAILABLE"
                    self.reg.upsert_document(doc_id, http_status=exc.code, download_status=st,
                                             download_utc=utcnow(), download_error=f"HTTP {exc.code}")
                    return st
                err = exc
            except ValueError as exc:
                self.reg.log_request(url, None, None, str(exc)[:200])
                part.unlink(missing_ok=True)
                self.reg.upsert_document(doc_id, download_status="TOO_LARGE", download_error=str(exc)[:300])
                return "TOO_LARGE"
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                self.reg.log_request(url, None, None, f"{type(exc).__name__}: {exc}"[:200])
                part.unlink(missing_ok=True)
                err = exc
            time.sleep(min(60, 10 * attempt))
        else:
            self.reg.upsert_document(doc_id, download_status="FAILED", download_error=str(err)[:300],
                                     download_utc=utcnow())
            return "FAILED"
        with open(part, "rb") as fh:
            head = fh.read(1024)
        fmt = "pdf" if b"%PDF-" in head else ("xlsx" if head[:2] == b"PK" else ("xls" if head[:4] == b"\xd0\xcf\x11\xe0"
                                                                             else None))
        if fmt is None:
            part.unlink(missing_ok=True)
            self.reg.upsert_document(doc_id, http_status=status, download_status="NOT_A_DOCUMENT", download_utc=utcnow(),
                                     download_error=f"content-type {hdr.get('content-type')}")
            return "NOT_A_DOCUMENT"
        digest = h.hexdigest()
        dup = self.reg.by_sha(digest, doc_id)
        m = re.search(r'filename="?([^";]+)', hdr.get("content-disposition", ""))
        fname = re.sub(r"[^A-Za-z0-9._-]+", "_", m.group(1) if m else (Path(urllib.parse.urlsplit(final).path).name
                                                                      or f"{doc_id}.{fmt}"))
        if not fname.lower().endswith("." + fmt):
            fname += "." + fmt
        side = {"doc_id": doc_id, "pnm_id": row["pnm_id"], "title": row["title"], "issuing_organization":
                row["issuing_organization"], "source_url": row["source_url"], "requested_url": url, "final_url": final,
                "http_status": status, "headers": hdr, "bytes": n, "sha256": digest, "retrieved_utc": utcnow()}
        if dup:
            part.unlink(missing_ok=True)
            (ddir / "DUPLICATE_OF.json").write_text(json.dumps({**side, "duplicate_of": dup["doc_id"]}, indent=1,
                                                               ensure_ascii=False), encoding="utf-8")
            self.reg.upsert_document(doc_id, http_status=status, bytes=n, sha256=digest, duplicate_of=dup["doc_id"],
                                     download_status="DUPLICATE_FILE", download_utc=side["retrieved_utc"],
                                     file_format=fmt, final_url=final)
            return "DUPLICATE_FILE"
        fp = ddir / fname
        if fp.exists() and sha256_file(fp) != digest:
            fp = ddir / f"{fp.stem}_{side['retrieved_utc'][:10]}{fp.suffix}"     # changed upstream: keep both
        part.replace(fp)
        fp.with_name(fp.name + ".meta.json").write_text(json.dumps(side, indent=1, ensure_ascii=False), encoding="utf-8")
        self.reg.upsert_document(doc_id, final_url=final, file_path=str(fp.relative_to(self.root)), file_format=fmt,
                                 bytes=n, sha256=digest, http_status=status, last_modified=hdr.get("last-modified"),
                                 download_utc=side["retrieved_utc"], download_status="VERIFIED", download_error=None)
        return "VERIFIED"
