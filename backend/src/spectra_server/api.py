"""HTTP and WebSocket routes.

Scenes (same contract as the viewer's dev server, viewer/server/scenes.ts):
  GET  /api/scenes                     [{name, title}]
  GET  /scenes/<name>/<file>           files from scenes/<name>/web only
  PUT  /api/scenes/<name>/rooms        {rooms, floors?}

Devices and nodes:
  GET  /api/devices, /api/devices/<id>, /api/devices/<id>/history?hours=24
  PATCH /api/devices/<id>              {name?, owner?, hidden?, notes?, category?, linkId?}
  PUT/DELETE /api/devices/<id>/pin     {x, y?, z, floor?}
  POST/DELETE /api/devices/<id>/block  Sinkhole client-block / client-unblock
  DELETE /api/devices/<id>             forget it and its history
  GET  /api/nodes;  PATCH/DELETE /api/nodes/<id>
  GET  /api/timeline?hours=24          positions and events for the scrubber
  WS   /api/live                       hello snapshot, then devices/nodes/status/event messages
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .hub import Invalid, NotFound
from .scene import NAME, House, scene_file
from .security import COOKIE

log = logging.getLogger("spectra.api")
router = APIRouter()

TYPES = {
    ".json": "application/json; charset=utf-8", ".glb": "model/gltf-binary", ".gltf": "model/gltf+json",
    ".spz": "application/octet-stream", ".ply": "application/octet-stream", ".sog": "application/octet-stream",
    ".rad": "application/octet-stream", ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp",
}
VERSION = "0.3.0"


def _hub(request: Request):
    return request.app.state.hub


def _err(exc: Exception) -> HTTPException:
    if isinstance(exc, NotFound):
        return HTTPException(404, f"not found: {exc}")
    return HTTPException(400, str(exc))


# session --------------------------------------------------------------------------------------

class PairBody(BaseModel):
    key: str = Field(max_length=200)


@router.get("/api/health")
async def health(request: Request):
    return {"ok": True, "version": VERSION, "scene": request.app.state.settings.scene}


@router.get("/api/session")
async def session(request: Request):
    access = request.app.state.access
    headers = {k.lower(): v for k, v in request.headers.items()}
    return {"auth": access.auth, "paired": access.authed(headers), "scene": request.app.state.settings.scene}


@router.post("/api/pair")
async def pair(body: PairBody, request: Request):
    access = request.app.state.access
    ok = access.try_pair(request.client.host if request.client else "", body.key)
    if ok is None:
        raise HTTPException(429, "too many wrong keys from this address; wait 10 minutes")
    if not ok:
        raise HTTPException(403, "that isn't this Spectra's pairing key")
    resp = JSONResponse({"ok": True})
    resp.set_cookie(COOKIE, access.token, max_age=400 * 86400, httponly=True, samesite="strict",
                    secure=request.url.scheme == "https", path="/")
    return resp


@router.post("/api/unpair")
async def unpair():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


# scenes ---------------------------------------------------------------------------------------

@router.get("/api/scenes")
async def scenes(request: Request):
    root: Path = request.app.state.settings.scenes_dir
    out = []
    if root.exists():
        for d in sorted(root.iterdir()):
            f = d / "web" / "scene.json"
            if NAME.match(d.name) and f.exists():
                try:
                    out.append({"name": d.name, "title": json.loads(f.read_text(encoding="utf-8")).get("name", d.name)})
                except ValueError:
                    continue
    return out


def validate_rooms(rooms) -> list[dict]:
    if not isinstance(rooms, list):
        raise ValueError("rooms must be an array")
    out = []
    for i, r in enumerate(rooms):
        if not isinstance(r, dict):
            raise ValueError(f"room {i}: must be an object")
        if not isinstance(r.get("id"), str) or not r["id"]:
            raise ValueError(f"room {i}: id missing")
        if not isinstance(r.get("name"), str) or len(r["name"]) > 80:
            raise ValueError(f"room {i}: bad name")
        if not isinstance(r.get("floor"), (int, float)) or isinstance(r.get("floor"), bool):
            raise ValueError(f"room {i}: floor missing")
        poly = r.get("polygon")
        if not isinstance(poly, list) or len(poly) < 3:
            raise ValueError(f"room {i}: polygon needs 3+ points")
        pts = []
        for p in poly:
            if (not isinstance(p, list) or len(p) != 2
                    or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in p)):
                raise ValueError(f"room {i}: polygon points must be [x, z]")
            pts.append([float(p[0]), float(p[1])])
        out.append({"id": r["id"][:64], "name": r["name"].strip() or "Room", "floor": r["floor"], "polygon": pts})
    return out


@router.put("/api/scenes/{name}/rooms")
async def put_rooms(name: str, request: Request):
    settings = request.app.state.settings
    path = scene_file(settings.scenes_dir, name, "scene.json")
    if path is None or not path.exists():
        raise HTTPException(404, "scene not found")
    raw = await request.body()
    if len(raw) > 1_000_000:
        raise HTTPException(413, "body too large")
    try:
        body = json.loads(raw)
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["rooms"] = validate_rooms(body.get("rooms"))
    except (ValueError, AttributeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    for f in body.get("floors") or []:
        target = next((x for x in manifest.get("floors", []) if isinstance(f, dict) and x.get("id") == f.get("id")), None)
        if target and isinstance(f.get("name"), str):
            target["name"] = f["name"][:60]
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    tmp.replace(path)
    if name == settings.scene:
        _hub(request).set_house(House.from_manifest(manifest))
    return {"ok": True, "rooms": len(manifest["rooms"])}


@router.api_route("/scenes/{name}/{file:path}", methods=["GET", "HEAD"])
async def scene_asset(name: str, file: str, request: Request):
    path = scene_file(request.app.state.settings.scenes_dir, name, file)
    if path is None:
        raise HTTPException(403, "forbidden")
    if not path.is_file():
        raise HTTPException(404, "not found")
    cache = "no-cache" if path.name == "scene.json" else "max-age=300"
    return FileResponse(path, media_type=TYPES.get(path.suffix.lower(), "application/octet-stream"),
                        headers={"Cache-Control": cache})


# devices --------------------------------------------------------------------------------------

class DevicePatch(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    owner: str | None = None
    hidden: bool | None = None
    notes: str | None = Field(default=None, max_length=500)
    category: str | None = None
    linkId: str | None = None


class PinBody(BaseModel):
    x: float
    y: float | None = None
    z: float
    floor: int | None = None


@router.get("/api/devices")
async def devices(request: Request):
    hub = _hub(request)
    now = hub.clock()
    return [d.public(now, hub.room_names) for d in hub.devices.values()]


@router.get("/api/devices/{device_id}")
async def device(device_id: str, request: Request):
    hub = _hub(request)
    try:
        return hub.device(device_id).public(hub.clock(), hub.room_names)
    except NotFound as exc:
        raise _err(exc) from exc


@router.patch("/api/devices/{device_id}")
async def patch_device(device_id: str, body: DevicePatch, request: Request):
    hub = _hub(request)
    try:
        dev = hub.update_device(device_id, body.model_dump(exclude_unset=True))
    except (NotFound, Invalid) as exc:
        raise _err(exc) from exc
    return dev.public(hub.clock(), hub.room_names)


@router.put("/api/devices/{device_id}/pin")
async def pin(device_id: str, body: PinBody, request: Request):
    hub = _hub(request)
    try:
        dev = hub.pin_device(device_id, body.x, body.y, body.z, body.floor)
    except (NotFound, Invalid) as exc:
        raise _err(exc) from exc
    return dev.public(hub.clock(), hub.room_names)


@router.delete("/api/devices/{device_id}/pin")
async def unpin(device_id: str, request: Request):
    hub = _hub(request)
    try:
        dev = hub.unpin_device(device_id)
    except NotFound as exc:
        raise _err(exc) from exc
    return dev.public(hub.clock(), hub.room_names)


async def _block(device_id: str, request: Request, blocked: bool):
    from .integrations.sinkhole import NotConnected

    hub = _hub(request)
    try:
        dev = await hub.set_blocked(device_id, blocked)
    except NotConnected as exc:
        raise HTTPException(503, str(exc)) from exc
    except (NotFound, Invalid) as exc:
        raise _err(exc) from exc
    return dev.public(hub.clock(), hub.room_names)


@router.post("/api/devices/{device_id}/block")
async def block(device_id: str, request: Request):
    return await _block(device_id, request, True)


@router.delete("/api/devices/{device_id}/block")
async def unblock(device_id: str, request: Request):
    return await _block(device_id, request, False)


@router.delete("/api/devices/{device_id}")
async def forget(device_id: str, request: Request):
    try:
        _hub(request).forget_device(device_id)
    except NotFound as exc:
        raise _err(exc) from exc
    return Response(status_code=204)


@router.get("/api/devices/{device_id}/history")
async def history(device_id: str, request: Request, hours: float = 24):
    try:
        return _hub(request).history(device_id, min(max(hours, 0.1), 24 * 7))
    except NotFound as exc:
        raise _err(exc) from exc


@router.get("/api/timeline")
async def timeline(request: Request, hours: float = 24):
    return _hub(request).timeline(min(max(hours, 0.1), 24 * 7))


@router.get("/api/status")
async def status(request: Request):
    hub = _hub(request)
    snap = hub.snapshot()
    return {"status": snap["status"], "features": snap["features"], "learning": snap["learning"],
            "devices": len(hub.devices), "nodes": len(hub.nodes)}


# nodes ----------------------------------------------------------------------------------------

@router.get("/api/nodes")
async def nodes(request: Request):
    hub = _hub(request)
    now = hub.clock()
    return [n.public(now) for n in hub.nodes.values()]


@router.patch("/api/nodes/{node_id}")
async def patch_node(node_id: str, request: Request):
    hub = _hub(request)
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise Invalid("body must be an object")
        node = hub.update_node(node_id, body)
        hub.tick_locate()
    except ValueError as exc:  # Invalid, and bad JSON
        raise HTTPException(400, str(exc)) from exc
    except NotFound as exc:
        raise _err(exc) from exc
    return node.public(hub.clock())


@router.delete("/api/nodes/{node_id}")
async def delete_node(node_id: str, request: Request):
    try:
        _hub(request).forget_node(node_id)
    except NotFound as exc:
        raise _err(exc) from exc
    return Response(status_code=204)


# integrations ---------------------------------------------------------------------------------

@router.post("/api/integrations/netpulse/{secret}")
async def netpulse_webhook(secret: str, request: Request):
    import hmac

    app = request.app
    expected = app.state.webhook_secret
    if not expected or not hmac.compare_digest(secret, expected):
        raise HTTPException(404, "not found")
    if app.state.hub.netpulse is None:
        raise HTTPException(503, "NetPulse isn't set up: set SPECTRA_NETPULSE_URL")
    raw = await request.body()
    if len(raw) > 64_000:
        raise HTTPException(413, "body too large")
    try:
        matched = app.state.hub.netpulse.handle_webhook(json.loads(raw))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "matched": matched}


# live -----------------------------------------------------------------------------------------

@router.websocket("/api/live")
async def live(ws: WebSocket):
    hub = ws.app.state.hub
    await ws.accept()
    sub = hub.subscribe()
    try:
        await ws.send_text(json.dumps(hub.snapshot(), separators=(",", ":")))

        async def sender():
            while True:
                try:
                    data = await asyncio.wait_for(sub.queue.get(), timeout=25)
                except TimeoutError:
                    data = '{"t":"ping"}'
                await ws.send_text(data)

        async def receiver():
            while True:
                msg = await ws.receive_text()
                if len(msg) > 4096:
                    continue
                try:
                    data = json.loads(msg)
                except ValueError:
                    continue
                if isinstance(data, dict) and data.get("op") == "resync":
                    sub.put(json.dumps(hub.snapshot(), separators=(",", ":")))

        tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver())]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        for t in done:
            exc = t.exception()
            if exc and not isinstance(exc, (WebSocketDisconnect, RuntimeError)):
                log.debug("live socket: %s", exc)
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(sub)
