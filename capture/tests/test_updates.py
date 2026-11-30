"""Updates and the installed app's layout: the updater's states (with a stand-in for Velopack), the
paths the frozen app uses, and the server routes behind Help > Check for Updates and File > Exit."""

import sys
import time
from pathlib import Path

import pytest

from spectra_capture import runtime
from spectra_capture.app import updates
from spectra_capture.app.projects import Library
from spectra_capture.app.server import AppState, make_server, serve_in_thread, training_setup_command
from spectra_capture.app.updates import Updater, is_newer, parse_version

from test_app import req


class Asset:
    def __init__(self, version, size=60_000_000, notes="## Spectra\n- new things"):
        self.Version, self.Size, self.NotesMarkdown = version, size, notes


class Info:
    def __init__(self, version, deltas=()):
        self.TargetFullRelease = Asset(version)
        self.DeltasToTarget = list(deltas)


class FakeVelopack:
    """The parts of velopack.UpdateManager the updater uses."""

    def __init__(self, info=None, pending=None, fail=None):
        self.info, self.pending, self.fail = info, pending, fail
        self.applied = []

    def get_current_version(self):
        return "0.5.0"

    def get_update_pending_restart(self):
        return self.pending

    def check_for_updates(self):
        if self.fail:
            raise OSError(self.fail)
        return self.info

    def download_updates(self, info, progress):
        for p in (5, 60, 100):
            progress(p)

    def wait_exit_then_apply_updates(self, target, silent, restart, args):
        self.applied.append((target.Version, silent, restart, list(args)))


