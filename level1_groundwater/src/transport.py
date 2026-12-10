"""HTTP transport on the standard library (urllib) with the Windows certificate store.

The legacy collectors needed httpx (pilot) or curl.exe (E:\\MODEL). urllib with
``ssl.create_default_context()`` loads the operating-system trust store, which the legacy
probes found necessary for indiawris.gov.in, so no third-party dependency is required.
A ``Transport`` is any callable taking a ``Request`` and returning a ``RawResponse``; tests use
scripted fakes.
"""
from __future__ import annotations

import errno
import http.client
import json
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Protocol

SENSITIVE_HEADERS = {"set-cookie", "cookie", "authorization", "proxy-authorization", "x-api-key",
                     "x-auth-token", "www-authenticate"}


class HostNotAllowed(RuntimeError):
    """Raised before sending: the URL's host is not on the configured allow-list (nothing was sent)."""


class TransmissionNotAuthorized(HostNotAllowed):
    """Raised before sending: no valid live authorization covers this request (nothing was sent).

    A subclass of HostNotAllowed so every caller already treats it as "refused before sending".
    """


@dataclass(frozen=True)
class Request:
    method: str
    url: str                      # full URL including the encoded query string
    query: dict[str, str] = field(default_factory=dict)
    json_body: dict | None = None
    headers: dict[str, str] = field(default_factory=dict)
    timeout: float = 60.0

    def body_bytes(self) -> bytes:
        return b"" if self.json_body is None else json.dumps(self.json_body, separators=(",", ":")).encode("utf-8")


@dataclass(frozen=True)
class RawResponse:
    http_status: int | None
    headers: list[tuple[str, str]]
    body: bytes | None
    elapsed_ms: int
    # TIMEOUT | DNS | CONNECTION_REFUSED | CONNECTION_RESET | CONNECTION | TLS | INCOMPLETE_READ | PROTOCOL |
    # HOST_NOT_ALLOWED | TRANSPORT_EXCEPTION (set by the client for an unexpected transport failure)
    error_kind: str | None = None
    error_detail: str | None = None
    final_url: str | None = None


class Transport(Protocol):
    def __call__(self, request: Request) -> RawResponse: ...


def build_url(base_url: str, path: str, query: dict[str, str] | None = None) -> str:
    """Encode the path (spaces -> %20) and query exactly as sent."""
    url = base_url.rstrip("/") + urllib.parse.quote(path, safe="/")
    if query:
        url += "?" + urllib.parse.urlencode(query, quote_via=urllib.parse.quote)
    return url


