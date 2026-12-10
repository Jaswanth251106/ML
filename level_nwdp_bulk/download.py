"""Streaming, resumable, integrity-checked downloads of NWDP resource files.

One file at a time. Every transfer is recorded in the checkpoint before and after it runs. Bytes go to a
``.part`` file; an interrupted transfer resumes with ``Range`` + ``If-Range`` (the server supports both). A
finished file is checked (byte count, publisher MD5 when declared, not an HTML page), hashed (SHA-256), then
moved atomically to a content-addressed path and marked read-only. A new source version gets a new path; an
earlier version is never overwritten. Only HTTPS to the configured NWDP host is allowed; redirects are not
followed.
"""
from __future__ import annotations

import ctypes
import email.utils
import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from . import checkpoint as ck
from .settings import CODE_VERSION, Settings

log = logging.getLogger("nwdp.download")


class DestinationRefused(RuntimeError):
    """Raised before any request: the URL is not HTTPS on the configured NWDP host."""


def check_url(url: str, allowed: list[str]) -> None:
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or (u.hostname or "").lower() not in {h.lower() for h in allowed} \
            or u.port not in (None, 443) or u.username or u.password:
        raise DestinationRefused(f"refused (official HTTPS host only): {url}")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass
class Response:
    status: int
    headers: dict
    stream: object          # has .read(n) and .close()


def urllib_fetch(cfg: Settings) -> Callable[[str, dict], Response]:
    """The real HTTPS fetcher (standard library, OS trust store, no redirects)."""
    import ssl
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    allowed = cfg.raw["source"]["allowed_hosts"]
    ua = cfg.raw["source"]["user_agent"]
    timeout = float(cfg.dl["timeout_seconds"])

    def fetch(url: str, headers: dict) -> Response:
        check_url(url, allowed)
        req = urllib.request.Request(url, headers={"User-Agent": ua, **headers})
        try:
            r = opener.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            return Response(e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e)
        return Response(r.status, {k.lower(): v for k, v in r.headers.items()}, r)
    return fetch


def fetch_bytes(fetch, url: str, limit: int = 200 * 1024 * 1024) -> bytes:
    r = fetch(url, {})
    try:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status} for {url}")
        out = bytearray()
        while True:
            b = r.stream.read(1 << 20)
            if not b:
                break
            out += b
            if len(out) > limit:
                raise RuntimeError("response larger than the catalogue limit")
        return bytes(out)
    finally:
        r.stream.close()


