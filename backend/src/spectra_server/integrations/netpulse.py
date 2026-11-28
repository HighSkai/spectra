"""NetPulse: your curated inventory (names, types, rooms, MACs) and its up/down alerts.

NetPulse has no JSON API, so Spectra:
  * signs in with a NetPulse account you create for it (a viewer is enough) and downloads
    /devices/export.csv every few minutes, and
  * receives NetPulse's generic webhook (settings, Alerts, Webhook) at
    /api/integrations/netpulse/<secret>.
Nothing in NetPulse needs to change.
"""
from __future__ import annotations

import asyncio
import csv
import io
import ipaddress
import logging
import re
import ssl

import httpx

from .. import categories
from ..netutil import in_subnet
from ..oui import normalize_mac
from ..wifi import Observation

log = logging.getLogger("spectra.netpulse")

TYPES = {
    "router": "router", "switch": "router", "access_point": "router", "firewall": "router", "appliance": "router",
    "server": "computer", "vm": "computer", "desktop": "computer", "laptop": "computer", "sbc": "computer",
    "nas": "storage", "nvr": "camera", "camera": "camera", "phone": "phone", "tablet": "tablet",
    "printer": "printer", "tv": "tv", "smart_home": "smart-home", "iot": "iot", "ups": "iot",
}
_CSRF = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
_TITLE = re.compile(r"^(Device down|Device degraded|New device found|Recovered|Monitoring failing): (.+)$")
_NAMED = re.compile(r"^(.*?) \(([^()]+)\)$")
STATUS = {"Device down": "down", "Device degraded": "degraded", "Recovered": "up", "New device found": "new"}


class LoginFailed(Exception):
    pass


def _cell(value: str | None) -> str:
    v = (value or "").strip()
    if len(v) > 1 and v[0] == "'" and v[1] in "=+-@\t\r":
        v = v[1:]  # NetPulse guards cells against spreadsheet formulas
    return v[:120]


def parse_csv(text: str) -> list[dict]:
    rows = []
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    for row in reader:
        rows.append({k: _cell(v) for k, v in row.items() if k})
    return rows


def observations(rows: list[dict], subnet: str | None) -> list[Observation]:
    """Inventory rows on your network as observations. Online services (1.1.1.1, a website) are skipped."""
    out = []
    for r in rows:
        mac = normalize_mac(r.get("mac"))
        host = r.get("host", "")
        try:
            ip = str(ipaddress.IPv4Address(host))
        except ValueError:
            ip = None
        if ip and not in_subnet(ip, subnet):
            ip = None
        if not mac and not ip:
            continue
        kind = r.get("type", "")
        out.append(Observation(
            "netpulse", mac=mac, ip=ip, name=r.get("name") or None, vendor=r.get("vendor") or None,
            model=r.get("model") or None, category=TYPES.get(kind) or categories.from_name(r.get("name")),
            room_hint=r.get("location") or None,
            meta={k: r[k] for k in ("name", "type", "group", "location", "host", "tags") if r.get(k)},
            presence=False,
        ))
    return out


def parse_webhook(payload: dict) -> list[dict]:
    """NetPulse's webhook body -> [{status, name, host, title}]. Grouped alerts list one name per line."""
    if not isinstance(payload, dict) or payload.get("source") != "netpulse":
        raise ValueError("not a NetPulse webhook")
    if payload.get("event") == "test":
        return []
    title = str(payload.get("title", ""))[:300]
    m = _TITLE.match(title)
    if m:
        named = _NAMED.match(m.group(2))
        name, host = (named.group(1), named.group(2)) if named else (m.group(2), None)
        status = STATUS.get(m.group(1), "alert")
        return [{"status": status, "name": name, "host": host, "title": title}]
    status = {"critical": "down", "warning": "degraded", "info": "new"}.get(str(payload.get("severity")), "alert")
    out = []
    for line in payload.get("lines", [])[:50]:
        line = str(line)
        if line.startswith(("and ", "Likely cause")):
            continue
        named = _NAMED.match(line)
        name, host = (named.group(1), named.group(2)) if named else (line, None)
        out.append({"status": status, "name": name, "host": host, "title": title})
    return out


