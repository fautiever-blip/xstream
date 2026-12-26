"""Aplicación FastAPI del backend Xuper (puerto 8080 por defecto).

Rutas compatibles con la PWA (v2) y con el backend viejo (8077). Arranque:
    python -m app.main
    uvicorn app.main:app --port 8080
"""
from __future__ import annotations

import asyncio
import gzip
import json
import os
import secrets
import sys
import time
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

try:
    import brotli
except Exception:  # pragma: no cover
    brotli = None

# Asegurar que backend/ esté en sys.path para poder importar `vendor`.
_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

import aiohttp  # noqa: E402
from fastapi import FastAPI, Request, Response  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from . import config  # noqa: E402
from .catalog import Catalog, get_catalog  # noqa: E402
from .live import LiveStore, get_live  # noqa: E402
from .live_resolver import (  # noqa: E402
    LIVE_PATIENCE,
    NoSignal,
    fetch_playlist,
    get_cached_live_segment,
    get_inflight_live_segment,
    live_session_public,
    other_cdn,
    prefetch_live_segments,
    put_cached_live_segment,
    refresh_live_session,
    resolve_and_store_live,
    resolve_live,
    rewrite_live_playlist,
    valid_live_session,
    resolve_segment,
    signed_headers,
    take_playlist,
)
from .live_watch import health as live_health  # noqa: E402
from .media import MediaClient, MediaPolicyError, serve_probes  # noqa: E402
from .player import Player  # noqa: E402
from .resolver import (  # noqa: E402
    NotFoundError,
    ResolveError,
    Resolver,
    load_emulator_engine,
    session_public,
)
from .sessions import SessionStore  # noqa: E402
from . import metrics as metrics_mod  # noqa: E402
from vendor import portal_client as portal  # noqa: E402

metrics = metrics_mod.metrics

# --------------------------------------------------------------------------- #
# Singletons (inicialización perezosa)
# --------------------------------------------------------------------------- #
_store: SessionStore | None = None
_resolver: Resolver | None = None
_player: Player | None = None
_media: MediaClient | None = None
_curated: dict | None = None
_curated_loaded = False


def get_store() -> SessionStore:
    global _store
    if _store is None:
        _store = SessionStore(config.SESSION_DIR, config.SESSION_MAX)
    return _store


def get_resolver() -> Resolver:
    global _resolver
    if _resolver is None:
        _resolver = Resolver(get_store())
    return _resolver


def get_media() -> MediaClient:
    global _media
    if _media is None:
        _media = MediaClient()
    return _media


def get_player() -> Player:
    global _player
    if _player is None:
        _player = Player(get_store(), get_media())
    return _player


def get_curated() -> dict:
    global _curated, _curated_loaded
    if not _curated_loaded:
        _curated_loaded = True
        p = config.CATALOGO_XTV
        if p.exists():
            try:
                with open(p, encoding="utf-8") as f:
                    _curated = json.load(f)
            except Exception:
                _curated = {}
        else:
            _curated = {}
    return _curated or {}


# --------------------------------------------------------------------------- #
# Helper de respuesta JSON con ETag/304 + compresión gzip/br
# --------------------------------------------------------------------------- #
def json_response(
    request: Request,
    payload,
    status_code: int = 200,
    cache_control: str | None = None,
    etag: str | None = None,
) -> Response:
    not_modified = _not_modified(request, etag, cache_control)
    if not_modified:
        return not_modified
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    encoding = _encoding(request) if len(body) > config.COMPRESS_MIN_SIZE else ""
    return _send_json(_compress(body, encoding), encoding, status_code, cache_control, etag)


def _not_modified(request: Request, etag: str | None, cache_control: str | None) -> Response | None:
    if etag and etag in request.headers.get("if-none-match", ""):
        return Response(status_code=304, headers=_cache_headers(cache_control, etag))
    return None


def _cache_headers(cache_control: str | None, etag: str | None) -> dict[str, str]:
    headers = {"ETag": etag, "Cache-Control": cache_control}
    return {k: v for k, v in headers.items() if v}


def _encoding(request: Request) -> str:
    accept = request.headers.get("accept-encoding", "")
    if "br" in accept and brotli is not None:
        return "br"
    return "gzip" if "gzip" in accept else ""