# ----------------------------------------------------------------------------------- resource limits
def free_ram_mib() -> int | None:
    if os.name != "nt":
        return None

    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS()
    m.dwLength = ctypes.sizeof(MS)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return None
    return int(m.ullAvailPhys // (1024 * 1024))


def safe_name(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._")
    return s[:120] or "resource"


def version_key(row) -> str:
    if row["md5_declared"]:
        return f"md5:{row['md5_declared']}"
    return f"size:{row['size_declared']}|modified:{row['last_modified_declared']}"


def hash_file(path: Path) -> tuple[str, str, int]:
    sha, md5, n = hashlib.sha256(), hashlib.md5(), 0
    with open(path, "rb") as fh:
        while True:
            b = fh.read(1 << 20)
            if not b:
                break
            sha.update(b)
            md5.update(b)
            n += len(b)
    return sha.hexdigest(), md5.hexdigest(), n


def looks_like_html(path: Path) -> bool:
    with open(path, "rb") as fh:
        head = fh.read(2048).lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html") or b"<head>" in head[:600]


# ----------------------------------------------------------------------------------- planning
def candidates(cp: ck.NwdpCheckpoint, kinds: list[str], priorities: list[int] | None, states: list[str] | None,
               resource_ids: list[str] | None = None):
    sql = "SELECT * FROM resources WHERE selected=1"
    rows = [r for r in cp.rows(sql + " ORDER BY priority, size_declared, resource_id")
            if r["dataset_kind"] in kinds
            and (not priorities or r["priority"] in priorities)
            and (not states or r["pilot_state"] in states or r["state_hint"] in states
                 or r["observation_type"] == "RAINFALL_DISTRICT_IMD")
            and (not resource_ids or r["resource_id"] in resource_ids)]
    return rows


def ensure_download_row(cp: ck.NwdpCheckpoint, res) -> object:
    vk = version_key(res)
    row = cp.con.execute("SELECT * FROM downloads WHERE resource_id=? AND version_key=?",
                         (res["resource_id"], vk)).fetchone()
    if row is None:
        with cp.tx() as c:
            c.execute("INSERT INTO downloads (resource_id, version_key, state, expected_size, md5_declared, "
                      "updated_utc) VALUES (?,?,?,?,?,?)",
                      (res["resource_id"], vk, ck.DL_PENDING, res["size_declared"], res["md5_declared"],
                       ck.utc_now()))
        row = cp.con.execute("SELECT * FROM downloads WHERE resource_id=? AND version_key=?",
                             (res["resource_id"], vk)).fetchone()
    return row


def recover_in_progress(cp: ck.NwdpCheckpoint) -> int:
    """A crash leaves IN_PROGRESS rows and open attempts: close them as INTERRUPTED; the .part file is kept."""
    with cp.tx() as c:
        n = c.execute("UPDATE downloads SET state=?, updated_utc=? WHERE state=?",
                      (ck.DL_PENDING, ck.utc_now(), ck.DL_IN_PROGRESS)).rowcount
        c.execute("UPDATE attempts SET outcome='INTERRUPTED', ended_utc=?, error='process ended during transfer' "
                  "WHERE outcome IS NULL", (ck.utc_now(),))
    return n


# ----------------------------------------------------------------------------------- one transfer
class Downloader:
    def __init__(self, cfg: Settings, cp: ck.NwdpCheckpoint, fetch: Callable[[str, dict], Response],
                 sleep=time.sleep, now=lambda: datetime.now(timezone.utc), disk_usage=shutil.disk_usage,
                 free_ram=free_ram_mib, progress=print):
        self.cfg, self.cp, self.fetch, self.sleep, self.now = cfg, cp, fetch, sleep, now
        self.disk_usage, self.free_ram, self.progress = disk_usage, free_ram, progress
        self.raw_dir = cfg.p("raw_dir")
        self.part_dir = self.raw_dir / "_partial"

    # --------------------------------------------------------------- preflight
    def preflight(self, need_bytes: int) -> list[str]:
        problems = []
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        du = self.disk_usage(self.raw_dir)
        reserve = int(float(self.cfg.dl["disk_reserve_gib"]) * 1024 ** 3)
        if du.free - need_bytes < reserve:
            problems.append(f"disk: {du.free / 1024 ** 3:.1f} GiB free, need {need_bytes / 1024 ** 3:.2f} GiB "
                            f"plus a reserve of {reserve / 1024 ** 3:.0f} GiB")
        ram = self.free_ram()
        if ram is not None and ram < int(self.cfg.dl["min_free_ram_mib"]):
            problems.append(f"memory: {ram} MiB free < {self.cfg.dl['min_free_ram_mib']} MiB")
        return problems

    # --------------------------------------------------------------- state helpers
    def _update(self, download_id: int, **kw) -> None:
        kw["updated_utc"] = ck.utc_now()
        cols = ", ".join(f"{k}=?" for k in kw)
        with self.cp.tx() as c:
            c.execute(f"UPDATE downloads SET {cols} WHERE download_id=?", (*kw.values(), download_id))

    def _fail(self, d, attempt_id: int, outcome: str, error: str, retry: bool, status: int | None = None,
              wait: float | None = None) -> str:
        attempts = d["attempts"] + 1
        backoff = self.cfg.dl["retry_backoff_seconds"]
        retry = retry and attempts < int(self.cfg.dl["max_attempts_per_resource"])
        nxt = None
        if retry:
            secs = wait if wait is not None else backoff[min(attempts - 1, len(backoff) - 1)]
            nxt = (self.now() + timedelta(seconds=secs)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.cp.tx() as c:
            c.execute("UPDATE attempts SET ended_utc=?, http_status=?, outcome=?, error=? WHERE attempt_id=?",
                      (ck.utc_now(), status, outcome, error[:1000], attempt_id))
        self._update(d["download_id"], state=ck.DL_FAILED, attempts=attempts, error=error[:1000],
                     retry_eligible=int(retry), next_attempt_utc=nxt)
        log.warning("resource %s: %s (%s)", d["resource_id"], outcome, error[:300])
        return outcome

    # --------------------------------------------------------------- the transfer
    def download(self, res) -> str:
        d = ensure_download_row(self.cp, res)
        if d["state"] == ck.DL_COMPLETE:
            raw = self.cfg.root / d["raw_rel"]
            if raw.is_file():
                return "SKIPPED_UNCHANGED"
            self._update(d["download_id"], state=ck.DL_PENDING, error="completed file missing; downloading again")
            d = ensure_download_row(self.cp, res)
        if d["state"] == ck.DL_REJECTED:
            return "SKIPPED_REJECTED"
        if d["state"] == ck.DL_FAILED and not d["retry_eligible"]:
            return "SKIPPED_NOT_RETRYABLE"
        if d["next_attempt_utc"] and d["next_attempt_utc"] > self.now().strftime("%Y-%m-%dT%H:%M:%SZ"):
            return "DEFERRED_UNTIL_" + d["next_attempt_utc"]
        problems = self.preflight(int(res["size_declared"] or 0))
        if problems:
            return "BLOCKED_PREFLIGHT: " + "; ".join(problems)
        self.part_dir.mkdir(parents=True, exist_ok=True)
        part = self.part_dir / f"{res['resource_id']}.{hashlib.sha256(d['version_key'].encode()).hexdigest()[:12]}.part"
        start = part.stat().st_size if part.exists() else 0
        headers = {}
        if start and d["http_etag"]:
            headers = {"Range": f"bytes={start}-", "If-Range": d["http_etag"]}
        elif start:
            start = 0
        with self.cp.tx() as c:
            aid = c.execute("INSERT INTO attempts (download_id, started_utc, range_start) VALUES (?,?,?)",
                            (d["download_id"], ck.utc_now(), start)).lastrowid
        self._update(d["download_id"], state=ck.DL_IN_PROGRESS, part_rel=part.relative_to(self.cfg.root).as_posix())
        try:
            r = self.fetch(res["url"], headers)
        except DestinationRefused as e:
            return self._fail(d, aid, "REFUSED_DESTINATION", str(e), retry=False)
        except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException) as e:
            return self._fail(d, aid, "NETWORK_ERROR", f"{type(e).__name__}: {e}", retry=True)
        received = 0
        try:
            if r.status in (429, 500, 502, 503, 504):
                ra = r.headers.get("retry-after")
                wait = float(ra) if ra and ra.isdigit() else None
                return self._fail(d, aid, f"HTTP_{r.status}", "server busy or failing", True, r.status, wait)
            if r.status == 416 and start and d["expected_size"] and start == d["expected_size"]:
                pass   # the .part file already holds every byte
            elif r.status in (401, 403):
                return self._fail(d, aid, f"HTTP_{r.status}", "access restricted (no bypass is attempted)", False,
                                  r.status)
            elif r.status == 404:
                return self._fail(d, aid, "HTTP_404", "resource not found at the catalogue URL", False, r.status)
            elif r.status not in (200, 206):
                return self._fail(d, aid, f"HTTP_{r.status}", "unexpected status", True, r.status)
            total = None
            if r.status == 206:
                m = re.match(r"bytes (\d+)-(\d+)/(\d+|\*)", r.headers.get("content-range", ""))
                if not m or int(m.group(1)) != start:
                    return self._fail(d, aid, "BAD_RANGE", f"content-range {r.headers.get('content-range')!r}",
                                      True, r.status)
                total = int(m.group(3)) if m.group(3) != "*" else None
                mode = "ab"
            elif r.status == 200:
                start, mode = 0, "wb"                       # full body (If-Range mismatch or no range): restart
                cl = r.headers.get("content-length")
                total = int(cl) if cl and cl.isdigit() else None
            else:
                mode, total = None, d["expected_size"]
            etag, lastmod = r.headers.get("etag"), r.headers.get("last-modified")
            self._update(d["download_id"], http_etag=etag, http_last_modified=lastmod,
                         expected_size=total or d["expected_size"])
            t0, last_report, chunk = time.monotonic(), 0, int(self.cfg.dl["chunk_bytes"])
            if mode:
                with open(part, mode) as fh:
                    while True:
                        b = r.stream.read(chunk)
                        if not b:
                            break
                        fh.write(b)
                        received += len(b)
                        if received - last_report >= 32 * chunk:
                            last_report = received
                            done = start + received
                            rate = received / max(time.monotonic() - t0, 1e-6)
                            self.progress(f"  {res['resource_id'][:8]} {done / 1e6:,.1f}/"
                                          f"{(total or 0) / 1e6:,.1f} MB  {rate / 1e6:.2f} MB/s")
                            with self.cp.tx() as c:
                                c.execute("UPDATE attempts SET bytes=? WHERE attempt_id=?", (received, aid))
                    fh.flush()
                    os.fsync(fh.fileno())
        except KeyboardInterrupt:
            with self.cp.tx() as c:
                c.execute("UPDATE attempts SET ended_utc=?, bytes=?, outcome='INTERRUPTED' WHERE attempt_id=?",
                          (ck.utc_now(), received, aid))
            self._update(d["download_id"], state=ck.DL_PENDING, bytes_transferred=d["bytes_transferred"] + received)
            raise
        except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException) as e:
            with self.cp.tx() as c:
                c.execute("UPDATE attempts SET bytes=? WHERE attempt_id=?", (received, aid))
            self._update(d["download_id"], bytes_transferred=d["bytes_transferred"] + received)
            d = self.cp.con.execute("SELECT * FROM downloads WHERE download_id=?", (d["download_id"],)).fetchone()
            return self._fail(d, aid, "TRANSFER_ERROR", f"{type(e).__name__}: {e} (partial file kept for resume)",
                              True)
        finally:
            try:
                r.stream.close()
            except Exception:
                pass
        with self.cp.tx() as c:
            c.execute("UPDATE attempts SET ended_utc=?, http_status=?, bytes=?, outcome='TRANSFERRED' "
                      "WHERE attempt_id=?", (ck.utc_now(), r.status, received, aid))
        self._update(d["download_id"], bytes_transferred=d["bytes_transferred"] + received)
        d = self.cp.con.execute("SELECT * FROM downloads WHERE download_id=?", (d["download_id"],)).fetchone()
        return self.finalize(res, d, part, aid)

    # --------------------------------------------------------------- verification and finalization
    def finalize(self, res, d, part: Path, aid: int) -> str:
        size = part.stat().st_size
        findings = []
        expected = d["expected_size"]
        if expected and size != expected:
            if size > expected:
                part.unlink()                                          # corrupt: start again from zero
                return self._fail(d, aid, "SIZE_MISMATCH", f"{size} bytes > expected {expected}; restarting", True)
            return self._fail(d, aid, "INCOMPLETE", f"{size} of {expected} bytes; will resume", True)
        if size == 0:
            part.unlink()
            return self._fail(d, aid, "EMPTY_FILE", "zero bytes received", True)
        if looks_like_html(part):
            qdir = self.raw_dir / "_rejected"
            qdir.mkdir(parents=True, exist_ok=True)
            part.replace(qdir / (part.name + ".html"))
            self._update(d["download_id"], state=ck.DL_REJECTED, error="an HTML page was served instead of the file",
                         retry_eligible=0)
            return "REJECTED_HTML"
        sha, md5, n = hash_file(part)
        integrity = "SIZE_ONLY"
        if d["md5_declared"]:
            if md5 == d["md5_declared"]:
                integrity = "PUBLISHER_MD5_MATCH"
            else:
                prior = d["sha256"]
                if prior and prior == sha:
                    integrity = "PUBLISHER_MD5_MISMATCH_REPRODUCIBLE"   # same bytes twice: catalogue hash is stale
                    findings.append("publisher MD5 differs from the file; two full transfers gave identical bytes")
                else:
                    self._update(d["download_id"], sha256=sha)
                    part.unlink()
                    return self._fail(d, aid, "MD5_MISMATCH", f"md5 {md5} != declared {d['md5_declared']}; "
                                      "downloading again to tell corruption from a stale catalogue hash", True)
        if res["size_declared"] and n != res["size_declared"]:
            findings.append(f"size {n} differs from the catalogue size {res['size_declared']}")
        fname = safe_name(res["url"].rsplit("/", 1)[-1] or res["resource_name"] or res["resource_id"])
        dest_dir = self.raw_dir / res["dataset_kind"] / safe_name(res["package_name"]) / res["resource_id"]
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{sha[:16]}__{fname}"
        if dest.exists():
            if hash_file(dest)[0] != sha:
                raise RuntimeError(f"content-addressed file exists with other content: {dest}")
            part.unlink()
        else:
            os.replace(part, dest)
        meta = {"source": "NWDP", "portal": self.cfg.raw["source"]["portal"], "resource_id": res["resource_id"],
                "package_name": res["package_name"], "package_title": res["package_title"],
                "organization": res["organization"], "resource_name": res["resource_name"], "url": res["url"],
                "dataset_kind": res["dataset_kind"], "observation_type": res["observation_type"],
                "retrieved_utc": ck.utc_now(), "bytes": n, "sha256": sha, "md5": md5,
                "md5_declared": d["md5_declared"], "size_declared": res["size_declared"],
                "last_modified_declared": res["last_modified_declared"], "http_etag": d["http_etag"],
                "http_last_modified": d["http_last_modified"], "integrity": integrity, "findings": findings,
                "version_key": d["version_key"], "code_version": CODE_VERSION,
                "license": json.loads(res["package_json"]).get("license_title")}
        side = dest.with_name(dest.name + ".meta.json")
        if not side.exists():
            tmp = side.with_suffix(".tmp")
            tmp.write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, side)
        for f in (dest, side):
            os.chmod(f, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)     # raw evidence is read-only
        self._update(d["download_id"], state=ck.DL_COMPLETE, final_size=n, sha256=sha, md5=md5,
                     raw_rel=dest.relative_to(self.cfg.root).as_posix(), part_rel=None,
                     retrieved_utc=meta["retrieved_utc"], error=None, integrity=integrity,
                     findings_json=json.dumps(findings), next_attempt_utc=None,
                     attempts=d["attempts"] + 1)
        with self.cp.tx() as c:
            c.execute("UPDATE attempts SET outcome='COMPLETE' WHERE attempt_id=?", (aid,))
        return "COMPLETE"


