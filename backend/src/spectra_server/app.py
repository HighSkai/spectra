"""The FastAPI app: storage, the hub, the discovery sources and the viewer, wired together."""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import api
from .config import Settings
from .db import Database
from .hub import Hub
from .netutil import find_home_interface
from .oui import load_table
from .scene import House
from .security import Access, Guard

log = logging.getLogger("spectra")


async def _every(seconds: float, fn, name: str) -> None:
    while True:
        try:
            fn()
        except Exception:
            log.exception("%s failed", name)
        await asyncio.sleep(seconds)


async def _supervise(name: str, hub: Hub, factory) -> None:
    """Run a source; if it crashes, report it and start it again after a pause."""
    while True:
        try:
            await factory()
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.exception("%s crashed", name)
            hub.set_status(name, "error", f"crashed: {exc}; restarting in 30 s")
            await asyncio.sleep(30)


def start_sources(settings: Settings, hub: Hub) -> list[asyncio.Task]:
    tasks: list[asyncio.Task] = []

    def spawn(name: str, factory) -> None:
        tasks.append(asyncio.create_task(_supervise(name, hub, factory), name=f"source-{name}"))

    lan = [s for s in ("arp", "dhcp", "mdns", "ssdp") if settings.enabled(s)]
    if lan and not settings.sim:
        iface, reason = find_home_interface(settings.subnet, settings.interface)
        if iface is None:
            for s in lan:
                hub.set_status(s, "off", reason)
        else:
            log.info("home network: %s", reason)
            from .wifi import arp, dhcp, mdns, ssdp

            runners = {"arp": lambda: arp.run(settings, hub, iface), "dhcp": lambda: dhcp.run(settings, hub),
                       "mdns": lambda: mdns.run(settings, hub, iface), "ssdp": lambda: ssdp.run(settings, hub, iface)}
            for s in lan:
                spawn(s, runners[s])

    if settings.sim:
        from . import sim

        spawn("sim", lambda: sim.run(settings, hub))
    elif settings.enabled("mqtt"):
        from .ble import espresense

        hub.set_status("mqtt", "waiting", f"connecting to {settings.mqtt_host}:{settings.mqtt_port}")
        spawn("mqtt", lambda: espresense.run(settings, hub))

    if settings.enabled("netpulse") and not settings.sim:
        if settings.netpulse_url:
            hub.set_status("netpulse", "waiting", f"signing in to {settings.netpulse_url}")
            spawn("netpulse", hub.netpulse.run)
        else:
            hub.set_status("netpulse", "off", "set SPECTRA_NETPULSE_URL to read your NetPulse inventory")
    if settings.enabled("sinkhole") and not settings.sim:
        if settings.sinkhole_url:
            hub.set_status("sinkhole", "waiting", f"connecting to {settings.sinkhole_url}")
            spawn("sinkhole", hub.sinkhole.run)
        else:
            hub.set_status("sinkhole", "off", "set SPECTRA_SINKHOLE_URL to block devices and see DNS activity")
    return tasks


def create_app(settings: Settings | None = None, *, run_sources: bool = True, clock=time.time) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    db = Database(settings.data_dir / ("sim.db" if settings.sim else "spectra.db"))
    house = House.load(settings.scenes_dir, settings.scene)
    hub = Hub(settings, db, house, load_table(settings.data_dir, settings.oui_file), clock)
    access = Access(settings)

    if settings.netpulse_url and settings.enabled("netpulse") and not settings.sim:
        from .integrations.netpulse import NetPulse

        hub.netpulse = NetPulse(settings, hub)
    if settings.sinkhole_url and settings.enabled("sinkhole") and not settings.sim:
        from .integrations.sinkhole import Sinkhole

        hub.sinkhole = Sinkhole(settings, hub)
    webhook_secret = settings.netpulse_webhook_secret or db.get_meta("netpulse_webhook_secret")
    if webhook_secret is None:
        webhook_secret = secrets.token_urlsafe(18)
        db.set_meta("netpulse_webhook_secret", webhook_secret)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        loops = [
            asyncio.create_task(_every(0.5, hub.tick_locate, "locate")),
            asyncio.create_task(_every(0.25, hub.flush_live, "live")),
            asyncio.create_task(_every(5.0, hub.tick_presence, "presence")),
            asyncio.create_task(_every(5.0, hub.flush, "flush")),
            asyncio.create_task(_every(600.0, hub.calibrate, "calibrate")),
            asyncio.create_task(_every(3600.0, hub.prune, "prune")),
        ]
        if run_sources:
            loops += start_sources(settings, hub)
        try:
            yield
        finally:
            for t in loops:
                t.cancel()
            await asyncio.gather(*loops, return_exceptions=True)
            if hub.netpulse:
                await hub.netpulse.close()
            hub.flush()
            db.close()

    app = FastAPI(title="Spectra", version=api.VERSION, lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.settings = settings
    app.state.hub = hub
    app.state.access = access
    app.state.webhook_secret = webhook_secret
    app.include_router(api.router)
    if settings.viewer_dist and (settings.viewer_dist / "index.html").exists():
        app.mount("/", StaticFiles(directory=settings.viewer_dist, html=True), name="viewer")
    app.add_middleware(Guard, access=access)
    return app