def _compress(body: bytes, encoding: str) -> bytes:
    # Nivel 3: la mitad de tiempo o menos por un 5 % más de tamaño. Este mismo proceso sirve el vídeo.
    if encoding == "br":
        return brotli.compress(body, quality=3)
    return gzip.compress(body, 3) if encoding == "gzip" else body


def _send_json(body: bytes, encoding: str, status_code: int = 200,
               cache_control: str | None = None, etag: str | None = None) -> Response:
    headers = _cache_headers(cache_control, etag)
    if encoding:
        headers["Content-Encoding"] = encoding
        headers["Vary"] = "Accept-Encoding"
    return Response(content=body, status_code=status_code, media_type="application/json", headers=headers)


def err(request: Request, message: str, status_code: int = 500) -> Response:
    return json_response(request, {"error": message}, status_code)


# --------------------------------------------------------------------------- #
# Ciclo de vida
# --------------------------------------------------------------------------- #
@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_dirs()
    portal.configure(
        vip_file=str(config.VIP_SESSION),
        seeds_file=str(config.SEEDS_CACHE),
    )
    try:
        cat = get_catalog()
        print(
            f"[xuper] catálogo: {cat.stats.get('total', 0)} títulos "
            f"(versión {cat.version})",
            flush=True,
        )
    except Exception as e:  # noqa: BLE001
        print(f"[xuper] AVISO: catálogo no disponible: {e}", flush=True)
    live = get_live()
    print(f"[xuper] live: {live.total} canales", flush=True)
    get_store()
    serve_probes(get_media())
    get_player()  # recorre la caché de disco antes de aceptar peticiones
    seeds = portal.keep_seeds_fresh()
    live_health.load()
    patrol = live_health.patrol(lambda: [c["channelCode"] for c in live.channels if c.get("channelCode")],
                                lambda code: resolve_live(code, rounds=1), NoSignal)
    yield
    seeds.set()
    patrol.set()
    if _player is not None:
        _player.shutdown()
    if _media is not None:
        await _media.close()


app = FastAPI(title="Xuper Backend", lifespan=lifespan)


def load_origin_key():
    if os.getenv("XSTREAM_REQUIRE_ORIGIN_KEY") != "1":
        return None
    key = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "origin.key").read_bytes().strip()
    if len(key) != 64 or any(c not in b"0123456789abcdef" for c in key):
        raise RuntimeError("Invalid origin credential")
    return key


ORIGIN_KEY = load_origin_key()


