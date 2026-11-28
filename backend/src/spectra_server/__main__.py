"""spectra-server [serve] [--sim] [--port N] | oui-update | key"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import socket
import sys

from .config import Settings


def _lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # no packet is sent; this only picks the outgoing interface
            return s.getsockname()[0]
    except OSError:
        return "localhost"


def _serve(settings: Settings) -> None:
    import uvicorn

    from .app import create_app

    app = create_app(settings)
    access = app.state.access
    log = logging.getLogger("spectra")
    where = f"http://{_lan_ip()}:{settings.port}"
    if settings.sim:
        log.info("SIMULATION: a made-up home on the demo scene; no network is touched")
    if access.auth:
        log.info("pair a browser once:  %s/#key=%s", where, access.key)
    else:
        log.warning("SPECTRA_AUTH=off: anyone on your network can open Spectra")
    if app.state.hub.netpulse:
        log.info("NetPulse webhook URL:  %s/api/integrations/netpulse/%s", where, app.state.webhook_secret)
    config = uvicorn.Config(app, host=settings.host, port=settings.port, log_level=settings.log_level,
                            proxy_headers=False, ws_max_size=1 << 16, access_log=False)
    server = uvicorn.Server(config)
    if sys.platform == "win32":
        # The MQTT client needs add_reader(), which Windows' default proactor loop lacks.
        asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)
    else:
        server.run()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="spectra-server", description="Spectra backend")
    sub = p.add_subparsers(dest="cmd")
    serve = sub.add_parser("serve", help="run the server (default)")
    for target in (p, serve):
        target.add_argument("--sim", action="store_true", help="simulate a home (no network access)")
        target.add_argument("--port", type=int)
        target.add_argument("--scene")
        target.add_argument("--data", help="data folder (default ./data)")
    sub.add_parser("oui-update", help="download the IEEE vendor list into the data folder")
    sub.add_parser("key", help="print the pairing key")
    args = p.parse_args(argv)

    if getattr(args, "sim", False):
        os.environ["SPECTRA_SIM"] = "1"
    if getattr(args, "port", None):
        os.environ["SPECTRA_PORT"] = str(args.port)
    if getattr(args, "scene", None):
        os.environ["SPECTRA_SCENE"] = args.scene
    if getattr(args, "data", None):
        os.environ["SPECTRA_DATA"] = args.data
    settings = Settings.from_env()
    logging.basicConfig(level=settings.log_level.upper(), format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")

    if args.cmd == "oui-update":
        from .oui import download

        path = download(settings.data_dir)
        print(f"saved {path}")
        return 0
    if args.cmd == "key":
        from .security import load_or_create_key

        print(settings.key or load_or_create_key(settings.data_dir))
        return 0
    _serve(settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
