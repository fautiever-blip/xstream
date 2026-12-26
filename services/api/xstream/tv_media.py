"""TV guide and playback. The resolver stays on loopback, behind device grants."""
import asyncio
import json
import secrets
import time
from typing import Literal
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import quality
from .accounts import account_context, limit_in_memory, no_store
from .packed import pack
from .protected_media import issue_grant, schedule_preload
from .store import digest

router = APIRouter(prefix="/api/v1/tv")
PRIVATE_SECONDS = 15 * 60


def grant_private(db, device_id):
    secret = secrets.token_urlsafe(32)
    db.execute("INSERT OR REPLACE INTO tv_private(device_id, token_hash, expires) VALUES(?,?,?)",
               (device_id, digest(secret), int(time.time()) + PRIVATE_SECONDS))
    return secret


def check_private(store, account, secret):
    if not account or not secret:
        return False
    with store.db() as db:
        return bool(db.execute(
            "SELECT 1 FROM tv_private WHERE device_id=? AND token_hash=? AND expires>?",
            (account["id"], digest(secret), int(time.time()))).fetchone())


class NoSignal(HTTPException):
    """No se abrió la señal. ``cause`` dice de quién es el fallo, para el panel.

    off: el proveedor no emite el canal; provider: el proveedor falló; blocked: usa una dirección que
    no está permitida aquí; server: Xstream no contestó; signal: no se sabe."""

    def __init__(self, cause="signal"):
        off = cause == "off"
        super().__init__(410 if off else 503, "Este canal no tiene señal ahora. Prueba con otro." if off
                         else "La señal no está disponible. Prueba de nuevo en unos minutos.")
        self.cause = cause


async def origin(app, path, method="GET"):
    try:
        response = await app.upstream.request(method, path, headers={"Accept-Encoding": "gzip"})
    except httpx.HTTPError:
        raise NoSignal("server") from None
    cause = "signal"
    try:
        payload = response.json()
        if isinstance(payload, dict):
            if response.is_success:
                return payload
            if payload.get("cause") in ("off", "provider", "blocked"):
                cause = payload["cause"]
    except ValueError:
        pass
    raise NoSignal(cause)


async def silent_channels(app):
    """Los canales que ahora no emiten y desde cuándo. Sin esa lista, la guía sale como siempre."""
    try:
        off = (await origin(app, "/api/live/off")).get("off")
    except HTTPException:
        off = None
    return {str(k): v for k, v in off.items() if isinstance(v, int)} if isinstance(off, dict) else {}


async def channels(app):
    # Never forward the resolver's addresses, credentials or arbitrary channel codes.
    async with app.guide_lock:
        if app.guide_until < time.monotonic():
            raw, off = await asyncio.gather(origin(app, "/api/live?limit=5000"), silent_channels(app))
            result = {}
            for item in raw.get("items", []):
                code = str(item.get("channelCode") or "")
                if not code or "/" in code or code in (".", ".."):
                    continue
                key = digest(code)
                restricted = str(item.get("restricted", "1")).lower() not in ("0", "false")
                entry = {k: item[k] for k in ("name", "channelCode", "tags", "posterList", "quality") if k in item}
                entry.update(channelKey=key, restricted=restricted)
                if code in off:
                    entry["off"] = off[code]
                result[key] = entry
            # Se separa y se prepara para buscar aquí, una vez por descarga, y no en cada petición.
            lists = {private: [c for c in result.values() if c["restricted"] == private] for private in (False, True)}
            # El número de un canal no cambia porque otro se quede sin señal; el orden sí: esos van al final.
            app.guide_numbers = {c["channelKey"]: n for group in lists.values() for n, c in enumerate(group, 1)}
            for group in lists.values():
                group.sort(key=lambda c: "off" in c)
            text = {key: f"{c.get('name')} {c['channelCode']} {c.get('tags')}".casefold() for key, c in result.items()}
            whole = {"total": len(lists[False]), "items": lists[False]}
            app.guide_body = await run_in_threadpool(
                lambda: pack(json.dumps(whole, ensure_ascii=False, separators=(",", ":")).encode(), 6))
            app.guide_lists, app.guide_text = lists, text
            app.guide, app.guide_until = result, time.monotonic() + 60
    return app.guide


async def guide(app, private, offset, size, query=""):
    await channels(app)
    items = app.guide_lists[private]
    if query:
        query, text = query.casefold(), app.guide_text
        items = [c for c in items if query in text[c["channelKey"]]]
    return {"total": len(items), "items": items[offset:offset + size]}


class Favorite(BaseModel):
    code: str = Field(min_length=1, max_length=256)
    present: bool


def active_viewer(request):
    viewer = account_context(request, require_plan=True)
    if not viewer:
        raise HTTPException(401, "Inicia sesión con una suscripción activa")
    return viewer["user_id"]


@router.get("/favorites")
async def favorites(request: Request):
    uid = active_viewer(request)
    app = request.app.state
    guide = await channels(app)
    with app.store.db() as db:
        rows = db.execute("SELECT channel FROM live_shelf WHERE user_id=? AND favorite=1", (uid,))
        return no_store({"channels": [guide[key]["channelCode"] for key, in rows
                                      if key in guide and not guide[key]["restricted"]]})


