"""Official geographic sources for M7: LGD identifiers and NIC Bharat Maps boundary layers.

Every response is stored unchanged under data/raw/geography with a .meta.json (URL, parameters, HTTP status,
headers, sha256, time). A stored response is reused on resume and never fetched again. Only the hosts in the
config allow-list are contacted, with a fixed pause between requests; HTTP refusals are recorded, never bypassed.
TLS verification is always on (see config network.tls_chain_completion).
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .georef_registry import GeoRegistry, utcnow


class AccessRefused(Exception):
    pass


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def pem_der_sha256(pem: bytes) -> str:
    body = re.search(rb"-----BEGIN CERTIFICATE-----(.+?)-----END CERTIFICATE-----", pem, re.S)
    if not body:
        raise ValueError("not a PEM certificate")
    return sha256_bytes(base64.b64decode(b"".join(body.group(1).split())))


class Fetcher:
    def __init__(self, net: dict, reg: GeoRegistry, raw_dir: Path, log=print):
        self.net, self.reg, self.raw_dir, self.log = net, reg, raw_dir, log
        self.allowed = set(net["allowed_hosts"])
        self._last = 0.0
        self.default_ctx = self._base_context()
        self.chain_ctx = None

    @staticmethod
    def _base_context() -> ssl.SSLContext:
        try:
            import certifi  # already installed with requests; no new dependency
            return ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            return ssl.create_default_context()

    def _context_for(self, host: str) -> ssl.SSLContext:
        tc = self.net.get("tls_chain_completion")
        if tc and host in tc["applies_to_hosts"]:
            if self.chain_ctx is None:
                self.chain_ctx = self._chain_completion_context(tc)
            return self.chain_ctx
        return self.default_ctx

    def _chain_completion_context(self, tc: dict) -> ssl.SSLContext:
        d = self.raw_dir / "tls"
        pem_path = d / Path(urllib.parse.urlparse(tc["url"]).path).name
        if not pem_path.is_file():
            status, headers, body, final = self._request(tc["url"], None, self.default_ctx)
            if status != 200:
                raise AccessRefused(f"chain certificate not retrievable: HTTP {status}")
            d.mkdir(parents=True, exist_ok=True)
            pem_path.write_bytes(body)
            self._write_meta(pem_path, tc["url"], None, status, headers, body, final)
        pem = pem_path.read_bytes()
        got = pem_der_sha256(pem)
        if got != tc["expected_sha256_der"]:
            raise AccessRefused(f"chain certificate fingerprint {got} differs from the configured value; refusing")
        ctx = self._base_context()
        ctx.load_verify_locations(cadata=pem.decode("ascii"))
        assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
        return ctx

    def _request(self, url: str, form: dict | None, ctx: ssl.SSLContext):
        host = urllib.parse.urlparse(url).hostname
        if host not in self.allowed:
            raise AccessRefused(f"host {host} is not in the allow-list")
        data = urllib.parse.urlencode(form).encode() if form is not None else None
        last_err = None
        for attempt in range(1, int(self.net["attempts"]) + 1):
            wait = self.net["min_interval_seconds"] - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                         headers={"User-Agent": self.net["user_agent"], "Accept": "application/json, */*"})
            try:
                with urllib.request.urlopen(req, timeout=self.net["timeout_seconds"], context=ctx) as r:
                    body = r.read()
                    out = r.status, dict(r.headers.items()), body, r.geturl()
            except urllib.error.HTTPError as e:
                out = e.code, dict(e.headers.items()) if e.headers else {}, e.read(), url
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                last_err = f"{type(e).__name__}: {e}"
                self.reg.log_request(url, form, None, None, last_err)
                time.sleep(5 * attempt)
                continue
            self.reg.log_request(url, form, out[0], sha256_bytes(out[2]), None)
            if out[0] in (401, 403, 404, 410):
                return out          # recorded; never retried around or bypassed
            if out[0] >= 500:
                last_err = f"HTTP {out[0]}"
                time.sleep(5 * attempt)
                continue
            return out
        raise ConnectionError(f"{url}: {last_err}")

    def fetch(self, resource_id: str, url: str, form: dict | None, rel_path: str) -> tuple[bytes | None, str]:
        """Stored response for a resource (fetched once). Returns (body or None, status text)."""
        path = self.raw_dir / rel_path
        done = self.reg.resource(resource_id)
        if done and done["status"] == "STORED" and path.is_file() and sha256_bytes(path.read_bytes()) == done["sha256"]:
            return path.read_bytes(), "PRESENT_UNCHANGED"
        status, headers, body, final = self._request(url, form, self._context_for(urllib.parse.urlparse(url).hostname))
        if status != 200:
            self.reg.upsert_resource(resource_id, url=url, params=json.dumps(form), status=f"HTTP_{status}",
                                     file_path=None, sha256=None, retrieved_utc=utcnow())
            return None, f"HTTP_{status}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        self._write_meta(path, url, form, status, headers, body, final)
        self.reg.upsert_resource(resource_id, url=url, params=json.dumps(form), status="STORED",
                                 file_path=path.as_posix(), sha256=sha256_bytes(body), retrieved_utc=utcnow())
        return body, "DOWNLOADED"

    @staticmethod
    def _write_meta(path: Path, url, form, status, headers, body, final):
        path.with_name(path.name + ".meta.json").write_text(json.dumps({
            "url": url, "form_parameters": form, "final_url": final, "http_status": status,
            "response_headers": headers, "bytes": len(body), "sha256": sha256_bytes(body),
            "retrieved_utc": utcnow()}, indent=1), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ LGD
def collect_lgd(f: Fetcher, cfg: dict) -> dict:
    """LGD state list, then districts per state, then sub-districts and blocks per district."""
    base, ep = cfg["lgd"]["base"], cfg["lgd"]["endpoints"]
    body, st = f.fetch("LGD:states", base + ep["states"], {}, "administrative_references/lgd/states.json")
    if body is None:
        raise AccessRefused(f"LGD state list: {st}")
    states = json.loads(body)
    out = {"states": states, "districts": {}, "subdistricts": {}, "blocks": {}}
    by_name = {s["stateNameEnglish"].strip().upper(): s for s in states}
    for s in cfg["states"]:
        rec = by_name.get(s["name"].upper())
        if rec is None:
            raise AccessRefused(f"LGD state list has no entry named {s['name']!r}")
        code = rec["stateCode"]
        b, st = f.fetch(f"LGD:districts:{code}", base + ep["districts"], {"stateCode": code},
                        f"administrative_references/lgd/districts/state_{code}.json")
        out["districts"][s["name"]] = json.loads(b) if b else []
        f.log(f"LGD districts {s['name']} ({code}): {len(out['districts'][s['name']])} [{st}]")
        for d in out["districts"][s["name"]]:
            dc = d["districtCode"]
            for kind in ("subdistricts", "blocks"):
                b, st = f.fetch(f"LGD:{kind}:{dc}", base + ep[kind], {"districtCode": dc},
                                f"administrative_references/lgd/{kind}/district_{dc}.json")
                out[kind][dc] = json.loads(b) if b else None
    return out


def load_lgd(raw_dir: Path) -> dict:
    """Offline reader of the stored LGD responses (used by the build steps)."""
    root = raw_dir / "administrative_references" / "lgd"
    out = {"states": json.loads((root / "states.json").read_text(encoding="utf-8")), "districts": {},
           "subdistricts": {}, "blocks": {}}
    for p in sorted(x for x in (root / "districts").glob("state_*.json") if not x.name.endswith(".meta.json")):
        out["districts"][int(p.stem.split("_")[1])] = json.loads(p.read_text(encoding="utf-8"))
    for kind in ("subdistricts", "blocks"):
        for p in sorted(x for x in (root / kind).glob("district_*.json") if not x.name.endswith(".meta.json")):
            out[kind][int(p.stem.split("_")[1])] = json.loads(p.read_text(encoding="utf-8"))
    return out


# ------------------------------------------------------------------------------------------------ Bharat Maps
def collect_boundary_layer(f: Fetcher, layer: dict, state: dict, state_lgd: int, per_request: int) -> dict:
    """All features of one layer for one state, in the service's native CRS (Esri JSON, unchanged pages)."""
    lid, svc, n = layer["layer_id"], layer["service"], layer["layer"]
    where = layer["where"].format(state_lgd=state_lgd, **state)
    tag = re.sub(r"[^A-Za-z]+", "_", state["name"]).strip("_")
    rel = f"official_boundaries/bharatmaps/{lid}/{tag}"
    meta_body, _ = f.fetch(f"BM:{lid}:layer_metadata", f"{svc}/{n}?f=json", None,
                           f"official_boundaries/bharatmaps/{lid}/layer_metadata.json")
    svc_body, _ = f.fetch(f"BM:{svc}:service_metadata", f"{svc}?f=json", None,
                          f"official_boundaries/bharatmaps/{lid}/service_metadata.json")
    q = urllib.parse.urlencode({"where": where, "returnIdsOnly": "true", "f": "json"})
    ids_body, st = f.fetch(f"BM:{lid}:{tag}:ids", f"{svc}/{n}/query?{q}", None, f"{rel}/object_ids.json")
    if ids_body is None:
        return {"layer_id": lid, "state": state["name"], "status": st, "pages": []}
    ids = sorted(json.loads(ids_body).get("objectIds") or [])
    pages = []
    for i in range(0, len(ids), per_request):
        chunk = ids[i:i + per_request]
        q = urllib.parse.urlencode({"objectIds": ",".join(map(str, chunk)), "outFields": "*", "returnGeometry": "true",
                                    "f": "json"})
        body, st = f.fetch(f"BM:{lid}:{tag}:{chunk[0]}-{chunk[-1]}", f"{svc}/{n}/query?{q}", None,
                           f"{rel}/features_{chunk[0]:07d}_{chunk[-1]:07d}.json")
        pages.append({"ids": chunk, "status": st})
        if body is None:
            f.log(f"  {lid} {state['name']} ids {chunk[0]}-{chunk[-1]}: {st}")
    f.log(f"Bharat Maps {lid} {state['name']}: {len(ids)} features in {len(pages)} requests")
    return {"layer_id": lid, "state": state["name"], "status": "OK", "object_ids": len(ids), "pages": pages,
            "where": where}
