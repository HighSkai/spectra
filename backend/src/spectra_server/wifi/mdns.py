"""mDNS / DNS-SD with python-zeroconf: what devices on the LAN announce about themselves.

Browsing sends multicast queries on the LAN and listens to the answers; it never connects to a device.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time

from .. import categories
from . import Observation

log = logging.getLogger("spectra.mdns")

SERVICE_CATEGORIES = {
    "_googlecast": "tv", "_airplay": "tv", "_raop": "speaker", "_spotify-connect": "speaker", "_sonos": "speaker",
    "_ipp": "printer", "_ipps": "printer", "_printer": "printer", "_pdl-datastream": "printer", "_scanner": "printer",
    "_uscan": "printer", "_hap": "smart-home", "_matter": "smart-home", "_matterc": "smart-home",
    "_hue": "smart-home", "_esphomelib": "smart-home", "_home-assistant": "computer", "_companion-link": "phone",
    "_apple-mobdev2": "phone", "_smb": "computer", "_afpovertcp": "computer", "_adisk": "storage",
    "_workstation": "computer", "_ssh": "computer", "_sftp-ssh": "computer", "_rfb": "computer",
    "_amzn-wplay": "tv", "_androidtvremote2": "tv", "_nvstream": "computer", "_daap": "computer",
    "_axis-video": "camera", "_rtsp": "camera", "_nut": "storage",
}
# Services whose instance name is the name you gave the device.
NAMED_SERVICES = ("_airplay", "_raop", "_companion-link", "_googlecast", "_sonos", "_spotify-connect", "_hap",
                  "_ipp", "_printer", "_smb", "_adisk", "_device-info")
MAX_TYPES = 80


def short_type(service_type: str) -> str:
    return service_type.split(".")[0]


def summarize(service_type: str, name: str, server: str | None, props: dict[str, str]) -> dict:
    """The friendly name, host name, model and category an announcement implies."""
    stype = short_type(service_type)
    instance = name[: -len(service_type)].rstrip(".") if name.endswith(service_type) else name.split("._")[0]
    if stype == "_raop" and "@" in instance:
        instance = instance.split("@", 1)[1]
    friendly = props.get("fn") or (instance if stype in NAMED_SERVICES else None)
    if friendly and re.fullmatch(r"[0-9a-f]{12,}|[0-9a-f-]{32,}", friendly.lower()):
        friendly = None  # a serial number or uuid, not a name
    host = server[:-len(".local.")] if server and server.endswith(".local.") else server
    model = props.get("md") or props.get("model") or props.get("am") or props.get("ty") or props.get("usb_MDL")
    category = SERVICE_CATEGORIES.get(stype) or categories.from_name(model) or categories.from_name(friendly)
    return {"friendly": (friendly or "")[:64] or None, "host": (host or "")[:64] or None,
            "model": (model or "")[:64] or None, "category": category, "service": stype}


def _props(info) -> dict[str, str]:
    out = {}
    for k, v in (info.properties or {}).items():
        try:
            key = k.decode("utf-8", "replace") if isinstance(k, bytes) else str(k)
            val = v.decode("utf-8", "replace") if isinstance(v, bytes) else ("" if v is None else str(v))
        except Exception:
            continue
        if len(key) <= 32 and len(val) <= 128:
            out[key] = val
    return out


async def run(settings, hub, iface) -> None:
    from zeroconf import IPVersion, ServiceStateChange
    from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf

    while True:
        while not hub.home_ok:
            hub.set_status("mdns", "paused", "paused: gateway changed")
            await asyncio.sleep(30)
        aiozc = AsyncZeroconf(interfaces=[iface.ip], ip_version=IPVersion.V4Only)
        browsers: dict[str, AsyncServiceBrowser] = {}
        resolved: dict[tuple[str, str], tuple[float, list[str]]] = {}
        tasks: set[asyncio.Task] = set()

        async def resolve(service_type: str, name: str) -> None:
            info = AsyncServiceInfo(service_type, name)
            if not await info.async_request(aiozc.zeroconf, 3000):
                return
            props = _props(info)
            s = summarize(service_type, name, info.server, props)
            ips = info.parsed_addresses(IPVersion.V4Only)
            resolved[(service_type, name)] = (time.monotonic(), ips)
            for ip in ips:
                hub.wifi_seen(Observation(
                    "mdns", ip=ip, name=s["friendly"], name_key="mdns_fn", model=s["model"], category=s["category"],
                    services=[s["service"]], meta={"host": s["host"]} if s["host"] else {}, chatter=1.0,
                ))
                if s["host"]:
                    hub.wifi_seen(Observation("mdns", ip=ip, name=s["host"]))

        def on_service(zeroconf, service_type: str, name: str, state_change) -> None:
            if state_change is ServiceStateChange.Removed:
                return
            key = (service_type, name)
            last, ips = resolved.get(key, (-1e9, []))
            if time.monotonic() - last < 300:
                for ip in ips:  # an announcement we resolved recently: it still shows the device is active
                    hub.note_chatter_ip(ip, 1.0)
                return
            resolved[key] = (time.monotonic(), ips)
            t = asyncio.ensure_future(resolve(service_type, name))
            tasks.add(t)
            t.add_done_callback(tasks.discard)

        def on_type(zeroconf, service_type: str, name: str, state_change) -> None:
            if state_change is not ServiceStateChange.Added or name in browsers or len(browsers) >= MAX_TYPES:
                return
            if not name.endswith("._tcp.local.") and not name.endswith("._udp.local."):
                return
            browsers[name] = AsyncServiceBrowser(aiozc.zeroconf, name, handlers=[on_service])

        types_browser = AsyncServiceBrowser(aiozc.zeroconf, "_services._dns-sd._udp.local.", handlers=[on_type])
        hub.set_status("mdns", "ok", f"browsing on {iface.name}")
        try:
            while hub.home_ok:
                await asyncio.sleep(10)
                hub.set_status("mdns", "ok", f"browsing {len(browsers)} service types on {iface.name}")
        finally:
            await types_browser.async_cancel()
            for b in browsers.values():
                await b.async_cancel()
            await aiozc.async_close()
