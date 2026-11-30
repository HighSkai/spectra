"""The local HTTP server behind the Spectra window (127.0.0.1 only).

Routes
  /                      the viewer (viewer/dist); /?t=<token> pairs this window and sets a cookie
  /api/...               JSON API: projects, processing jobs, measurements, preferences, updates
  /p/<project>/<file>    a project's scene files (web/*, world/mesh_world.glb, thumbnail.jpg only)

Only this machine can connect, and a page from any other site can't use the API either: every
API and file request needs the per-launch token (an HttpOnly, SameSite=Strict cookie, or the
X-Spectra-Token header), and the Host header must be this server's own address (DNS rebinding).
"""

from __future__ import annotations

import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .. import __version__
from .. import runtime
from ..tools import which
from .jobs import JobRunner
from .projects import (MAX_MEASUREMENTS_BYTES, Library, Project, _read_json, training_status,
                       validate_measurements, write_json_atomic)

COOKIE = "spectra_session"
MAX_BODY = MAX_MEASUREMENTS_BYTES
TYPES = {".glb": "model/gltf-binary", ".gltf": "model/gltf+json", ".spz": "application/octet-stream",
         ".ply": "application/octet-stream", ".json": "application/json; charset=utf-8", ".js": "text/javascript",
         ".mjs": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2",
         ".wasm": "application/wasm", ".jpg": "image/jpeg", ".png": "image/png", ".html": "text/html; charset=utf-8"}
PROJECT_FILES = ("web/", "world/mesh_world.glb", "thumbnail.jpg")


class AppState:
    def __init__(self, library: Library, viewer_dist: Path, prefs_file: Path, *, dev: bool = False,
                 window: bool = False) -> None:
        self.library = library
        self.viewer_dist = viewer_dist
        self.prefs_file = prefs_file
        self.jobs = JobRunner(env=self.job_env)
        self.token = secrets.token_urlsafe(24)
        self.dev = dev           # no token check (vite dev server proxies to us)
        self.window = window     # a native window is attached (file dialogs available)
        self.host_names: set[str] = set()
        self.dialogs = None      # set by the window: object with ask(kind, name) -> [paths]
        self.save_paths: set[str] = set()  # paths the user chose in a save dialog (the only ones /api/write writes)
        self.updater = None      # app.updates.Updater
        self.quit = None         # callable that closes Spectra (set by the window / main loop)
        self.argv: list[str] = []  # Spectra's own arguments, kept when it restarts after an update
        self._env_training_home = os.environ.get("SPECTRA_TRAINING_HOME")
        self.apply_prefs(_read_json(prefs_file))

    def prefs(self) -> dict:
        return _read_json(self.prefs_file)

    def busy(self) -> bool:
        return any(j.state in ("queued", "running") for j in self.jobs.jobs.values())

    def apply_prefs(self, prefs: dict) -> None:
        """Preferences the server acts on: the training folder (for training status and the steps)."""
        home = prefs.get("trainingHome") if isinstance(prefs, dict) else None
        if isinstance(home, str) and home.strip():
            os.environ["SPECTRA_TRAINING_HOME"] = home.strip()
        elif self._env_training_home:
            os.environ["SPECTRA_TRAINING_HOME"] = self._env_training_home
        else:
            os.environ.pop("SPECTRA_TRAINING_HOME", None)

    def job_env(self) -> dict:
        return {"SPECTRA_TRAINING_HOME": str(runtime.training_home())}