class OriginGuard:
    """Only the platform can request playback or unfiltered catalogue data."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if ORIGIN_KEY and scope["type"] == "http":
            key = dict(scope["headers"]).get(b"x-xstream-origin-key", b"")
            if not secrets.compare_digest(key, ORIGIN_KEY):
                path = scope["path"]
                public = (path in ("/api/health", "/api/vod", "/api/catalogo", "/api/catalog/genres",
                                   "/api/catalog/actors", "/favicon.ico")
                          or path.startswith(("/api/vod/", "/assets/", "/art/", "/icons/"))
                          or (path.count("/") == 1 and path.endswith(".woff2")))
                if scope["method"] not in ("GET", "HEAD") or not public:
                    return await Response(status_code=401)(scope, receive, send)
                headers = [(k, v) for k, v in scope["headers"] if k != b"x-xstream-public"]
                scope = dict(scope, headers=headers + [(b"x-xstream-public", b"1")])
        await self.app(scope, receive, send)


app.add_middleware(OriginGuard)

@app.exception_handler(MediaPolicyError)
async def media_policy_error(request: Request, exc: MediaPolicyError):
    return Response(status_code=502, headers={"Cache-Control": "no-store"})


app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "HEAD", "OPTIONS"],
    allow_headers=["Range", "Content-Type"],
)


# --------------------------------------------------------------------------- #
# Estado
# --------------------------------------------------------------------------- #
_adb_cache: dict = {"ts": 0.0, "pid": None, "resumed": None}


async def _adb_probe() -> tuple:
    if time.time() - _adb_cache["ts"] < config.STATUS_PROBE_TTL:
        return _adb_cache["pid"], _adb_cache["resumed"]
    pid = None
    resumed = None
    try:
        eng = load_emulator_engine()
        pid = await _runner(eng.app_pid)
        resumed = await _runner(eng.resumed_activity)
    except Exception:
        pass
    _adb_cache.update({"ts": time.time(), "pid": pid, "resumed": resumed})
    return pid, resumed


async def _runner(fn, *args):
    import asyncio

    return await asyncio.to_thread(fn, *args)


@app.get("/api/health")
async def health(request: Request):
    metrics.incr("health.requests")
    return json_response(
        request, {"ok": True, "service": "xuper-backend", "time": int(time.time())},
        cache_control="no-store",
    )


@app.get("/api/status")
async def status(request: Request):
    cat_stats: dict = {"total": 0, "byType": {}}
    try:
        cat_stats = get_catalog().stats
    except Exception:
        pass
    live = get_live()
    curated = get_curated()
    try:
        vip = portal.vip_status()
    except Exception as e:  # noqa: BLE001
        vip = {"ok": False, "error": str(e)[:120]}
    pid, resumed = await _adb_probe()
    ss = [
        {
            "sessionId": s.get("sessionId"),
            "contentId": s.get("contentId"),
            "title": s.get("title"),
            "quality": s.get("quality"),
            "resolver": s.get("resolver"),
            "mediaCode": s.get("mediaCode"),
            "segments": len(s.get("segments", [])),
            "expiresIn": max(0, int((s.get("expiresAt") or 0) - time.time())),
        }
        for s in get_store().all()
    ]
    return json_response(
        request,
        {
            "ok": True,
            "appPid": pid,
            "resumed": resumed or "",
            "vip": vip,
            "catalog": {
                "live": live.total,
                "vod": cat_stats.get("total", 0),
                "curatedVod": len(curated.get("vod_items", [])),
            },
            "fullCatalog": {
                "total": cat_stats.get("total", 0),
                "byType": cat_stats.get("byType", {}),
            },
            "sessions": ss,
            "serverTime": int(time.time()),
        },
        cache_control="no-store",
    )


@app.get("/api/metrics")
async def metrics_endpoint(request: Request):
    return json_response(request, metrics.snapshot(), cache_control="no-store")


# --------------------------------------------------------------------------- #
# Catálogo
# --------------------------------------------------------------------------- #
def _catalog_or_none(request: Request) -> tuple[Catalog | None, Response | None]:
    try:
        return get_catalog(), None
    except Exception as e:  # noqa: BLE001
        return None, err(request, f"Catálogo no disponible: {e}", 503)


def _cat_etag(cat: Catalog) -> str:
    return f'"catalog-{cat.version}"'


def _vod_body(encoding: str, q, typ, sort, limit, offset, genre, actor) -> tuple[bytes, str]:
    cat = get_catalog()
    if genre or actor:
        rows, total = cat.browse_raw(typ, genre, actor, sort or "recent", limit, offset)
    else:
        rows, total = cat.search_raw(q, typ, sort, limit, offset)
    return _pack(b'{"total":%d,"limit":%d,"offset":%d,"source":"full","items":[%b]}'
                 % (total, min(max(0, limit), 500), max(0, offset), b",".join(rows)), encoding)


def _pack(body: bytes, encoding: str) -> tuple[bytes, str]:
    if len(body) <= config.COMPRESS_MIN_SIZE:
        encoding = ""
    return _compress(body, encoding), encoding


# El catálogo no cambia hasta que el refresco diario reinicia el servicio.
_vod_cached = lru_cache(maxsize=256)(_vod_body)


@lru_cache(maxsize=64)
def _facet_body(encoding: str, name: str, limit: int) -> tuple[bytes, str]:
    cat = get_catalog()
    data = cat.get_genres() if name == "genres" else cat.get_actors(limit)
    return _pack(json.dumps({name: data}, ensure_ascii=False, separators=(",", ":")).encode(), encoding)


def _catalog_response(request: Request, cat: Catalog, make, *args) -> Response:
    """304 sin consultar nada; si no, ``make(codificación, *args)`` da el cuerpo ya comprimido."""
    etag, cache_control = _cat_etag(cat), f"public, max-age={config.CATALOG_CACHE_MAX_AGE}"
    not_modified = _not_modified(request, etag, cache_control)
    if not_modified:
        return not_modified
    body, encoding = make(_encoding(request), *args)
    return _send_json(body, encoding, 200, cache_control, etag)


@app.get("/api/vod")
async def vod(
    request: Request,
    q: str = "",
    type: str = "all",
    sort: str = "recent",
    limit: int = 100,
    offset: int = 0,
    genre: str | None = None,
    actor: str | None = None,
):
    if request.headers.get("x-xstream-public") and type == "adult":
        return err(request, "Se requiere el control parental de la TV", 403)
    t0 = time.time()
    cat, failure = _catalog_or_none(request)
    if failure:
        return failure
    # El área privada se puede ampliar sin reiniciar: no se guarda.
    make = _vod_body if type == "adult" else _vod_cached
    response = _catalog_response(request, cat, make, q, type, sort, limit, offset, genre, actor)
    metrics.record_latency("vod.search", (time.time() - t0) * 1000)
    return response


@app.get("/api/catalog/genres")
async def catalog_genres(request: Request):
    cat, failure = _catalog_or_none(request)
    if failure:
        return failure
    return _catalog_response(request, cat, _facet_body, "genres", 0)


@app.get("/api/catalog/actors")
async def catalog_actors(request: Request, limit: int = 200):
    cat, failure = _catalog_or_none(request)
    if failure:
        return failure
    return _catalog_response(request, cat, _facet_body, "actors", limit)


@app.get("/api/vod/{content_id}/similar")
async def vod_similar(request: Request, content_id: str, limit: int = 12):
    cat, failure = _catalog_or_none(request)
    if failure:
        return failure
    return _catalog_response(request, cat, lambda encoding: _pack(
        b'{"items":[%b]}' % b",".join(cat.similar_raw(content_id, limit)), encoding))


@app.get("/api/vod/{content_id}")
async def vod_detail(request: Request, content_id: str):
    cat, failure = _catalog_or_none(request)
    if failure:
        return failure
    item = cat.get_item_raw(content_id, include_adult=not request.headers.get("x-xstream-public"))
    if item is None:
        return err(request, "contentId no encontrado", 404)
    return _catalog_response(request, cat, lambda encoding: _pack(b'{"item":%b}' % item, encoding))


@app.get("/api/catalogo")
async def catalogo(request: Request):
    return json_response(
        request, get_curated(),
        cache_control=f"public, max-age={config.CATALOG_CACHE_MAX_AGE}",
    )


# --------------------------------------------------------------------------- #
# Live
# --------------------------------------------------------------------------- #
@app.get("/api/live")
async def live(request: Request, q: str = "", limit: int = 5000, offset: int = 0):
    store = get_live()
    if not q and limit >= store.total and offset == 0:
        accept = request.headers.get("accept-encoding", "")
        enc = "br" if ("br" in accept and brotli is not None) else "gzip"
        data = store.compressed(enc) or store.full_body()
        headers = {
            "Content-Encoding": enc,
            "Vary": "Accept-Encoding",
            "Cache-Control": f"public, max-age={config.CATALOG_CACHE_MAX_AGE}",
        }
        return Response(content=data, media_type="application/json", headers=headers)
    items, total = store.filter(q, limit, offset)
    return json_response(
        request, {"total": total, "items": items},
        cache_control=f"public, max-age={config.CATALOG_CACHE_MAX_AGE}",
    )


# --------------------------------------------------------------------------- #
# TV en vivo: reproducción (resolución directa + proxy HLS local)
# --------------------------------------------------------------------------- #
@app.api_route("/api/live/play/{channel_code}", methods=["GET", "POST"])
async def live_play(request: Request, channel_code: str, force: int = 0):
    ch = get_live().get(channel_code)
    if ch is None:
        return err(request, "canal no encontrado", 404)
    name = (ch.get("name") or "").strip()
    try:
        sess, reused = await resolve_and_store_live(
            get_store(),
            channel_code,
            title=name,
            force=bool(force),
            media=get_media(),
        )
    except Exception as e:  # noqa: BLE001
        metrics.incr("resolve.errors")
        # De quién es el fallo: el canal no emite, su dirección no está permitida aquí o falló el proveedor.
        cause = "off" if isinstance(e, NoSignal) else "blocked" if isinstance(e, MediaPolicyError) else "provider"
        print(f"[live] {name}: {cause}: {str(e)[:200]}", flush=True)
        return json_response(request, {"error": str(e), "cause": cause}, 410 if cause == "off" else 502)
    return json_response(request, live_session_public(sess, reused), cache_control="no-store")


@app.get("/api/live/off")
async def live_off(request: Request):
    """Canales sin señal ahora mismo y desde cuándo. Va antes que la ficha, que acepta cualquier código."""
    return json_response(request, live_health.report(), cache_control="no-store")


@app.get("/api/live/{channel_code}")
async def live_detail(request: Request, channel_code: str):
    ch = get_live().get(channel_code)
    if ch is None:
        return err(request, "canal no encontrado", 404)
    return json_response(
        request,
        {"item": ch},
        cache_control=f"public, max-age={config.CATALOG_CACHE_MAX_AGE}",
    )


@app.get("/live_proxy/{session_id}.m3u8")
async def live_proxy_playlist(session_id: str, request: Request):
    s = get_store().get(session_id)
    if not valid_live_session(s, session_id):
        return Response(status_code=404)
    first = take_playlist(s)
    if first:
        metrics.incr("live.initial_reused")
        rewritten = rewrite_live_playlist(first, session_id, s)
        prefetch_live_segments(first, session_id, s, get_media())
        return Response(rewritten,
                        media_type="application/vnd.apple.mpegurl", headers={"Cache-Control": "no-store"})
    found = await fetch_playlist(get_store(), get_media(), s)
    if not found or not valid_live_session(found[0], session_id):
        return Response(status_code=502)
    s, raw_body = found
    body = rewrite_live_playlist(raw_body, session_id, s)
    prefetch_live_segments(raw_body, session_id, s, get_media())
    return Response(
        content=body,
        media_type="application/vnd.apple.mpegurl",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/live_proxy/{session_id}.ts")
async def live_proxy_ts(session_id: str, request: Request):
    # Only HLS is supported. Never let the live transport proxy a VOD session.
    return Response(status_code=404)


@app.get("/live_proxy/{session_id}/{seg_path:path}")
async def live_proxy_segment(session_id: str, seg_path: str, request: Request):
    s = get_store().get(session_id)
    seg_url = resolve_segment(s, session_id, seg_path)
    if not seg_url:
        return Response(status_code=404)
    range_hdr = request.headers.get("range")
    if not range_hdr:
        cached = get_cached_live_segment(seg_url)
        if cached is not None:
            metrics.incr("live.segment.hits")
            data, ct = cached
            return Response(
                content=data,
                status_code=200,
                media_type=ct,
                headers={"Accept-Ranges": "bytes", "Cache-Control": "public, max-age=300"},
            )
        inflight = get_inflight_live_segment(seg_url)
        if inflight is not None:
            awaited = await inflight
            if awaited is not None:
                metrics.incr("live.segment.hits")
                data, ct = awaited
                return Response(
                    content=data,
                    status_code=200,
                    media_type=ct,
                    headers={"Accept-Ranges": "bytes", "Cache-Control": "public, max-age=300"},
                )
    try:
        async with asyncio.timeout(2 * LIVE_PATIENCE):
            resp = await get_media().open_stream(seg_url, signed_headers(s), range_hdr)
    except (TimeoutError, aiohttp.ClientError, OSError):
        # El reproductor lo pedirá otra vez; la próxima lista ya vendrá del otro CDN.
        other_cdn(get_store(), s)
        return Response(status_code=502)
    if resp.status in (401, 403, 409):
        await resp.release()
        s2 = await refresh_live_session(get_store(), s.get("channelCode"), s.get("title"))
        if not resolve_segment(s2, session_id, seg_path):
            return Response(status_code=502)
        resp = await get_media().open_stream(seg_url, signed_headers(s2), range_hdr)
    if resp.status not in (200, 206):
        await resp.release()
        if resp.status >= 500:
            other_cdn(get_store(), s)
        return Response(status_code=502)
    ct = resp.headers.get("Content-Type", "video/MP2T")
    out = {
        "Content-Type": ct,
        "Accept-Ranges": "bytes",
        "Cache-Control": "public, max-age=300",
    }
    cl = resp.headers.get("Content-Length")
    if cl:
        out["Content-Length"] = cl
    return StreamingResponse(_stream(resp, None if range_hdr else seg_url, ct), status_code=200, headers=out)


# --------------------------------------------------------------------------- #
# Reproducción
# --------------------------------------------------------------------------- #
@app.api_route("/api/play/{content_id}", methods=["GET", "POST"])
async def play(
    request: Request,
    content_id: str,
    quality: str = "720",
    force: int = 0,
    episode: int = 1,
    hevc: int = 0,
):
    try:
        sess, reused = await get_resolver().resolve_and_store(
            content_id,
            quality=quality,
            force=bool(force),
            episode=episode,
        )
    except NotFoundError as e:
        return err(request, e.args[0], 404)
    except ResolveError as e:
        return err(request, e.args[0], 500)
    except Exception as e:  # noqa: BLE001
        return err(request, str(e), 500)

    d = session_public(sess, reused)
    try:
        item = get_catalog().get_item(content_id)
    except Exception:  # noqa: BLE001
        item = None
    if item is not None:
        d["item"] = item
    else:
        d["item"] = {"contentId": content_id, "name": sess.get("title")}

    # Prewarm en background: HEVC directo (solo descarga) o H.264 según cliente.
    get_player().prewarm(sess, transcode=not bool(hevc))
    return json_response(request, d, cache_control="no-store")


# --------------------------------------------------------------------------- #
# Media: HLS / segmentos / stream
# --------------------------------------------------------------------------- #
@app.get("/hls/{session_id}.m3u8")
async def hls(session_id: str, request: Request):
    s = get_store().get(session_id)
    if not s:
        return err(request, "sesión no encontrada; llama /api/play/<contentId>", 404)
    body = get_player().build_m3u8(s, transcode=False)
    return Response(
        content=body,
        media_type="application/vnd.apple.mpegurl",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/hls_h264/{session_id}.m3u8")
async def hls_h264(session_id: str, request: Request):
    s = get_store().get(session_id)
    if not s:
        return err(request, "sesión no encontrada; llama /api/play/<contentId>", 404)
    body = get_player().build_m3u8(s, transcode=True)
    return Response(
        content=body,
        media_type="application/vnd.apple.mpegurl",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/seg_h264/{session_id}/{index}.ts")
async def seg_h264(session_id: str, index: int, request: Request):
    s = get_store().get(session_id)
    if not s:
        return Response(status_code=404)
    try:
        data = await get_player().segment(s, index, priority="hi")
    except ValueError:
        return Response(status_code=404)
    except Exception as e:  # noqa: BLE001
        print(f"[seg_h264] {session_id}/{index}: {e}", flush=True)
        return Response(status_code=502)
    get_player().prefetch(s, index)
    return Response(
        content=data,
        media_type="video/MP2T",
        headers={"Cache-Control": "public, max-age=3600", "Accept-Ranges": "bytes"},
    )


@app.get("/seg/{session_id}/{index}.ts")
async def seg(session_id: str, index: int, request: Request):
    s = get_store().get(session_id)
    if not s:
        return Response(status_code=404)
    try:
        data = await get_player().raw_segment(s, index, priority="hi")
    except ValueError:
        return Response(status_code=404)
    except Exception as e:  # noqa: BLE001
        print(f"[seg] {session_id}/{index}: {e}", flush=True)
        return Response(status_code=502)
    get_player().prefetch(s, index, transcode=False)
    return Response(
        content=data,
        media_type="video/MP2T",
        headers={"Cache-Control": "public, max-age=3600", "Accept-Ranges": "bytes"},
    )


@app.get("/api/stream/{session_id}.ts")
async def stream(session_id: str, request: Request):
    s = get_store().get(session_id)
    if not s:
        return err(request, "sesión no encontrada; llama /api/play/<contentId>", 404)
    rng = request.headers.get("range")
    media = get_media()
    resp = await media.open_stream(s["mediaUrl"], s.get("headers"), rng)
    if resp.status not in (200, 206):
        await resp.release()
        return Response(status_code=502)
    headers = {
        "Content-Type": resp.headers.get("Content-Type", "video/MP2T"),
        "Accept-Ranges": "bytes",
        "Cache-Control": "no-store",
    }
    cl = resp.headers.get("Content-Length")
    if cl:
        headers["Content-Length"] = cl
    cr = resp.headers.get("Content-Range")
    if cr:
        headers["Content-Range"] = cr
    return StreamingResponse(_stream(resp), status_code=resp.status, headers=headers)


async def _stream(resp, cache_url: str | None = None, content_type: str = "video/MP2T"):
    buf = bytearray() if cache_url else None
    try:
        async for chunk in resp.content.iter_chunked(65536):
            if buf is not None:
                if len(buf) + len(chunk) <= 16 * 1024 * 1024:
                    buf.extend(chunk)
                else:
                    buf = None
            yield chunk
    finally:
        if buf:
            put_cached_live_segment(cache_url, bytes(buf), content_type)
        resp.release()


# Frontend estático (build de la PWA) servido en "/" si existe.
if config.STATIC_DIR.exists():
    app.mount("/", StaticFiles(directory=str(config.STATIC_DIR), html=True), name="static")


# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, reload=False)
