"""Spectra, the application: a native window (pywebview, Edge WebView2) around the 3D viewer,
with a local server for projects, processing and measurements. Nothing leaves this computer.

  spectra                 open the Spectra window
  spectra --browser       use your default browser instead of a window
  spectra --dev           API without the session token, for the viewer's vite dev server
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import webbrowser
from pathlib import Path

from .projects import Library, default_root
from .server import AppState, default_viewer_dist, make_server, serve_in_thread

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
    args = p.parse_args(argv)

    library = Library(Path(args.projects) if args.projects else default_root())
    windowed = not (args.browser or args.no_open or args.dev)
    state = AppState(library, default_viewer_dist(), app_data() / "prefs.json", dev=args.dev, window=windowed)
    httpd = make_server(state, args.port)
    serve_in_thread(httpd)
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/" + ("" if args.dev else f"?t={state.token}")
    print(f"Spectra {state.library.root} -> http://127.0.0.1:{port}/", flush=True)
    try:
        if windowed:
            from .window import run_window

            run_window(state, url, debug=args.debug, storage=app_data() / "webview")
        else:
            if args.browser:
                webbrowser.open(url)
            print("press Ctrl+C to quit", flush=True)
            while True:
                time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        state.jobs.shutdown()
        httpd.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
