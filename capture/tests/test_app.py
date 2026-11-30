"""The local app server: access control, projects, measurements, jobs."""

import json
import time
import urllib.error
import urllib.request

import pytest

from spectra_capture import synth
from spectra_capture.app.projects import Library, validate_measurements
from spectra_capture.app.server import AppState, make_server, serve_in_thread


@pytest.fixture
def app(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>Spectra</title>", encoding="utf-8")
    (dist / "app.js").write_text("console.log(1)", encoding="utf-8")
    st = AppState(Library(tmp_path / "projects"), dist, tmp_path / "prefs.json")
    httpd = make_server(st, 0)
    serve_in_thread(httpd)
    yield st, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def req(base, method, path, body=None, token=None, headers=None, raw=None):
    h = dict(headers or {})
    if token:
        h["X-Spectra-Token"] = token
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    r = urllib.request.Request(base + path, method=method, data=data, headers=h)
    try:
        with urllib.request.urlopen(r) as f:
            return f.status, f.read(), dict(f.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def test_access_control(app):
    st, base = app
    assert req(base, "GET", "/api/info")[0] == 401
    assert req(base, "GET", "/api/info", token="wrong")[0] == 401
    assert req(base, "GET", "/api/info", token=st.token)[0] == 200
    assert req(base, "GET", "/api/info", token=st.token, headers={"Host": "evil.example:80"})[0] == 421
    assert req(base, "GET", "/")[0] == 401  # the page itself needs the session
    assert req(base, "GET", "/app.js")[0] == 200  # static code doesn't
    # the window's first load trades the token for an HttpOnly, SameSite=Strict cookie
    r = urllib.request.Request(f"{base}/?t={st.token}")

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(NoRedirect())
    try:
        opener.open(r)
    except urllib.error.HTTPError as e:
        assert e.code == 302
        cookie = e.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert req(base, "GET", "/api/info", headers={"Cookie": cookie.split(";")[0]})[0] == 200


def test_projects_and_files(app, tmp_path):
    st, base = app
    mesh = tmp_path / "room.obj"
    synth.house_mesh().export(str(mesh))
    s, body, _ = req(base, "POST", "/api/projects", {"name": "Kitchen", "kind": "mesh", "mesh": str(mesh)}, st.token)
    assert s == 201
    out = json.loads(body)
    pid = out["project"]["id"]
    assert pid == "kitchen" and [x["id"] for x in out["job"]["steps"]] == ["mesh", "web"]
    for _ in range(300):
        job = json.loads(req(base, "GET", f"/api/jobs/{out['job']['id']}?since=0", token=st.token)[1])
        if job["state"] not in ("queued", "running"):
            break
        time.sleep(0.2)
    assert job["state"] == "done", job["error"]
    assert any("world mesh" in line["text"] for line in job["lines"])
    proj = json.loads(req(base, "GET", f"/api/projects/{pid}", token=st.token)[1])
    assert proj["ready"] and [s["done"] for s in proj["steps"]] == [True, True]

    assert req(base, "GET", f"/p/{pid}/web/scene.json", token=st.token)[0] == 200
    assert req(base, "GET", f"/p/{pid}/world/mesh_world.glb", token=st.token)[0] == 200
    assert req(base, "GET", f"/p/{pid}/project.json", token=st.token)[0] == 403
    assert req(base, "GET", f"/p/{pid}/web/../project.json", token=st.token)[0] == 403
    assert req(base, "GET", f"/p/{pid}/web/scene.json")[0] == 401
    assert req(base, "GET", "/p/..%2F..%2Fx/web/a", token=st.token)[0] == 404

    doc = {"version": 1, "calibration": None, "items": [
        {"id": "a1", "type": "distance", "name": "Wall", "points": [[0, 0, 0], [1, 0, 0]], "visible": True}]}
    assert req(base, "PUT", f"/api/projects/{pid}/measurements", doc, st.token)[0] == 200
    assert json.loads(req(base, "GET", f"/api/projects/{pid}/measurements", token=st.token)[1])["items"][0]["name"] == "Wall"
    bad = {"items": [{"id": "x", "type": "distance", "points": [[0, 0]]}]}
    assert req(base, "PUT", f"/api/projects/{pid}/measurements", bad, st.token)[0] == 400

    assert req(base, "PATCH", f"/api/projects/{pid}", {"name": "Kitchen 2"}, st.token)[0] == 200
    s, body, _ = req(base, "DELETE", f"/api/projects/{pid}", token=st.token)
    assert s == 200 and ".trash" in json.loads(body)["trash"]
    assert json.loads(req(base, "GET", "/api/projects", token=st.token)[1]) == []


def test_writes_only_where_the_user_chose(app, tmp_path):
    st, base = app
    target = tmp_path / "out.csv"
    assert req(base, "POST", f"/api/write?path={target}", raw=b"a,b", token=st.token)[0] == 400
    st.save_paths.add(str(target))  # what a save dialog does
    assert req(base, "POST", f"/api/write?path={target}", raw=b"a,b", token=st.token)[0] == 200
    assert target.read_bytes() == b"a,b"
    assert req(base, "POST", f"/api/write?path={target}", raw=b"again", token=st.token)[0] == 400  # one use


def test_new_project_validation(app):
    st, base = app
    assert req(base, "POST", "/api/projects", {"kind": "posed"}, st.token)[0] == 400
    assert req(base, "POST", "/api/projects", {"kind": "posed", "capture": "C:/nope/x.zip"}, st.token)[0] == 400
    assert req(base, "POST", "/api/projects", {"kind": "weird", "mesh": "x"}, st.token)[0] == 400


def test_measurement_validation():
    ok = {"items": [{"id": "a", "type": "area", "name": "Floor", "points": [[0, 0, 0], [1, 0, 0], [1, 0, 1]]}],
          "calibration": {"scale": 1.002}}
    assert validate_measurements(ok) is ok
    for bad in ({"items": "x"}, {"items": [{"id": "a", "type": "nope"}]},
                {"items": [{"id": "a", "type": "point", "points": [[0, 0, float("nan")]]}]},
                {"items": [], "calibration": {"scale": 5}}):
        with pytest.raises(ValueError):
            validate_measurements(bad)