class Handler(BaseHTTPRequestHandler):
    server_version = f"Spectra/{__version__}"
    protocol_version = "HTTP/1.1"
    state: AppState  # set on the subclass

    # ------------------------------------------------------------------ plumbing

    def log_message(self, fmt, *args):  # quiet
        pass

    def _send(self, status: int, body: bytes, ctype: str, headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(status, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json({"error": message}, status)

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("request too large")
        return self.rfile.read(n) if n else b""

    def _json_body(self) -> dict:
        raw = self._body()
        return json.loads(raw) if raw else {}

    def _host_ok(self) -> bool:
        host = self.headers.get("Host") or ""
        if self.state.dev:  # the vite dev server forwards its own Host
            return host.split(":")[0] in ("127.0.0.1", "localhost")
        return host in self.state.host_names

    def _authed(self) -> bool:
        if self.state.dev:
            return True
        if secrets.compare_digest(self.headers.get("X-Spectra-Token", ""), self.state.token):
            return True
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return COOKIE in c and secrets.compare_digest(c[COOKIE].value, self.state.token)

    def _file(self, path: Path) -> None:
        try:
            size = path.stat().st_size
        except OSError:
            return self._error(404, "not found")
        ctype = TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    # ------------------------------------------------------------------ dispatch

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        if not self._host_ok():
            return self._error(421, "wrong host")
        url = urlsplit(self.path)
        path = unquote(url.path)
        query = parse_qs(url.query)
        try:
            if path.startswith("/api/"):
                if not self._authed():
                    return self._error(401, "open Spectra from its own window")
                return self._api(method, path[5:].strip("/").split("/"), query)
            if path.startswith("/p/"):
                if not self._authed():
                    return self._error(401, "open Spectra from its own window")
                return self._project_file(path[3:])
            if method in ("GET", "HEAD"):
                return self._static(path, query)
            return self._error(405, "method not allowed")
        except (ValueError, KeyError, TypeError) as exc:
            return self._error(400, str(exc))
        except RuntimeError as exc:
            return self._error(409, str(exc))
        except (BrokenPipeError, ConnectionResetError):
            return None

    def _static(self, path: str, query: dict) -> None:
        dist = self.state.viewer_dist
        if path in ("/", "/index.html"):
            t = (query.get("t") or [""])[0]
            if t and secrets.compare_digest(t, self.state.token):
                return self._send(302, b"", "text/plain", {
                    "Location": "/",
                    "Set-Cookie": f"{COOKIE}={self.state.token}; HttpOnly; SameSite=Strict; Path=/"})
            index = dist / "index.html"
            if not index.exists():
                return self._send(503, (f"<p>The viewer isn't built yet. Run <code>npm run build</code> in "
                                        f"{dist.parent}.</p>").encode(), "text/html; charset=utf-8")
            if not self._authed():
                return self._send(401, b"<p>Open Spectra from its own window.</p>", "text/html; charset=utf-8")
            return self._file(index)
        target = (dist / path.lstrip("/")).resolve()
        if dist.resolve() not in target.parents or not target.is_file():
            return self._error(404, "not found")
        return self._file(target)

    def _project_file(self, rest: str) -> None:
        pid, _, file = rest.partition("/")
        project = self.state.library.get(pid)
        if project is None:
            return self._error(404, "no such project")
        target = (project.root / file).resolve()
        try:
            rel = target.relative_to(project.root).as_posix()  # judged after resolving "..", not before
        except ValueError:
            return self._error(403, "not served")
        if not any(rel == f or (f.endswith("/") and rel.startswith(f)) for f in PROJECT_FILES):
            return self._error(403, "not served")
        return self._file(target)

    # ------------------------------------------------------------------ API

    def _project(self, pid: str) -> Project:
        p = self.state.library.get(pid)
        if p is None:
            raise KeyError(f"no project {pid!r}")
        return p

    def _api(self, method: str, parts: list[str], query: dict) -> None:
        st = self.state
        head = parts[0] if parts else ""

        if head == "info" and method == "GET":
            ready, reason = training_status()
            return self._json({
                "version": st.updater.current if st.updater else __version__, "projectsRoot": str(st.library.root),
                "window": st.window, "installed": bool(st.updater and st.updater.installed),
                "training": {"ready": ready, "reason": reason, "home": str(runtime.training_home()),
                             "defaultHome": str(runtime.default_training_home()), "canSetUp": os.name == "nt"},
                "tools": {"ffmpeg": bool(which("ffmpeg", env="SPECTRA_FFMPEG")),
                          "colmap": bool(which("colmap", "colmap.exe", "COLMAP.bat", env="SPECTRA_COLMAP"))},
            })

        if head == "prefs":
            if method == "GET":
                return self._json(_read_json(st.prefs_file))
            if method == "PUT":
                body = self._json_body()
                if not isinstance(body, dict) or len(json.dumps(body)) > 64_000:
                    raise ValueError("preferences must be a small JSON object")
                st.prefs_file.parent.mkdir(parents=True, exist_ok=True)
                write_json_atomic(st.prefs_file, body)
                st.apply_prefs(body)
                return self._json({"ok": True})

        if head == "updates":
            up = st.updater
            if up is None:
                return self._error(501, "updates aren't available here")
            sub = parts[1] if len(parts) > 1 else ""
            if sub == "" and method == "GET":
                return self._json(up.status())
            if sub == "check" and method == "POST":
                return self._json(up.check())
            if sub == "download" and method == "POST":
                return self._json(up.download())
            if sub == "restart" and method == "POST":
                if st.quit is None:
                    raise RuntimeError("restart Spectra yourself to install the update")
                up.restart_to_update(st.argv)
                threading.Timer(0.3, st.quit).start()  # after this response is sent
                return self._json(up.status())

        if head == "quit" and method == "POST":  # File > Exit
            if st.quit is None:
                raise RuntimeError("close the window to quit")
            threading.Timer(0.2, st.quit).start()  # after this response is sent
            return self._json({"ok": True})

        if head == "training" and parts[1:] == ["setup"] and method == "POST":
            launch_training_setup(runtime.training_home())
            return self._json({"ok": True, "home": str(runtime.training_home())})

        if head == "dialog" and method == "POST":
            if st.dialogs is None:
                return self._error(501, "file dialogs need the Spectra window")
            body = self._json_body()
            kind = body.get("kind", "")
            paths = st.dialogs.ask(kind, body.get("name"))
            if kind.startswith("save-"):
                st.save_paths.update(paths)
            return self._json({"paths": paths})

        if head == "write" and method == "POST":
            dest = (query.get("path") or [""])[0]
            if dest not in st.save_paths:
                raise ValueError("choose where to save with the save dialog first")
            data = self._body()
            Path(dest).write_bytes(data)
            st.save_paths.discard(dest)
            return self._json({"ok": True, "path": dest})

        if head == "jobs":
            if len(parts) == 1 and method == "GET":
                return self._json(st.jobs.list())
            job = st.jobs.jobs.get(int(parts[1]))
            if job is None:
                return self._error(404, "no such job")
            if len(parts) == 2 and method == "GET":
                return self._json(job.snapshot(since=int((query.get("since") or ["0"])[0])))
            if len(parts) == 3 and parts[2] == "cancel" and method == "POST":
                return self._json({"ok": st.jobs.cancel(job.id)})

        if head == "projects":
            if len(parts) == 1:
                if method == "GET":
                    return self._json(st.library.list())
                if method == "POST":
                    body = self._json_body()
                    kind = body.get("kind", "posed")
                    sources = {k: body.get(k) for k in ("capture", "mesh", "videos") if body.get(k)}
                    if kind == "posed" and not sources.get("capture"):
                        raise ValueError("choose the capture export (folder or .zip)")
                    if kind in ("mesh", "mesh-video") and not sources.get("mesh"):
                        raise ValueError("choose the LiDAR mesh file")
                    if kind == "mesh-video" and not sources.get("videos"):
                        raise ValueError("choose at least one walkthrough video")
                    for k, v in sources.items():
                        for item in (v if isinstance(v, list) else [v]):
                            if not Path(item).expanduser().exists():
                                raise ValueError(f"not found: {item}")
                    project = st.library.create(body.get("name", ""), kind, sources,
                                                pid="demo-house" if kind == "demo" else None)
                    job = self._start(project, None)
                    return self._json({"project": project.detail(), "job": job.snapshot() if job else None}, 201)
            project = self._project(parts[1])
            sub = parts[2] if len(parts) > 2 else ""
            if sub == "" and method == "GET":
                d = project.detail()
                job = st.jobs.active_for(project.id)
                d["job"] = job.snapshot() if job else None
                return self._json(d)
            if sub == "" and method == "PATCH":
                body = self._json_body()
                if "name" in body:
                    st.library.rename(project, str(body["name"]))
                return self._json(project.detail())
            if sub == "" and method == "DELETE":
                if st.jobs.active_for(project.id):
                    raise RuntimeError("stop processing first")
                dest = st.library.trash(project)
                return self._json({"ok": True, "trash": str(dest)})
            if sub == "process" and method == "POST":
                body = self._json_body()
                job = self._start(project, body.get("steps"))
                return self._json(job.snapshot() if job else {"state": "nothing to do"})
            if sub == "measurements":
                if method == "GET":
                    return self._json(_read_json(project.paths.measurements) or {"version": 1, "items": []})
                if method == "PUT":
                    data = validate_measurements(self._json_body())
                    write_json_atomic(project.paths.measurements, data)
                    return self._json({"ok": True})
            if sub == "thumbnail" and method == "PUT":
                raw = self._body()
                if not raw.startswith(b"\xff\xd8") or len(raw) > 4_000_000:
                    raise ValueError("expected a JPEG under 4 MB")
                tmp = project.paths.thumbnail.with_suffix(".tmp")
                tmp.write_bytes(raw)
                os.replace(tmp, project.paths.thumbnail)
                return self._json({"ok": True})
            if sub == "reveal" and method == "POST":
                if os.name == "nt":
                    os.startfile(project.root)  # type: ignore[attr-defined]
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", project.root])
                else:
                    subprocess.Popen(["xdg-open", project.root])
                return self._json({"ok": True})
        return self._error(404, "no such endpoint")

    def _start(self, project: Project, steps: list[str] | None):
        if steps is None:  # everything still to do that can run here
            steps = [s["id"] for s in project.steps() if not s["done"] and not s.get("blocked")]
            if "web" not in steps and not project.step_done("web"):
                steps.append("web")
        if not steps:
            return None
        return self.state.jobs.submit(project, steps)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, SO_REUSEADDR (http.server's default) lets a second Spectra bind the same port as a
    # running one, and requests then reach either. Claim the port exclusively instead, so a second
    # copy falls back to a free port.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            import socket

            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # type: ignore[attr-defined]
        super().server_bind()

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return  # the window or a browser dropped a connection: nothing worth a traceback
        super().handle_error(request, client_address)


def make_server(state: AppState, port: int = 0) -> ThreadingHTTPServer:
    handler = type("SpectraHandler", (Handler,), {"state": state})
    try:
        httpd = Server(("127.0.0.1", port), handler)
    except OSError:
        httpd = Server(("127.0.0.1", 0), handler)  # preferred port busy
    httpd.daemon_threads = True
    real = httpd.server_address[1]
    state.host_names = {f"127.0.0.1:{real}", f"localhost:{real}"}
    return httpd


def serve_in_thread(httpd: ThreadingHTTPServer) -> threading.Thread:
    t = threading.Thread(target=httpd.serve_forever, name="spectra-http", daemon=True)
    t.start()
    return t


def default_viewer_dist() -> Path:
    return runtime.viewer_dist()


def training_setup_command(home: Path) -> list[str]:
    """setup-train.ps1 for this copy of Spectra, installing into the training folder `home`."""
    script = runtime.scripts_dir() / "setup-train.ps1"
    cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-NoExit", "-File", str(script),
           "-Root", str(home)]
    uv = runtime.uv_exe()
    if uv:
        cmd += ["-Uv", str(uv)]
    if runtime.FROZEN:
        cmd += ["-AppCli", str(runtime.APP_DIR / runtime.CLI_EXE)]
    return cmd


def launch_training_setup(home: Path) -> None:
    """Open a console window running the GPU training setup (it takes a while and asks nothing)."""
    if os.name != "nt":
        raise RuntimeError("the training setup script is for Windows; see capture/README.md")
    home.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(training_setup_command(home), cwd=home,
                     creationflags=subprocess.CREATE_NEW_CONSOLE)  # type: ignore[attr-defined]