@router.post("/favorites")
async def set_favorite(data: Favorite, request: Request):
    uid = active_viewer(request)
    limit_in_memory(request, "channel-favorite", 60)
    app = request.app.state
    key = digest(data.code)
    item = (await channels(app)).get(key)
    if not item or item["restricted"]:
        raise HTTPException(404, "Canal no disponible")
    with app.store.db() as db:
        db.execute("""INSERT INTO live_shelf(user_id,channel,favorite) VALUES(?,?,?)
                      ON CONFLICT(user_id,channel) DO UPDATE SET favorite=excluded.favorite""",
                   (uid, key, data.present))
    return no_store({"present": data.present})


class Access(BaseModel):
    access: str = Field(default="", max_length=64)
    hevc: bool = False


class TvPreload(BaseModel):
    kind: Literal["vod", "live", "adult"] = "vod"
    item: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]{1,128}$")
    episode: int = Field(default=1, ge=1, le=10000)
    access: str = Field(default="", max_length=64)
    hevc: bool = False


@router.post("/lock")
def lock(body: Access, request: Request):
    with request.app.state.store.db() as db:
        db.execute("DELETE FROM tv_private WHERE token_hash=?", (digest(body.access),))
    return no_store({"locked": True})


@router.post("/playback/{kind}/{key}")
async def start(kind: str, key: str, data: Access, request: Request):
    app = request.app.state
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    user = app.store.device(token) if scheme.lower() == "bearer" else None
    live = kind == "live"
    web_session = None
    if live and "authorization" not in request.headers:
        user = account_context(request)
        if not user:
            raise HTTPException(401, "Inicia sesión para ver TV en vivo")
        if not user["entitled"]:
            raise HTTPException(403, "Necesitas una suscripción activa")
        web_session = user["token_hash"]
    elif not user:
        raise HTTPException(401, "Vincula el televisor con un plan activo")
    limit_in_memory(request, "playback", 60)
    if live:
        item = (await channels(app)).get(key)
        if not item or (web_session and item["restricted"]):
            raise HTTPException(404, "Canal no disponible")
        private = item["restricted"]
        path = "/api/live/play/" + quote(item["channelCode"], safe="")
    elif kind == "adult":
        private = True
        path = "/api/play/" + quote(key, safe="") + f"?quality=720&episode=1&hevc={int(data.hevc)}"
    else:
        raise HTTPException(404, "Contenido no disponible")
    if private and not check_private(app.store, user, data.access):
        raise HTTPException(403, "Vuelve a introducir el PIN")
    if not live:
        with app.store.db() as db:
            hidden = db.execute("SELECT 1 FROM catalog_overrides WHERE content_id=? AND hidden=1", (key,)).fetchone()
        if hidden or not app.catalog or not app.catalog.private_title(key):
            raise HTTPException(404, "Título no disponible")
    with quality.attempt(app, None if web_session else user["id"], key, live=live) as play:
        result = await origin(app, path, "POST")
        if live and result.get("sessionId") != "live_" + item["channelCode"].strip():
            raise HTTPException(502, "El canal no corresponde con la sesión")
        grant = issue_grant(request, result, user, web_session, live=live,
                            private=digest(data.access) if private else None, hevc=data.hevc)
        play["codec"] = grant["codec"]
    if live and not private:
        with app.store.db(revokes=False) as db:
            db.execute("""INSERT INTO live_shelf(user_id,channel,watched) VALUES(?,?,?)
                          ON CONFLICT(user_id,channel) DO UPDATE SET watched=excluded.watched""",
                       (user["user_id"], key, time.time_ns()))
    return no_store(grant)


@router.post("/preload", status_code=202)
async def tv_preload(data: TvPreload, request: Request):
    app = request.app.state
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    user = app.store.device(token) if scheme.lower() == "bearer" else None
    if not user:
        raise HTTPException(401, "Vincula el televisor con un plan activo")
    limit_in_memory(request, "preload", 120)
    if data.kind == "live":
        item = (await channels(app)).get(data.item)
        if not item:
            raise HTTPException(404, "Canal no disponible")
        if item["restricted"] and not check_private(app.store, user, data.access):
            raise HTTPException(403, "Vuelve a introducir el PIN")
        schedule_preload(app, kind="live", key=item["channelCode"], hevc=data.hevc)
    elif data.kind == "adult":
        if not check_private(app.store, user, data.access):
            raise HTTPException(403, "Vuelve a introducir el PIN")
        with app.store.db() as db:
            hidden = db.execute("SELECT 1 FROM catalog_overrides WHERE content_id=? AND hidden=1", (data.item,)).fetchone()
        if hidden or not app.catalog or not app.catalog.private_title(data.item):
            raise HTTPException(404, "Título no disponible")
        schedule_preload(app, kind="adult", key=data.item, episode=1, hevc=data.hevc)
    else:
        with app.store.db() as db:
            hidden = db.execute("SELECT 1 FROM catalog_overrides WHERE content_id=? AND hidden=1", (data.item,)).fetchone()
        if hidden:
            raise HTTPException(404, "Título no disponible")
        if app.catalog is not None and app.catalog.get_item(data.item) is None:
            raise HTTPException(404, "Título no disponible")
        schedule_preload(app, kind="vod", key=data.item, episode=data.episode, hevc=data.hevc)
    return no_store({"queued": True}, 202)