class NetPulse:
    def __init__(self, settings, hub, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.hub = hub
        self.transport = transport
        self.client: httpx.AsyncClient | None = None
        self.wake = asyncio.Event()

    def _client(self) -> httpx.AsyncClient:
        if self.client is None:
            verify: ssl.SSLContext | bool = True
            if self.settings.netpulse_ca:
                verify = ssl.create_default_context(cafile=self.settings.netpulse_ca)
            self.client = httpx.AsyncClient(
                base_url=self.settings.netpulse_url.rstrip("/"), verify=verify, timeout=15,
                headers={"User-Agent": "Spectra/0.3 (+netpulse sync)"}, transport=self.transport,
            )
        return self.client

    async def _login(self) -> None:
        c = self._client()
        r = await c.get("/login")
        m = _CSRF.search(r.text)
        if not m:
            raise LoginFailed(f"no sign-in form at {self.settings.netpulse_url}/login (HTTP {r.status_code})")
        r = await c.post("/login", data={"username": self.settings.netpulse_user,
                                          "password": self.settings.netpulse_password,
                                          "csrf_token": m.group(1), "next": ""}, follow_redirects=False)
        if r.status_code == 429:
            raise LoginFailed("NetPulse paused sign-in after too many failures; waiting")
        if r.status_code not in (302, 303):
            raise LoginFailed(f"NetPulse refused the sign-in for {self.settings.netpulse_user!r} "
                              f"(HTTP {r.status_code})")
        if "/account" in r.headers.get("location", ""):
            raise LoginFailed("this NetPulse account must set its password first: sign in once in a browser")

    async def fetch_csv(self) -> str:
        c = self._client()
        for attempt in range(2):
            r = await c.get("/devices/export.csv", follow_redirects=False)
            if r.status_code == 200 and "text/csv" in r.headers.get("content-type", ""):
                return r.text
            if attempt == 0 and r.status_code in (302, 303, 401):
                await self._login()
                continue
            raise LoginFailed(f"NetPulse answered HTTP {r.status_code} for the device export")
        raise LoginFailed("couldn't sign in to NetPulse")

    async def sync(self) -> int:
        rows = parse_csv(await self.fetch_csv())
        obs = observations(rows, self.settings.subnet)
        for o in obs:
            self.hub.wifi_seen(o)
        return len(obs)

    async def run(self) -> None:
        if not (self.settings.netpulse_user and self.settings.netpulse_password):
            self.hub.set_status("netpulse", "error", "set SPECTRA_NETPULSE_USER and SPECTRA_NETPULSE_PASSWORD")
            return
        while True:
            wait = self.settings.netpulse_every_s
            try:
                n = await self.sync()
                self.hub.set_status("netpulse", "ok", f"{n} devices on your network in the NetPulse inventory")
            except LoginFailed as exc:
                self.hub.set_status("netpulse", "error", str(exc))
                wait = 1800.0  # never hammer NetPulse's sign-in throttle
            except (httpx.HTTPError, ssl.SSLError, OSError) as exc:
                self.hub.set_status("netpulse", "error", f"can't reach {self.settings.netpulse_url}: {exc}")
                wait = min(wait, 60.0)
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=wait)
            except TimeoutError:
                pass

    def handle_webhook(self, payload: dict) -> int:
        alerts = parse_webhook(payload)
        matched = 0
        for a in alerts:
            if a["status"] == "new":
                self.wake.set()  # pull the inventory soon to learn the new device
            if self.hub.netpulse_alert(a):
                matched += 1
        return matched

    async def close(self) -> None:
        if self.client:
            await self.client.aclose()
