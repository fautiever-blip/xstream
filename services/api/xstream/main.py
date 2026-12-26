import asyncio
from collections import OrderedDict
import json
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from pydantic import BaseModel, Field, StringConstraints

from .analytics import realtime
from .accounts import (Attempts, account_context, forgive, hash_password, limit as auth_limit, limit_in_memory,
                       router as accounts_router, setup_accounts)
from .catalog import Catalog
from .config import CATALOG_DB
from .store import Store, issue_device
from .protected_media import issue_grant, router as media_router, schedule_preload, setup_media
from .client_api import router as client_router
from .packed import build, pack, packed_json
from . import access, changes, identity, library, quality, sessions, support, thumbs, tv_media
from .tv import router as tv_router, SCHEMA as TV_SCHEMA

ROOT = Path(__file__).resolve().parents[3]
auth = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(auth)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Platform = Literal["pwa", "roku", "tizen", "webos", "android-tv", "tvos", "other"]


class UserInput(BaseModel):
    name: Name
    enabled: bool = True


class SubscriptionInput(BaseModel):
    plan: Name
    expires_on: date | None = None
    enabled: bool = True


class DeviceInput(BaseModel):
    name: Name
    user_id: int
    platform: Platform


class Toggle(BaseModel):
    enabled: bool


class CatalogOverride(BaseModel):
    featured: bool = False
    hidden: bool = False


class Event(BaseModel):
    name: Literal["heartbeat", "play_request", "first_frame", "play_error", "play_end"]
    startup_ms: Annotated[int, Field(ge=0, le=180000)] | None = None


class WebEvent(BaseModel):
    name: Literal["play_request", "first_frame", "stall", "play_fallback", "play_error"]
    kind: Literal["vod", "live"]
    key: Annotated[str, Field(min_length=1, max_length=160)]
    episode: Annotated[int, Field(ge=1, le=10000)] = 1
    codec: Literal["hevc", "h264"] | None = None
    ms: Annotated[int, Field(ge=0, le=180000)] | None = None
    position: Annotated[int, Field(ge=0, le=1000000)] | None = None
    detail: Annotated[str, Field(max_length=120)] | None = None


class Playback(BaseModel):
    episode: Annotated[int, Field(ge=1, le=10000)] = 1
    quality: Literal["720", "1080"] = "720"
    retry: bool = False
    hevc: bool = False
    model_config = {"extra": "forbid"}


class Preload(BaseModel):
    kind: Literal["vod", "live"] = "vod"
    key: Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]{1,128}$")]
    episode: Annotated[int, Field(ge=1, le=10000)] = 1
    hevc: bool = False
    model_config = {"extra": "forbid"}


class BodyLimit:
    """Reject oversized requests before FastAPI decodes JSON, including streamed requests."""

    def __init__(self, app, maximum=1024 * 1024):
        self.app, self.maximum = app, maximum

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length", b"0")
        if not length.isdigit() or len(length) > 20 or int(length) > self.maximum:
            return await JSONResponse({"detail": "Solicitud demasiado grande"}, 413)(scope, receive, send)
        if scope["method"] in ("GET", "HEAD", "OPTIONS") and length == b"0":
            return await self.app(scope, receive, send)
        data = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            chunk = event.get("body", b"")
            if len(data) + len(chunk) > self.maximum:
                return await JSONResponse({"detail": "Solicitud demasiado grande"}, 413)(scope, receive, send)
            data.extend(chunk)
            if not event.get("more_body"):
                break

        async def replay():
            nonlocal data
            if data is None:
                return await receive()
            body, data = bytes(data), None
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)