def redact_headers(headers: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return [(k, "[REDACTED]" if k.lower() in SENSITIVE_HEADERS else v) for k, v in headers]


def _classify_network_error(exc: BaseException) -> tuple[str, str]:
    reason = getattr(exc, "reason", exc)
    text = f"{type(reason).__name__}: {reason}"
    if isinstance(reason, (socket.timeout, TimeoutError)):
        return "TIMEOUT", text
    if isinstance(reason, socket.gaierror):
        return "DNS", text
    if isinstance(reason, ssl.SSLError):
        return "TLS", text
    if isinstance(reason, ConnectionRefusedError) or getattr(reason, "errno", None) in (errno.ECONNREFUSED, 10061):
        return "CONNECTION_REFUSED", text
    if isinstance(reason, ConnectionResetError) or getattr(reason, "errno", None) in (errno.ECONNRESET, 10054):
        return "CONNECTION_RESET", text   # includes http.client.RemoteDisconnected
    if isinstance(reason, http.client.IncompleteRead):
        return "INCOMPLETE_READ", f"IncompleteRead: {len(reason.partial)} bytes received, more expected"
    if isinstance(reason, http.client.HTTPException):
        return "PROTOCOL", text
    return "CONNECTION", text


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Deny-by-default redirect policy: a 3xx is returned to the caller as an HTTPError, never followed.

    urllib would otherwise send a second request to the ``Location`` target (possibly another
    host, or plain HTTP) before the collector could check the host, charge the request budget or
    record an attempt. The 3xx response itself is archived and counted as the one attempt made.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 - urllib hook
        return None


def check_destination(url: str, allowed: set[str]) -> None:
    """Refuse before sending: HTTPS only, an allow-listed host, the default port, no credentials in the URL."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https":
        raise HostNotAllowed(f"scheme {parts.scheme!r} refused (HTTPS only); request not sent")
    if host not in allowed:
        raise HostNotAllowed(f"host {host!r} not in {sorted(allowed)}; request not sent")
    try:
        port = parts.port
    except ValueError as exc:
        raise HostNotAllowed(f"invalid port in {url!r}; request not sent") from exc
    if port not in (None, 443):
        raise HostNotAllowed(f"port {port} refused (443 only); request not sent")
    if parts.username or parts.password:
        raise HostNotAllowed("credentials in the URL refused; request not sent")


def build_opener(ctx: ssl.SSLContext, https_handler: urllib.request.BaseHandler | None = None):
    """An opener that never follows redirects. ``https_handler`` is replaceable for offline tests."""
    return urllib.request.build_opener(_NoRedirect(), https_handler or urllib.request.HTTPSHandler(context=ctx))


def reaches_network(https_handler: urllib.request.BaseHandler | None) -> bool:
    """True unless ``https_handler`` is an in-process stub (an HTTPSHandler subclass with its own https_open).

    Without a handler, or with a real or non-HTTPS handler (build_opener then adds the default one), the
    opener reaches the network.
    """
    return not (isinstance(https_handler, urllib.request.HTTPSHandler)
                and type(https_handler).https_open is not urllib.request.HTTPSHandler.https_open)


def urllib_transport(allowed_hosts: list[str],
                     https_handler: urllib.request.BaseHandler | None = None,
                     authorization=None) -> Callable[[Request], RawResponse]:
    """The only code that puts India-WRIS requests on the wire: the common transmission boundary (ADR-0015).

    Before every real-network send, ``m3_gate.transmission_problems(authorization, host, path)`` must be
    empty: the integration flag is on, ``authorization`` is an allowed M3 gate decision, the host and the
    phase's endpoint path are the pinned ones; and fewer than ``authorization.max_sendable`` requests have
    been sent through this transport. Otherwise TransmissionNotAuthorized is raised and nothing is sent.
    Profiles, configuration files, checkpoints, CLI routes and budgets cannot change this. An in-process
    stub handler (offline tests) never reaches the network and needs no authorization.
    """
    ctx = ssl.create_default_context()
    allowed = {h.lower() for h in allowed_hosts}
    opener = build_opener(ctx, https_handler)
    live = reaches_network(https_handler)
    sent = 0

    def send(req: Request) -> RawResponse:
        nonlocal sent
        check_destination(req.url, allowed)
        if live:
            from . import m3_gate                     # local import: the gate never imports the transport
            parts = urllib.parse.urlsplit(req.url)
            problems = m3_gate.transmission_problems(authorization, (parts.hostname or "").lower(),
                                                     urllib.parse.unquote(parts.path))
            if not problems and sent >= authorization.max_sendable:
                problems = [f"this transport already sent {sent} request(s), the decision's invocation ceiling"]
            if problems:
                raise TransmissionNotAuthorized("request not sent: " + "; ".join(problems))
            sent += 1                                 # counted before sending: an exception still used it
        data = req.body_bytes() if req.method == "POST" else None
        headers = dict(req.headers)
        if req.json_body is not None:
            headers["Content-Type"] = "application/json"
        r = urllib.request.Request(req.url, data=data, method=req.method, headers=headers)
        t0 = time.monotonic()
        try:
            with opener.open(r, timeout=req.timeout) as resp:
                body = resp.read()
                final = resp.geturl()
                status = resp.status
                hdrs = list(resp.headers.items())
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
            except (OSError, http.client.HTTPException):
                body = b""   # the HTTP status still classifies the attempt; the empty body is archived as such
            return RawResponse(exc.code, list(exc.headers.items()) if exc.headers else [], body,
                               int((time.monotonic() - t0) * 1000), final_url=req.url)
        except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException) as exc:
            # HTTPException covers a connection lost while the body is read (IncompleteRead) and
            # malformed responses; a partial body is never returned as if it were complete.
            kind, detail = _classify_network_error(exc)
            return RawResponse(None, [], None, int((time.monotonic() - t0) * 1000), kind, detail)
        elapsed = int((time.monotonic() - t0) * 1000)
        final_host = (urllib.parse.urlsplit(final).hostname or "").lower()
        if final_host not in allowed:
            return RawResponse(None, hdrs, None, elapsed, "HOST_NOT_ALLOWED", f"redirected to {final_host!r}")
        return RawResponse(status, hdrs, body, elapsed, final_url=final)

    return send