def wait_for(up, state, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if up.status()["state"] == state:
            return up.status()
        time.sleep(0.02)
    raise AssertionError(f"state is {up.status()['state']}, not {state}")


def test_versions():
    assert parse_version("0.5.0-beta.1") < parse_version("0.5.0") < parse_version("v0.5.1") < parse_version("0.10.0")
    assert is_newer("0.5.1", "0.5.0") and not is_newer("0.5.0", "0.5.0") and not is_newer("0.4.9", "0.5.0")


def test_check_download_and_restart():
    vp = FakeVelopack(Info("0.5.1", deltas=[Asset("0.5.1", size=3_000_000)]))
    busy = {"on": True}
    up = Updater(manager=vp, busy=lambda: busy["on"])
    assert up.status()["installed"] and up.status()["current"] == "0.5.0"
    st = up.check(wait=True)
    assert st["state"] == "available"
    assert st["latest"] == {"version": "0.5.1", "notes": "## Spectra\n- new things", "size": 3_000_000, "delta": True}
    up.download()
    st = wait_for(up, "ready")
    assert st["progress"] == 1.0
    with pytest.raises(RuntimeError, match="processing"):
        up.restart_to_update(["--projects", "D:/scans"])  # never while a training run would be killed
    busy["on"] = False
    up.restart_to_update(["--projects", "D:/scans"])
    assert vp.applied == [("0.5.1", False, True, ["--projects", "D:/scans"])]  # reopens with the same arguments
    assert up.apply_on_exit() is False  # already queued: not twice


def test_install_on_exit_and_pending_update():
    vp = FakeVelopack(Info("0.5.1"))
    up = Updater(manager=vp)
    assert up.apply_on_exit() is False  # nothing downloaded
    up.check(wait=True)
    up.download()
    wait_for(up, "ready")
    assert up.apply_on_exit() is True
    assert vp.applied == [("0.5.1", True, False, [])]  # quietly, without reopening
    # downloaded in an earlier session but not installed yet: ready straight away
    up2 = Updater(manager=FakeVelopack(pending=Asset("0.5.2")))
    assert up2.status()["state"] == "ready" and up2.status()["latest"]["version"] == "0.5.2"


def test_up_to_date_and_errors():
    up = Updater(manager=FakeVelopack(None))
    assert up.check(wait=True)["state"] == "up-to-date"
    with pytest.raises(RuntimeError):
        up.download()
    up = Updater(manager=FakeVelopack(fail="network is unreachable"))
    st = up.check(wait=True)
    assert st["state"] == "error" and "network is unreachable" in st["error"]
    assert up.check(wait=True)["state"] == "error"  # can check again after an error


def test_automatic_checks_follow_the_preference():
    prefs = {"updates": {"auto": False}}
    up = Updater(manager=FakeVelopack(Info("0.5.1")), prefs=lambda: prefs)
    up.start_auto(first_delay=0, every=0.05)
    time.sleep(0.2)
    assert up.status()["state"] == "idle" and up.status()["auto"] is False
    prefs["updates"]["auto"] = True
    st = wait_for(up, "ready")  # checked and downloaded by itself
    assert st["latest"]["version"] == "0.5.1"
    up.stop()


def test_source_checkout_only_reports(monkeypatch):
    monkeypatch.setattr(Updater, "_make_manager", lambda self: None)
    monkeypatch.setattr(Updater, "_latest_release", staticmethod(
        lambda: {"version": "9.0.0", "notes": "", "size": 0, "delta": False, "url": "https://example.invalid"}))
    up = Updater()
    st = up.check(wait=True)
    assert st["state"] == "available" and not st["installed"] and "git pull" in st["howTo"]
    with pytest.raises(RuntimeError, match="git pull"):
        up.download()


# ---------------------------------------------------------------- the installed app's layout


def test_source_layout():
    assert not runtime.FROZEN
    assert runtime.step_command("web", ["--scene", "x"]) == [sys.executable, "-u", "-m", "spectra_capture", "web",
                                                              "--scene", "x"]
    assert runtime.viewer_dist() == runtime.REPO_DIR / "viewer" / "dist"
    assert runtime.node_command("gltfpack") is None  # from capture/node_modules instead


def test_frozen_layout(tmp_path, monkeypatch):
    app, res = tmp_path / "current", tmp_path / "current" / "_internal"
    for f in ("node/node.exe", "node/node_modules/gltfpack/cli.js",
              "node/node_modules/@playcanvas/splat-transform/bin/cli.mjs", "tools/uv.exe"):
        (res / f).parent.mkdir(parents=True, exist_ok=True)
        (res / f).write_text("")
    monkeypatch.setattr(runtime, "FROZEN", True)
    monkeypatch.setattr(runtime, "APP_DIR", app)
    monkeypatch.setattr(runtime, "RESOURCES", res)
    monkeypatch.setattr(runtime, "IS_WINDOWS", True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.delenv("SPECTRA_TRAINING_HOME", raising=False)
    monkeypatch.delenv("SPECTRA_VIEWER_DIST", raising=False)
    assert runtime.step_command("train", ["--scene", "p"]) == [str(app / "spectra-capture.exe"), "train", "--scene", "p"]
    assert runtime.viewer_dist() == res / "viewer"
    assert runtime.node_command("splat-transform") == [
        str(res / "node" / "node.exe"), str(res / "node" / "node_modules" / "@playcanvas/splat-transform/bin/cli.mjs")]
    # the training environment stays outside the app folder, so updates never touch it
    assert runtime.training_home() == tmp_path / "local" / "SpectraTraining"
    monkeypatch.setenv("SPECTRA_TRAINING_HOME", str(tmp_path / "checkout" / "capture"))
    assert runtime.training_home() == tmp_path / "checkout" / "capture"
    cmd = training_setup_command(runtime.training_home())
    assert cmd[cmd.index("-Root") + 1] == str(tmp_path / "checkout" / "capture")
    assert cmd[cmd.index("-Uv") + 1] == str(res / "tools" / "uv.exe")
    assert cmd[cmd.index("-AppCli") + 1] == str(app / "spectra-capture.exe")
    assert cmd[cmd.index("-File") + 1] == str(res / "scripts" / "setup-train.ps1")


# ---------------------------------------------------------------- server routes


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.delenv("SPECTRA_TRAINING_HOME", raising=False)
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html>", encoding="utf-8")
    st = AppState(Library(tmp_path / "projects"), dist, tmp_path / "prefs.json")
    httpd = make_server(st, 0)
    serve_in_thread(httpd)
    yield st, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    st.apply_prefs({})


def test_update_routes(server):
    import json

    st, base = server
    assert req(base, "GET", "/api/updates", token=st.token)[0] == 501  # no updater attached
    vp = FakeVelopack(Info("0.5.1"))
    st.updater = Updater(manager=vp, prefs=st.prefs, busy=st.busy)
    st.argv = ["--projects", "D:/scans"]
    quits = []
    code, body, _ = req(base, "GET", "/api/updates", token=st.token)
    assert code == 200 and json.loads(body)["state"] == "idle"
    assert json.loads(req(base, "GET", "/api/info", token=st.token)[1])["installed"] is True
    req(base, "POST", "/api/updates/check", {}, token=st.token)
    wait_for(st.updater, "available")
    assert req(base, "POST", "/api/updates/restart", {}, token=st.token)[0] == 409  # nothing downloaded yet
    req(base, "POST", "/api/updates/download", {}, token=st.token)
    wait_for(st.updater, "ready")
    assert req(base, "POST", "/api/updates/restart", {}, token=st.token)[0] == 409  # no window or main loop to close
    st.quit = lambda: quits.append("quit")
    assert req(base, "POST", "/api/updates/restart", {}, token=st.token)[0] == 200
    time.sleep(0.5)
    assert quits == ["quit"] and vp.applied == [("0.5.1", False, True, ["--projects", "D:/scans"])]
    # File > Exit
    assert req(base, "POST", "/api/quit", {}, token=st.token)[0] == 200
    time.sleep(0.4)
    assert quits == ["quit", "quit"]
    assert req(base, "POST", "/api/quit", {})[0] == 401  # needs the session like every route


def test_training_folder_preference(server, tmp_path):
    import json

    st, base = server
    info = json.loads(req(base, "GET", "/api/info", token=st.token)[1])
    assert info["training"]["home"] == info["training"]["defaultHome"]
    other = tmp_path / "checkout" / "capture"
    assert req(base, "PUT", "/api/prefs", {"trainingHome": str(other), "units": "m"}, token=st.token)[0] == 200
    info = json.loads(req(base, "GET", "/api/info", token=st.token)[1])
    assert Path(info["training"]["home"]) == other and not info["training"]["ready"]
    assert st.job_env() == {"SPECTRA_TRAINING_HOME": str(other)}  # the processing steps train there too
    req(base, "PUT", "/api/prefs", {"trainingHome": None}, token=st.token)
    info = json.loads(req(base, "GET", "/api/info", token=st.token)[1])
    assert info["training"]["home"] == info["training"]["defaultHome"]


def test_updater_without_velopack_install():
    # in a source checkout, velopack's UpdateManager can't find an installed app: no manager, no crash
    up = Updater()
    assert up.mgr is None and up.status()["installed"] is False
    assert updates.how_to_update() == updates.SOURCE_HOW_TO


def test_a_second_copy_gets_its_own_port(tmp_path):
    # Windows lets a second socket share a port under SO_REUSEADDR; requests would then reach either copy
    def state():
        return AppState(Library(tmp_path / "projects"), tmp_path, tmp_path / "prefs.json")

    first = make_server(state(), 0)
    port = first.server_address[1]
    second = make_server(state(), port)
    try:
        assert second.server_address[1] != port
    finally:
        first.server_close()
        second.server_close()
