"""Who may talk to Spectra.

1. LAN only: requests from outside the allowed networks (private ranges and VPN ranges by
   default, SPECTRA_ALLOW) are refused before anything else happens.
2. Host names: only IP addresses, localhost, local names (.lan, .local, .home.arpa, ...) and
   SPECTRA_HOSTS are answered. That blocks DNS-rebinding pages from reading the API.
3. A pairing key: the house scan and device list are private even from guests on your Wi-Fi.
   Open the pairing link once per browser (or type the key); it sets an HttpOnly cookie.
   SPECTRA_AUTH=off turns this off.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import time
from http.cookies import SimpleCookie
from pathlib import Path

from .netutil import is_allowed_client

COOKIE = "spectra_session"
PUBLIC = ("/api/health", "/api/session", "/api/pair", "/api/integrations/netpulse/")
PROTECTED = ("/api/", "/scenes/")
LOCAL_SUFFIXES = (".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain", ".ts.net", ".localhost")
_LABEL = re.compile(r"^[a-z0-9-]{1,63}$")


def load_or_create_key(data_dir: Path) -> str:
    path = data_dir / "pairing-key"
    if path.exists():
        key = path.read_text(encoding="utf-8").strip()
        if len(key) >= 12:
            return key
    data_dir.mkdir(parents=True, exist_ok=True)
    key = secrets.token_urlsafe(15)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(key + "\n")
    return key


class Access:
    def __init__(self, settings):
        self.settings = settings
        self.networks = [ipaddress.ip_network(c, strict=False) for c in settings.allow_cidrs]
        self.auth = settings.auth
        self.key = settings.key or load_or_create_key(settings.data_dir)
        self.token = hmac.new(self.key.encode(), b"spectra-session-v1", hashlib.sha256).hexdigest()
        self.hosts = tuple(h.lower() for h in settings.allow_hosts)
        self.failures: dict[str, list[float]] = {}

    def client_ok(self, ip: str) -> bool:
        return is_allowed_client(ip, self.networks)

    def host_ok(self, host: str) -> bool:
        host = host.strip().lower()
        if not host:
            return False
        if host.startswith("["):
            name = host[1:host.find("]")] if "]" in host else host
        else:
            name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        try:
            ipaddress.ip_address(name)
            return True
        except ValueError:
            pass
        name = name.rstrip(".")
        if name == "localhost" or name.endswith(LOCAL_SUFFIXES) or _LABEL.match(name):
            return True
        for allowed in self.hosts:
            if name == allowed or (allowed.startswith("*.") and name.endswith(allowed[1:])):
                return True
        return False

    def authed(self, headers: dict[str, str]) -> bool:
        if not self.auth:
            return True
        auth = headers.get("authorization", "")
        if auth.lower().startswith("bearer ") and hmac.compare_digest(auth[7:].strip(), self.key):
            return True
        cookie = SimpleCookie()
        try:
            cookie.load(headers.get("cookie", ""))
        except Exception:
            return False
        morsel = cookie.get(COOKIE)
        return bool(morsel) and hmac.compare_digest(morsel.value, self.token)

    def try_pair(self, ip: str, key: str) -> bool | None:
        """True on the right key, False on a wrong one, None while this address is throttled."""
        now = time.monotonic()
        recent = [t for t in self.failures.get(ip, []) if now - t < 600]
        if len(recent) >= 10:
            self.failures[ip] = recent
            return None
        if hmac.compare_digest(key.strip(), self.key):
            self.failures.pop(ip, None)
            return True
        recent.append(now)
        self.failures[ip] = recent
        return False


def _needs_auth(path: str) -> bool:
    if any(path == p or path.startswith(p) for p in PUBLIC):
        return False
    return any(path.startswith(p) for p in PROTECTED)


class Guard:
    """Pure ASGI middleware, so it covers WebSockets as well as HTTP."""

    def __init__(self, app, access: Access):
        self.app = app
        self.access = access

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        client = scope.get("client")
        ip = client[0] if client else ""
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        path = scope.get("path", "")
        if not self.access.client_ok(ip):
            return await self._deny(scope, send, 403, "Spectra only answers on your own network")
        if not self.access.host_ok(headers.get("host", "")):
            return await self._deny(scope, send, 421, "unknown host name; add it to SPECTRA_HOSTS")
        if scope["type"] == "websocket":
            origin = headers.get("origin")
            if origin:
                o = origin.split("://", 1)[-1].rstrip("/").lower()
                if o != headers.get("host", "").lower():
                    return await self._deny(scope, send, 403, "cross-site WebSocket refused")
        if _needs_auth(path) and not self.access.authed(headers):
            return await self._deny(scope, send, 401, "pair this browser first")
        return await self.app(scope, receive, send)

    async def _deny(self, scope, send, status: int, message: str):
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 4401 if status == 401 else 4403})
            return
        body = json.dumps({"error": message}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