class MediaSafeGZipMiddleware(GZipMiddleware):
    """Skip video/mp2t segments and JPEG thumbnails: they are already compressed and only cost CPU."""

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path", "").endswith((".ts", ".jpg")):
            await self.app(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


class PrivateData:
    """Rechaza escrituras desde otros orígenes y prohíbe guardar en caché lo privado."""

    def __init__(self, app, browser_origins=()):
        self.app, self.browser_origins = app, browser_origins

    def writers(self, path, headers):
        """Las páginas que pueden escribir en ``path``. El panel tiene la suya y la web no entra en ella."""
        panel = os.getenv("XSTREAM_ADMIN_ORIGIN", "").rstrip("/")
        if not (panel and path.startswith("/api/v1/admin/")):
            return {os.getenv("XSTREAM_PWA_ORIGIN", "https://ogcorps.com").rstrip("/"), *self.browser_origins}
        # Por el túnel SSH el panel se abre en este mismo puerto, sin pasar por el proxy.
        host = headers.get("host", "")
        direct = "x-forwarded-for" not in headers and re.fullmatch(r"(127\.0\.0\.1|localhost)(:\d+)?", host)
        return {panel, "http://" + host} if direct else {panel}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        if scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            if origin and origin not in self.writers(path, headers):
                return await JSONResponse({"detail": "Origen no autorizado"}, status_code=403)(scope, receive, send)
        if not path.startswith(("/api/v1/", "/hls_h264/")) or path.startswith(("/api/v1/catalog", thumbs.PREFIX)):
            return await self.app(scope, receive, send)

        async def send_private(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "private, no-store"
            await send(message)

        await self.app(scope, receive, send_private)


def create_app(db=CATALOG_DB, state_db=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.guide_lock = asyncio.Lock()
        app.state.guide_until = 0
        app.state.direct_live = os.getenv("XSTREAM_DIRECT_LIVE") == "1"
        app.state.preparing = {}
        app.state.warm_tasks = set()
        app.state.preloading = {}
        app.state.preload_sem = asyncio.Semaphore(4)
        app.state.live_segments = OrderedDict()
        app.state.live_windows = OrderedDict()
        app.state.live_seg_bytes = OrderedDict()
        app.state.vod_playlists = OrderedDict()
        app.state.vod_raw_segs = OrderedDict()
        app.state.vod_track_segs = OrderedDict()
        app.state.inflight_media = {}
        app.state.checked_grants = OrderedDict()
        app.state.watching = OrderedDict()
        app.state.audio_tracks = OrderedDict()
        app.state.remux = asyncio.Semaphore(6)
        state_path = state_db or os.getenv("XSTREAM_STATE_DB", "data/admin.sqlite")
        app.state.store = Store(state_path)
        app.state.attempts = Attempts()
        app.state.thumbs = thumbs.open_thumbs(state_path)
        setup_accounts(app.state.store)
        with app.state.store.db() as conn:
            conn.executescript(identity.SCHEMA)
        setup_media(app.state.store)
        with app.state.store.db() as conn:
            conn.executescript(TV_SCHEMA)
            conn.executescript(changes.SCHEMA)
            conn.executescript(quality.SCHEMA)
        support.setup(app.state.store)
        library.setup_library(app.state.store)
        app.state.catalog = Catalog(db) if Path(db).is_file() else None

        @lru_cache(maxsize=128)
        def cached_page(q, kind, sort, limit, offset, genre, actor, hidden):
            return app.state.catalog.search(q, kind, sort, limit, offset, genre, actor, hidden)

        @lru_cache(maxsize=512)
        def catalog_body(q, kind, sort, limit, offset, genre, actor, hidden):
            rows, total = app.state.catalog.search_raw(q, kind, sort, limit, offset, genre, actor, hidden)
            return pack(b'{"items":[%b],"total":%d,"limit":%d,"offset":%d,"source":"full"}'
                        % (b",".join(rows), total, limit, offset))

        @lru_cache(maxsize=1)
        def facets_body():
            cat = app.state.catalog
            return pack(json.dumps({"genres": cat.get_genres(), "actors": cat.get_actors(200)},
                                   ensure_ascii=False, separators=(",", ":")).encode())

        @lru_cache(maxsize=8)
        def featured_body(keys):
            items = map(app.state.catalog.get_item_raw, keys)
            return pack(b'{"items":[%b]}' % b",".join(item for item in items if item))

        app.state.catalog_page = cached_page
        app.state.catalog_body = catalog_body
        app.state.featured_body = featured_body
        app.state.facets_body = facets_body

        async def warm_pages():
            """Deja hechas las primeras páginas que piden las apps al abrirse y al explorar."""
            cat = app.state.catalog
            if cat is None or cat.fast is None:
                return
            with app.state.store.db() as conn:
                hidden = frozenset(r[0] for r in conn.execute("SELECT content_id FROM catalog_overrides WHERE hidden=1"))
            pages = [("movie", "recent", 18, None), ("teleplay", "recent", 18, None), ("all", "recent", 18, "Animation")]
            pages += [(kind, sort, 36, None) for kind in ("all", "movie", "teleplay") for sort in ("recent", "score", "name")]
            pages += [("all", "recent", 120, genre["name"]) for genre in cat.get_genres()]
            await run_in_threadpool(facets_body)
            for kind, sort, limit, genre in pages:
                await run_in_threadpool(catalog_body, "", kind, sort, limit, 0, genre, None, hidden)
        upstream = os.getenv("XSTREAM_LEGACY_ORIGIN", "http://127.0.0.1:8081")
        headers = {}
        if os.getenv("XSTREAM_REQUIRE_ORIGIN_KEY") == "1":
            if upstream != "http://127.0.0.1:80":
                raise RuntimeError("Invalid internal origin")
            key = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "origin.key").read_text().strip()
            if not re.fullmatch("[0-9a-f]{64}", key):
                raise RuntimeError("Invalid origin credential")
            headers["X-Xstream-Origin-Key"] = key
        async with httpx.AsyncClient(base_url=upstream, headers=headers, trust_env=False,
                                     timeout=httpx.Timeout(95, connect=3)) as client:
            app.state.upstream = client
            warming = asyncio.create_task(warm_pages())
            app.state.warm_tasks.add(warming)
            warming.add_done_callback(app.state.warm_tasks.discard)
            try:
                yield
            finally:
                pending = list(app.state.preparing.values())
                preloads = [task for _, task in app.state.preloading.values()]
                warms = list(app.state.warm_tasks)
                for task in pending + preloads + warms:
                    task.cancel()
                await asyncio.gather(*(pending + preloads + warms), return_exceptions=True)
                if app.state.catalog:
                    app.state.catalog.close()
                app.state.store.close()
                await run_in_threadpool(app.state.thumbs.close)

    app = FastAPI(title="Xstream", version="1.0.0", lifespan=lifespan)

    app.include_router(accounts_router)
    app.include_router(identity.router)
    app.include_router(media_router)
    app.include_router(client_router)
    app.include_router(tv_router)
    app.include_router(tv_media.router)
    app.include_router(library.router)
    app.include_router(thumbs.router)

    browser_origins = [value.strip() for value in os.getenv("XSTREAM_BROWSER_ORIGINS", "").split(",") if value.strip()]
    app.add_middleware(PrivateData, browser_origins=browser_origins)
    app.add_middleware(MediaSafeGZipMiddleware, minimum_size=1024, compresslevel=4)
    if browser_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=browser_origins, allow_methods=["POST"],
            allow_headers=["Authorization", "Content-Type"], max_age=600,
        )

    app.add_middleware(BodyLimit)
    gate = access.from_env()

    def admin(request: Request, credentials: Credentials):
        """Deja pasar y devuelve el correo de quien entra."""
        # Lo que llega por el proxy trae X-Forwarded-For. Un túnel SSH a este puerto no, y le basta la clave.
        actor = gate.email(request) if gate and request.headers.get("x-forwarded-for") else None
        key = os.getenv("XSTREAM_ADMIN_TOKEN", "")
        if len(key) < 32:
            raise HTTPException(503, "Administración pendiente de configurar")
        candidate = credentials.credentials.encode() if credentials else b""
        if secrets.compare_digest(candidate, key.encode()):
            return actor
        peer = request.client.host if request.client else ""
        if candidate:
            auth_limit(request, "admin", 12)
        if candidate and len(candidate) <= 128:
            hashes = []
            if len(credentials.credentials) >= 8:
                hashes.append(os.getenv("XSTREAM_ADMIN_PASSWORD_HASH", ""))
            if peer in ("127.0.0.1", "::1") and not request.headers.get("x-forwarded-for"):
                hashes.append(os.getenv("XSTREAM_LOCAL_ADMIN_HASH", ""))
            for stored in hashes:
                if not re.fullmatch(r"[a-f0-9]{32}:[a-f0-9]{128}", stored):
                    continue
                salt = bytes.fromhex(stored.split(":")[0])
                if secrets.compare_digest(hash_password(credentials.credentials, salt), stored):
                    forgive(request, "admin")
                    return actor
        raise HTTPException(401, "Acceso de administración requerido")

    def device(request: Request, credentials: Credentials):
        account = request.app.state.store.device(credentials.credentials) if credentials else None
        if not account:
            raise HTTPException(401, "Dispositivo o suscripción inactivos")
        return account

    def catalog(request):
        if request.app.state.catalog is None:
            raise HTTPException(503, "Catálogo pendiente de configurar")
        return request.app.state.catalog

    def overrides(request):
        with request.app.state.store.db() as conn:
            return {r["content_id"]: dict(r) for r in conn.execute("SELECT * FROM catalog_overrides")}

    def content_id(value):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
            raise HTTPException(404, "Título no disponible")
        return value

    async def legacy(request, path, method="GET", params=None):
        try:
            result = await request.app.state.upstream.request(method, path, params=params)
        except httpx.RequestError as exc:
            raise HTTPException(502, "Servicio de reproducción o TV no disponible") from exc
        if result.status_code != 200:
            code = result.status_code if result.status_code in (400, 404, 429) else 502
            raise HTTPException(code, "El servicio de origen no pudo completar la solicitud")
        return result.json()

    operator = [Depends(admin)]
    Actor = Annotated[str | None, Depends(admin)]

    @app.get("/api/v1/health")
    def health(request: Request):
        return {"ok": True, "catalogReady": request.app.state.catalog is not None, "version": 1}

    @app.get("/api/v1/runtime")
    def runtime(request: Request):
        apex = os.getenv("XSTREAM_PWA_ORIGIN", "https://ogcorps.com").rstrip("/")
        edge = os.getenv("XSTREAM_TLS_FALLBACK", apex).rstrip("/")
        return JSONResponse({"authOrigin": apex if request.url.scheme == "https" else edge},
                            headers={"Cache-Control": "no-store"})

    # Estas rutas leen en microsegundos: ir a otro hilo costaría más que la propia consulta.
    @app.get("/api/v1/catalog")
    async def titles(
        request: Request, q: Annotated[str, Query(max_length=160)] = "",
        type: Literal["all", "movie", "teleplay", "series"] = "all",
        sort: Literal["name", "recent", "score"] = "recent",
        genre: Annotated[str | None, Query(max_length=100)] = None,
        actor: Annotated[str | None, Query(max_length=100)] = None,
        limit: Annotated[int, Query(ge=1, le=120)] = 24,
        offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    ):
        limit_in_memory(request, "catalog", 300)
        flags = overrides(request)
        hidden = frozenset(k for k, v in flags.items() if v["hidden"])
        kind = "teleplay" if type == "series" else type
        body = await build(catalog(request), request.app.state.catalog_body,
                           q.strip(), kind, sort, limit, offset, genre, actor, hidden)
        return packed_json(request, body, {"Cache-Control": "public, max-age=30"})

    @app.get("/api/v1/catalog/featured")
    async def featured(request: Request):
        catalog(request)
        keys = tuple(k for k, flag in overrides(request).items() if flag["featured"] and not flag["hidden"])
        return packed_json(request, request.app.state.featured_body(keys))

    @app.get("/api/v1/catalog/facets")
    async def facets(request: Request):
        return packed_json(request, await build(catalog(request), request.app.state.facets_body))

    @app.get("/api/v1/catalog/{key}")
    async def detail(key: str, request: Request):
        item = catalog(request).get_item_raw(content_id(key))
        if item is None or overrides(request).get(key, {}).get("hidden"):
            raise HTTPException(404, "Título no disponible")
        return Response(b'{"item":%b}' % item, media_type="application/json")

    @app.get("/api/live")
    async def public_guide(
        request: Request, q: Annotated[str, Query(max_length=100)] = "",
        limit: Annotated[int, Query(ge=1, le=5000)] = 5000,
        offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    ):
        state, headers = request.app.state, {"Cache-Control": "private, no-store"}
        data = await tv_media.guide(state, False, offset, limit, q)
        # La web la pide entera al abrir la TV: sale ya montada y comprimida.
        if not q and len(data["items"]) == len(state.guide_lists[False]):
            return packed_json(request, state.guide_body, headers)
        return JSONResponse(data, headers=headers)

    @app.get("/api/v1/live")
    async def live(
        request: Request, q: Annotated[str, Query(max_length=100)] = "",
        limit: Annotated[int, Query(ge=1, le=120)] = 36,
        offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    ):
        data = await tv_media.guide(request.app.state, False, offset, limit, q)
        fields = ("name", "channelCode", "channelKey", "tags", "posterList", "restricted", "quality", "off")
        # Ya es JSON: sin JSONResponse, FastAPI recorrería cada campo antes de enviarlo.
        return JSONResponse({"total": data.get("total", 0), "items": [
            {k: c[k] for k in fields if k in c} for c in data.get("items", [])
        ]})

    @app.post("/api/v1/playback/{key}")
    async def playback(key: str, data: Playback, request: Request, credentials: Credentials):
        content_id(key)
        limit_in_memory(request, "playback", 60)
        if credentials:
            account = device(request, credentials)
            web_session = None
        else:
            account = account_context(request)
            if not account:
                raise HTTPException(401, "Inicia sesión en Xstream para reproducir")
            if not account["entitled"]:
                raise HTTPException(403, "La cuenta necesita una suscripción activa")
            web_session = account["token_hash"]
        if overrides(request).get(key, {}).get("hidden"):
            raise HTTPException(404, "Título no disponible")
        if request.app.state.catalog is not None:
            item = request.app.state.catalog.get_item(key)
            if item is None:
                raise HTTPException(404, "Título no disponible")
            count = item.get("updateCount") or item.get("volumnCount")
            if data.episode > 1 and item.get("programType") != "teleplay":
                raise HTTPException(400, "Este título no tiene episodios")
            if data.episode > 1 and str(count or "").isdigit() and data.episode > int(count):
                raise HTTPException(400, "El episodio no está disponible")
        tv = None if web_session else account["id"]
        with quality.attempt(request.app.state, tv, key, data.episode) as play:
            try:
                session = await legacy(request, f"/api/play/{key}", "POST", {
                    "quality": "720", "episode": data.episode, "force": int(data.retry), "hevc": int(data.hevc),
                })
            except HTTPException as exc:
                if exc.status_code != 502:
                    raise
                raise HTTPException(503, "El proveedor no pudo preparar este título en HD. Inténtalo otra vez.") from exc
            result = issue_grant(request, session, account, web_session, hevc=data.hevc)
            play["codec"] = result["codec"]
        return JSONResponse(result, headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"})

    @app.post("/api/v1/preload", status_code=202)
    async def preload(data: Preload, request: Request, credentials: Credentials):
        limit_in_memory(request, "preload", 120)
        if credentials:
            device(request, credentials)
        else:
            account = account_context(request)
            if not account:
                raise HTTPException(401, "Inicia sesión en Xstream para precargar")
            if not account["entitled"]:
                raise HTTPException(403, "La cuenta necesita una suscripción activa")
        if data.kind == "live":
            ch = (await tv_media.channels(request.app.state)).get(data.key)
            if not ch or ch["restricted"]:
                raise HTTPException(404, "Canal no disponible")
            schedule_preload(request.app.state, kind="live", key=ch["channelCode"], hevc=data.hevc)
        else:
            if overrides(request).get(data.key, {}).get("hidden"):
                raise HTTPException(404, "Título no disponible")
            if request.app.state.catalog is not None and request.app.state.catalog.get_item(data.key) is None:
                raise HTTPException(404, "Título no disponible")
            schedule_preload(request.app.state, kind="vod", key=data.key, episode=data.episode, hevc=data.hevc)
        return JSONResponse({"queued": True}, status_code=202, headers={"Cache-Control": "private, no-store"})

    @app.post("/api/v1/events", status_code=204)
    def event(data: Event, request: Request, account=Depends(device)):
        if not request.app.state.store.save_event(account["id"], data.name, data.startup_ms):
            raise HTTPException(429, "Demasiados eventos")
        if data.name in ("first_frame", "play_error"):
            quality.mark(request.app.state.store, account["id"], data.name, data.startup_ms)
        return Response(status_code=204)

    @app.post("/api/v1/events/web", status_code=204)
    def web_event(data: WebEvent, request: Request):
        limit_in_memory(request, "web-events", 300)
        account = account_context(request)
        if not account:
            raise HTTPException(401, "Inicia sesión en Xstream")
        event = data.model_dump()
        request.app.state.store.save_web_event(account["user_id"], event)
        if data.name in ("stall", "play_fallback", "play_error"):
            # Al registro del servicio, sin la cuenta. En JSON un texto no puede fingir otra línea.
            print("[web]", json.dumps({k: v for k, v in event.items() if v is not None}), flush=True)
        return Response(status_code=204)

    @app.get("/api/v1/admin/overview", dependencies=operator)
    def overview(request: Request):
        store = request.app.state.store
        with store.db() as conn:
            users = [dict(r) for r in conn.execute("""
                SELECT u.id,u.name,u.enabled,s.plan,s.enabled AS subscribed,s.expires_on,e.email,
                    COALESCE(t.confirmed,0) AS second_step, l.user_id IS NOT NULL AS web
                FROM users u LEFT JOIN subscriptions s ON u.id=s.user_id
                LEFT JOIN account_logins l ON l.user_id=u.id LEFT JOIN account_emails e ON e.user_id=u.id
                LEFT JOIN account_totp t ON t.user_id=u.id ORDER BY u.id
            """)]
            devices = [dict(r) for r in conn.execute("""
                SELECT id,user_id,name,platform,enabled,last_seen FROM devices ORDER BY id
            """)]
            waiting = support.pending(conn)
        return JSONResponse(
            {"users": users, "devices": devices, "local": store.stats(), "catalog": overrides(request),
             "tickets": waiting},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/v1/admin/analytics", dependencies=operator)
    def analytics():
        return JSONResponse(realtime(), headers={"Cache-Control": "no-store"})

    @app.get("/api/v1/admin/quality", dependencies=operator)
    async def playback_quality(request: Request, days: Literal["1", "7", "30"] = "7"):
        try:  # Sin la guía se ve lo mismo, pero sin el nombre de los canales que abrió la web.
            await tv_media.channels(request.app.state)
        except HTTPException:
            pass
        return JSONResponse(await run_in_threadpool(quality.report, request.app.state, int(days)),
                            headers={"Cache-Control": "no-store"})

    @app.get("/api/v1/admin/sessions", dependencies=operator)
    async def open_sessions(request: Request):
        try:
            await tv_media.channels(request.app.state)
        except HTTPException:
            pass
        with request.app.state.store.db() as conn:
            return JSONResponse({"watching": sessions.watching(request.app.state, conn), "web": sessions.web(conn)},
                                headers={"Cache-Control": "no-store"})

    @app.delete("/api/v1/admin/sessions/{key}", status_code=204)
    def close_session(key: str, request: Request, actor: Actor):
        with request.app.state.store.db() as conn:
            sessions.close(conn, actor, key)

    @app.get("/api/v1/admin/changes", dependencies=operator)
    def change_log(request: Request, before: Annotated[int | None, Query(ge=1)] = None,
                   limit: Annotated[int, Query(ge=1, le=100)] = 50):
        with request.app.state.store.db() as conn:
            return JSONResponse(changes.recent(conn, before, limit), headers={"Cache-Control": "no-store"})

    @app.get("/api/v1/admin/tickets", dependencies=operator)
    def ticket_list(request: Request, closed: bool = False, before: Annotated[int | None, Query(ge=1)] = None,
                    limit: Annotated[int, Query(ge=1, le=100)] = 30):
        with request.app.state.store.db() as conn:
            return JSONResponse(support.tickets(conn, closed, before, limit), headers={"Cache-Control": "no-store"})

    # Cada cambio lee lo anterior, escribe y se anota en una sola transacción.
    @app.post("/api/v1/admin/tickets/{key}/reply", status_code=204)
    def ticket_reply(key: int, data: support.Reply, request: Request, actor: Actor):
        with request.app.state.store.db(revokes=False) as conn:
            support.answer(conn, actor, key, data.message)

    @app.put("/api/v1/admin/tickets/{key}", status_code=204)
    def ticket_state(key: int, data: support.Closing, request: Request, actor: Actor):
        with request.app.state.store.db(revokes=False) as conn:
            support.close(conn, actor, key, data.closed)

    @app.post("/api/v1/admin/users", status_code=201)
    def create_user(data: UserInput, request: Request, actor: Actor):
        with request.app.state.store.db() as conn:
            key = conn.execute("INSERT INTO users(name,enabled) VALUES(?,?)", (data.name, data.enabled)).lastrowid
            changes.record(conn, actor, "user.create", key, data.name, None, data.model_dump())
            return {"id": key}

    @app.put("/api/v1/admin/users/{key}", status_code=204)
    def update_user(key: int, data: UserInput, request: Request, actor: Actor):
        with request.app.state.store.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute("SELECT name,enabled FROM users WHERE id=?", (key,)).fetchone()
            if not old:
                raise HTTPException(404, "Usuario no encontrado")
            conn.execute("UPDATE users SET name=?,enabled=? WHERE id=?", (data.name, data.enabled, key))
            changes.record(conn, actor, "user.update", key, old["name"], old, data.model_dump())

    @app.post("/api/v1/admin/users/{key}/recovery")
    def recovery(key: int, request: Request, actor: Actor):
        with request.app.state.store.db(revokes=False) as conn:
            conn.execute("BEGIN IMMEDIATE")
            user = conn.execute("SELECT name FROM users WHERE id=?", (key,)).fetchone()
            if not user:
                raise HTTPException(404, "Usuario no encontrado")
            url = identity.recovery_link(conn, key)
            changes.record(conn, actor, "user.recovery", key, user["name"], None, {"hours": identity.LINK_SECONDS // 3600})
        return JSONResponse({"url": url}, headers={"Cache-Control": "no-store"})

    @app.put("/api/v1/admin/users/{key}/subscription", status_code=204)
    def subscription(key: int, data: SubscriptionInput, request: Request, actor: Actor):
        with request.app.state.store.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user = conn.execute("SELECT name FROM users WHERE id=?", (key,)).fetchone()
            if not user:
                raise HTTPException(404, "Usuario no encontrado")
            old = conn.execute("SELECT plan,expires_on,enabled FROM subscriptions WHERE user_id=?", (key,)).fetchone()
            new = data.model_dump(mode="json")
            conn.execute("""
                INSERT INTO subscriptions(user_id,plan,expires_on,enabled) VALUES(?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET plan=excluded.plan,
                    expires_on=excluded.expires_on, enabled=excluded.enabled
            """, (key, new["plan"], new["expires_on"], new["enabled"]))
            changes.record(conn, actor, "subscription.update", key, user["name"], old, new)

    @app.post("/api/v1/admin/devices", status_code=201)
    def create_device(data: DeviceInput, request: Request, actor: Actor):
        with request.app.state.store.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            user = conn.execute("SELECT name FROM users WHERE id=?", (data.user_id,)).fetchone()
            if not user:
                raise HTTPException(404, "Usuario no encontrado")
            key, token, _ = issue_device(conn, data.user_id, data.name, data.platform)
            changes.record(conn, actor, "device.create", key, data.name, None,
                           {"user": user["name"], "platform": data.platform})
        return JSONResponse({"id": key, "token": token}, status_code=201, headers={"Cache-Control": "no-store"})

    @app.put("/api/v1/admin/devices/{key}", status_code=204)
    def update_device(key: int, data: Toggle, request: Request, actor: Actor):
        with request.app.state.store.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute("""SELECT d.enabled, d.name || ' · ' || u.name AS label
                                  FROM devices d JOIN users u ON u.id=d.user_id WHERE d.id=?""", (key,)).fetchone()
            if not old:
                raise HTTPException(404, "Dispositivo no encontrado")
            conn.execute("UPDATE devices SET enabled=? WHERE id=?", (data.enabled, key))
            changes.record(conn, actor, "device.update", key, old["label"], old, data.model_dump())

    @app.get("/api/v1/admin/catalog-search", dependencies=operator)
    def admin_search(
        request: Request, q: Annotated[str, Query(max_length=160)] = "",
        type: Literal["all", "movie", "teleplay"] = "all",
        sort: Literal["name", "recent", "score"] = "recent",
        genre: Annotated[str | None, Query(max_length=100)] = None,
        actor: Annotated[str | None, Query(max_length=100)] = None,
        limit: Annotated[int, Query(ge=1, le=120)] = 24,
        offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    ):
        rows, total = catalog(request).search_raw(q, type, sort, limit, offset, genre, actor)
        return Response(b'{"items":[%b],"total":%d,"offset":%d,"limit":%d}' % (b",".join(rows), total, offset, limit),
                        media_type="application/json", headers={"Cache-Control": "no-store"})

    @app.put("/api/v1/admin/catalog/{key}", status_code=204)
    def edit_catalog(key: str, data: CatalogOverride, request: Request, actor: Actor):
        item = catalog(request).get_item(content_id(key))
        if item is None:
            raise HTTPException(404, "Título no encontrado")
        with request.app.state.store.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute("SELECT featured,hidden FROM catalog_overrides WHERE content_id=?", (key,)).fetchone()
            conn.execute("""
                INSERT INTO catalog_overrides VALUES(?,?,?) ON CONFLICT(content_id)
                DO UPDATE SET featured=excluded.featured,hidden=excluded.hidden
            """, (key, data.featured, data.hidden))
            changes.record(conn, actor, "title.update", key, item.get("name") or key,
                           old or CatalogOverride().model_dump(), data.model_dump())

    if (ROOT / "apps/admin").is_dir():
        app.mount("/admin", StaticFiles(directory=ROOT / "apps/admin", html=True), name="admin")
        app.mount("/brand-assets", StaticFiles(directory=ROOT / "packages/brand"), name="brand")
    return app


app = create_app()