def run(cfg: Settings, cp: ck.NwdpCheckpoint, fetch, kinds, priorities=None, states=None, max_files=None,
        max_bytes=None, resource_ids=None, sleep=time.sleep, progress=print, downloader=None) -> dict:
    """Download the selected resources in priority order (smallest first within a priority)."""
    recovered = recover_in_progress(cp)
    dl = downloader or Downloader(cfg, cp, fetch, sleep=sleep, progress=progress)
    rows = candidates(cp, kinds, priorities, states, resource_ids)
    out = {"recovered_interrupted": recovered, "candidates": len(rows), "outcomes": {}, "bytes_completed": 0,
           "stopped": None}
    done_files = 0
    for res in rows:
        if max_files is not None and done_files >= max_files:
            out["stopped"] = f"--max-files {max_files} reached"
            break
        if max_bytes is not None and out["bytes_completed"] >= max_bytes:
            out["stopped"] = f"--max-bytes {max_bytes} reached"
            break
        progress(f"[{res['priority']}] {res['dataset_kind']} {res['resource_name']} "
                 f"({(res['size_declared'] or 0) / 1e6:,.1f} MB)")
        oc = dl.download(res)
        key = oc.split(":")[0] if not oc.startswith("DEFERRED") else "DEFERRED"
        out["outcomes"][key] = out["outcomes"].get(key, 0) + 1
        progress(f"   -> {oc}")
        if oc == "COMPLETE":
            done_files += 1
            out["bytes_completed"] += int(res["size_declared"] or 0)
            sleep(float(cfg.dl["pause_between_files_seconds"]))
        elif oc.startswith("BLOCKED_PREFLIGHT"):
            out["stopped"] = oc
            break
        elif oc not in ("SKIPPED_UNCHANGED", "SKIPPED_REJECTED", "SKIPPED_NOT_RETRYABLE") \
                and not oc.startswith("DEFERRED"):
            sleep(float(cfg.dl["pause_between_files_seconds"]))
    return out
