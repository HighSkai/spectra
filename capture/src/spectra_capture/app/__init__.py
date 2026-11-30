"""Spectra, the application: a native window (pywebview, Edge WebView2) around the 3D viewer,
with a local server for projects, processing and measurements. Nothing leaves this computer.

  spectra                 open the Spectra window
  spectra --browser       use your default browser instead of a window
  spectra --dev           API without the session token, for the viewer's vite dev server

The installed app (Spectra.exe) starts here too, after Velopack's startup hook (packaging/spectra_main.py).
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import webbrowser
from pathlib import Path

from .projects import Library, default_root
from .server import AppState, default_viewer_dist, make_server, serve_in_thread
from .updates import Updater

DEFAULT_PORT = 47821


def app_data() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "Spectra"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="spectra", description="Spectra: scan, view and measure your space")
    p.add_argument("--browser", action="store_true", help="open in your default browser instead of a window")
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"local port (default {DEFAULT_PORT})")
    p.add_argument("--projects", help="projects folder (default Documents/Spectra, or SPECTRA_PROJECTS)")
    p.add_argument("--dev", action="store_true", help="no session token (for `npm run dev` in viewer/)")
    p.add_argument("--no-open", action="store_true", help="only run the server")
    p.add_argument("--debug", action="store_true", help="window developer tools")
    p.add_argument("--no-update-check", action="store_true", help="don't check for updates in the background")
    raw = list(sys.argv[1:] if argv is None else argv)
    args = p.parse_args(raw)

    library = Library(Path(args.projects) if args.projects else default_root())
    windowed = not (args.browser or args.no_open or args.dev)
    state = AppState(library, default_viewer_dist(), app_data() / "prefs.json", dev=args.dev, window=windowed)
    state.argv = raw
    state.updater = Updater(prefs=state.prefs, busy=state.busy)
    if not (args.dev or args.no_update_check):
        state.updater.start_auto()
    httpd = make_server(state, args.port)
    serve_in_thread(httpd)
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/" + ("" if args.dev else f"?t={state.token}")
    print(f"Spectra {state.library.root} -> http://127.0.0.1:{port}/", flush=True)
    if not windowed and not args.dev:  # the session token is in the link, as with a Jupyter server
        print(f"open {url}", flush=True)
    try:
        if windowed:
            from .window import run_window

            run_window(state, url, debug=args.debug, storage=app_data() / "webview")
        else:
            done = threading.Event()
            state.quit = done.set
            if args.browser:
                webbrowser.open(url)
            print("press Ctrl+C to quit", flush=True)
            while not done.wait(1.0):
                pass
    except KeyboardInterrupt:
        pass
    finally:
        state.updater.stop()
        state.jobs.shutdown()
        httpd.shutdown()
        if state.updater.apply_on_exit():  # a downloaded update is installed once Spectra has exited
            print("Spectra will update itself after it closes.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
