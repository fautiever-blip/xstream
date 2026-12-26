from collections import OrderedDict
import asyncio
import re
import secrets
import time
from urllib.parse import quote

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from . import audio_tracks
from .accounts import COOKIE, account_context
from .store import digest

router = APIRouter()
CODE = re.compile(r"[A-Za-z0-9_-]{43}")
LIVE_ID = re.compile(r"live_[\w .☆+&!\u00a0-]{1,128}")
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
# El reproductor pide un segmento cada 4 s: con un plazo menor casi todos volverían a la base.
GRANT_SECONDS = 15
GRANT_TTL = 4 * 3600
SCHEMA = """
CREATE TABLE IF NOT EXISTS tv_private(
 device_id INTEGER PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
 token_hash TEXT UNIQUE NOT NULL, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS playback_grants(
 token_hash TEXT PRIMARY KEY,
 legacy_id TEXT NOT NULL,
 web_session_hash TEXT REFERENCES account_sessions(token_hash) ON DELETE CASCADE,
 device_id INTEGER REFERENCES devices(id) ON DELETE CASCADE,
 expires INTEGER NOT NULL,
 codec TEXT NOT NULL DEFAULT 'h264',
 CHECK ((web_session_hash IS NOT NULL) <> (device_id IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS tv_playback(
 grant_hash TEXT PRIMARY KEY REFERENCES playback_grants(token_hash) ON DELETE CASCADE,
 live INTEGER NOT NULL, private_hash TEXT
);
"""
HEADERS = {"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer",
           "X-Content-Type-Options": "nosniff"}


def setup_media(store):
    with store.db() as conn:
        conn.executescript(SCHEMA)
        cols = {c[1] for c in conn.execute("PRAGMA table_info(playback_grants)")}
        if "codec" not in cols:
            conn.execute("ALTER TABLE playback_grants ADD COLUMN codec TEXT NOT NULL DEFAULT 'h264'")


def _cache_dict(app, name):
    d = getattr(app, name, None)
    if d is None:
        d = OrderedDict() if name != "inflight_media" else {}
        setattr(app, name, d)
    return d


def _lru_get(app, name, key, ttl=None):
    cache = _cache_dict(app, name)
    entry = cache.get(key)
    if entry is None:
        return None
    if ttl is not None:
        ts, val = entry
        if time.monotonic() - ts > ttl:
            cache.pop(key, None)
            return None
        cache.move_to_end(key)
        return val
    cache.move_to_end(key)
    return entry


def _lru_put(app, name, key, val, maxlen=48, ttl=False):
    cache = _cache_dict(app, name)
    cache[key] = (time.monotonic(), val) if ttl else val
    cache.move_to_end(key)
    while len(cache) > maxlen:
        cache.popitem(last=False)


async def _singleflight(app, flight_key, coro_factory):
    inflight = _cache_dict(app, "inflight_media")
    task = inflight.get(flight_key)
    if task is None:
        task = asyncio.create_task(coro_factory())
        inflight[flight_key] = task

        def _cleanup(done):
            if inflight.get(flight_key) is done:
                inflight.pop(flight_key, None)
            if not done.cancelled():
                done.exception()

        task.add_done_callback(_cleanup)
    return await asyncio.shield(task)


async def _fetch_vod_playlist(app, src_prefix, legacy_id):
    key = (src_prefix, legacy_id)
    cached = _lru_get(app, "vod_playlists", key)
    if cached is not None:
        return cached

    async def load():
        res = await app.upstream.get(f"/{src_prefix}/{legacy_id}.m3u8")
        if res.status_code != 200 or not res.text.startswith("#EXTM3U"):
            raise HTTPException(503, "La lista de vídeo no está disponible")
        _lru_put(app, "vod_playlists", key, res.text, maxlen=128)
        return res.text

    try:
        return await _singleflight(app, ("pl", key), load)
    except httpx.RequestError as exc:
        raise HTTPException(503, "No se pudo obtener la lista de vídeo") from exc


async def _fetch_vod_raw_seg(app, seg_prefix, ref, number):
    key = (seg_prefix, ref, number)
    cached = _lru_get(app, "vod_raw_segs", key)
    if cached is not None:
        return cached

    async def load():
        res = await app.upstream.get(f"/{seg_prefix}/{ref}/{number}.ts")
        res.raise_for_status()
        _lru_put(app, "vod_raw_segs", key, res.content, maxlen=48)
        return res.content

    return await _singleflight(app, ("raw", key), load)


async def _get_track_seg(app, seg_prefix, ref, track, languages, number):
    mapping = audio_tracks.select(track, languages)
    key = (seg_prefix, ref, number)

    async def split():
        raw_bytes = await _fetch_vod_raw_seg(app, seg_prefix, ref, number)
        async with app.remux:
            parts = await asyncio.to_thread(audio_tracks.split, raw_bytes, languages)
        _lru_put(app, "vod_track_segs", key, parts, maxlen=64)
        return parts

    # A player asks for the video and one audio of each segment: both come from the same run.
    parts = _lru_get(app, "vod_track_segs", key)
    if parts is None:
        parts = await _singleflight(app, ("split", key), split)
    if track in parts:
        return parts[track]

    async def alone():
        raw_bytes = await _fetch_vod_raw_seg(app, seg_prefix, ref, number)
        async with app.remux:
            parts[track] = await asyncio.to_thread(audio_tracks.remux, raw_bytes, mapping)
        return parts[track]

    return await _singleflight(app, ("trk", key, track), alone)


def _seed_audio_langs(app, ref, result):
    if not isinstance(result, dict):
        return
    langs = result.get("audioLangs")
    tracks = getattr(app, "audio_tracks", None)
    if tracks is None or ref in tracks or not isinstance(langs, list):
        return
    cleaned = [str(x).strip() for x in langs if isinstance(x, str) and x.strip()]
    if cleaned:
        while len(tracks) >= 1024:
            tracks.popitem(last=False)
        tracks[ref] = cleaned


def _schedule_vod_warm(app, ref, hevc, langs):
    warm_tasks = getattr(app, "warm_tasks", None)
    if warm_tasks is None or len(warm_tasks) >= 12:
        return
    src_prefix = "hls" if hevc else "hls_h264"
    seg_prefix = "seg" if hevc else "seg_h264"

    async def warm():
        jobs = [_fetch_vod_playlist(app, src_prefix, ref), _fetch_vod_raw_seg(app, seg_prefix, ref, 0)]
        if len(langs) > 1:
            jobs.append(_get_track_seg(app, seg_prefix, ref, "v", langs, 0))
        await asyncio.gather(*jobs, return_exceptions=True)

    task = asyncio.create_task(warm())
    warm_tasks.add(task)

    def _done(t):
        warm_tasks.discard(t)
        if not t.cancelled():
            t.exception()

    task.add_done_callback(_done)


def start_preparation(app, ref, live, hevc=False, warm=False):
    """Prepare only authorized starts, with bounded concurrency and no cross-user URLs."""
    tasks = app.preparing
    key = (live, ref)
    if key in tasks or len(tasks) >= 12:
        return

    async def prepare():
        try:
            if live:
                return await live_window(app, ref)
            langs = await audio_tracks.detect(app, ref)
            if warm and langs is not None:
                _schedule_vod_warm(app, ref, hevc, langs)
            return langs
        except (httpx.HTTPError, HTTPException):
            return None

    def finished(task):
        if not task.cancelled():
            task.exception()

        def expire():
            if tasks.get(key) is task:
                tasks.pop(key)

        asyncio.get_running_loop().call_later(0.8 if live else 0, expire)

    task = asyncio.create_task(prepare())
    tasks[key] = task
    task.add_done_callback(finished)


def issue_grant(request, result, account, web_session, *, live=False, private=None, hevc=False):
    ref = result.get("sessionId") if isinstance(result, dict) else None
    prefix, field = ("live_proxy", "hls") if live else ("hls_h264", "hlsH264")
    allowed = LIVE_ID if live else SESSION_ID
    if not isinstance(ref, str) or not allowed.fullmatch(ref) or result.get(field) != f"/{prefix}/{ref}.m3u8":
        raise HTTPException(502, "El proveedor no devolvió una lista H.264 válida")
    code = secrets.token_urlsafe(32)
    now = int(time.time())
    is_hevc = (not live) and bool(hevc) and isinstance(result, dict) and (
        str(result.get("encodeFormat") or "").lower() in ("h265", "hevc")
    )
    hevc_code = secrets.token_urlsafe(32) if is_hevc else None
    with request.app.state.store.db(revokes=False) as conn:
        conn.execute("DELETE FROM playback_grants WHERE expires < ?", (now,))
        conn.execute(
            "INSERT INTO playback_grants(token_hash,legacy_id,web_session_hash,device_id,expires,codec) VALUES(?,?,?,?,?,?)",
            (digest(code), ref, web_session, None if web_session else account["id"], now + GRANT_TTL, "h264"),
        )
        if live or private:
            conn.execute("INSERT INTO tv_playback VALUES(?,?,?)", (digest(code), live, private))
        if hevc_code:
            conn.execute(
                "INSERT INTO playback_grants(token_hash,legacy_id,web_session_hash,device_id,expires,codec) VALUES(?,?,?,?,?,?)",
                (digest(hevc_code), ref, web_session, None if web_session else account["id"], now + GRANT_TTL, "hevc"),
            )
            if private:
                conn.execute("INSERT INTO tv_playback VALUES(?,?,?)", (digest(hevc_code), False, private))
    _seed_audio_langs(request.app.state, ref, result)
    start_preparation(request.app.state, ref, live, hevc=bool(hevc_code))
    if live:
        return {"hlsH264": f"/hls_h264/{code}.m3u8", "hls": f"/hls_h264/{code}.m3u8", "live": True, "codec": "h264"}
    # Keep the old field name and prefix for Roku installations that already validate them.
    public = {"hlsH264": f"/hls_h264/{code}.m3u8", "quality": "720p", "codec": "hevc" if hevc_code else "h264"}
    if hevc_code:
        public["hls"] = f"/api/v1/media/{hevc_code}/master.m3u8"
    # Exponer los idiomas de audio que reporta el proveedor (p.ej. "spa,spa,eng").
    if isinstance(result, dict):
        if result.get("audioInfo"):
            public["audioInfo"] = result["audioInfo"]
        if result.get("audioLangs"):
            public["audioLangs"] = result["audioLangs"]
        if result.get("encodeFormat"):
            public["encodeFormat"] = result["encodeFormat"]
    return public


def schedule_preload(app, *, kind: str, key: str, episode: int = 1, hevc: bool = False):
    """Precarga idempotente y acotada (sin crear grants en SQLite)."""
    preloading = getattr(app, "preloading", None)
    sem = getattr(app, "preload_sem", None)
    if preloading is None or sem is None:
        return
    cache_key = (kind, key, int(episode) if kind != "live" else 1, bool(hevc))
    now = time.monotonic()
    prev = preloading.get(cache_key)
    if prev:
        ts, task = prev
        if not task.done() or (now - ts < 30.0):
            return

    async def run():
        async with sem:
            try:
                if kind == "live":
                    path = "/api/live/play/" + quote(key, safe="")
                    res = await app.upstream.post(path, timeout=15)
                else:
                    path = "/api/play/" + quote(key, safe="")
                    res = await app.upstream.post(
                        path,
                        params={"quality": "720", "episode": int(episode), "force": 0, "hevc": int(bool(hevc))},
                        timeout=25,
                    )
                if res.status_code != 200:
                    return
                payload = res.json()
                ref = payload.get("sessionId") if isinstance(payload, dict) else None
                if isinstance(ref, str) and ref:
                    _seed_audio_langs(app, ref, payload)
                    start_preparation(app, ref, kind == "live", hevc=bool(hevc), warm=True)
            except (httpx.HTTPError, ValueError):
                return

    task = asyncio.create_task(run())
    preloading[cache_key] = (now, task)
    if len(preloading) > 128:
        oldest = next(iter(preloading))
        if oldest != cache_key:
            preloading.pop(oldest, None)


def checked_grant(request: Request, token: str):
    """Valida el permiso y la credencial que lo abrió. Recuerda los aciertos ``GRANT_SECONDS``.

    Cerrar sesión, desvincular o desactivar desde la API corta al instante. Ese plazo solo
    retrasa los vencimientos por fecha y los cambios hechos en la base desde otro proceso."""
    if not CODE.fullmatch(token):
        raise HTTPException(401, "Se requiere una sesión de reproducción")
    app = request.app.state
    # La credencial forma parte de la clave: conocer la URL no basta para acertar. La época se
    # lee antes de consultar: si algo cambia entretanto, lo que se guarde ya nace descartado.
    key = (app.store.access_epoch, digest("\n".join(
        (token, request.headers.get("Authorization", ""), request.cookies.get(COOKIE, "")))))
    known = _lru_get(app, "checked_grants", key, ttl=GRANT_SECONDS)
    if known is not None:
        _lru_put(app, "watching", digest(token), time.time(), maxlen=1024)
        return known
    now = int(time.time())
    with request.app.state.store.db() as conn:
        row = conn.execute("""
            SELECT g.*, t.live, t.private_hash, p.expires AS private_expires FROM playback_grants g
            LEFT JOIN tv_playback t ON t.grant_hash=g.token_hash
            LEFT JOIN tv_private p ON p.token_hash=t.private_hash AND p.device_id=g.device_id
            LEFT JOIN devices d ON g.device_id=d.id
            LEFT JOIN account_sessions a ON g.web_session_hash=a.token_hash
            JOIN users u ON u.id=COALESCE(d.user_id,a.user_id)
            JOIN effective_subscriptions s ON s.user_id=u.id
            WHERE g.token_hash=? AND g.expires>? AND u.enabled=1 AND s.enabled=1
            AND (s.expires_on IS NULL OR s.expires_on>=date('now'))
            AND (t.private_hash IS NULL OR p.expires>?)
            AND ((d.enabled=1 AND (d.token_expires IS NULL OR d.token_expires>unixepoch())) OR a.expires>?)
        """, (digest(token), now, now, now)).fetchone()
    if row is None:
        raise HTTPException(401, "La sesión de reproducción venció")
    if row["web_session_hash"] is not None:
        account = account_context(request, require_plan=True)
        if account is None or not secrets.compare_digest(account["token_hash"], row["web_session_hash"]):
            raise HTTPException(401, "Inicia sesión con la cuenta que abrió este vídeo")
    else:
        scheme, _, value = request.headers.get("Authorization", "").partition(" ")
        device = request.app.state.store.device(value) if scheme.lower() == "bearer" and CODE.fullmatch(value) else None
        if not device or device["id"] != row["device_id"]:
            raise HTTPException(401, "Reproduce desde el televisor vinculado")
    if row["private_hash"] and row["private_expires"] < now + 300:
        with request.app.state.store.db(revokes=False) as conn:
            conn.execute("UPDATE tv_private SET expires=? WHERE token_hash=? AND expires<? AND expires>?",
                         (now + 900, row["private_hash"], now + 300, now))
    result = row["legacy_id"], bool(row["live"]), (row["codec"] or "h264")
    _lru_put(app, "checked_grants", key, result, maxlen=1024, ttl=True)
    _lru_put(app, "watching", digest(token), time.time(), maxlen=1024)
    return result


async def _serve_master(grant: str, request: Request):
    ref, live, codec = checked_grant(request, grant)
    if live and request.app.state.direct_live:
        return await live_playlist(request, grant, ref)
    if live:
        return Response("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=5000000\n"
                        f"/api/v1/media/{grant}/index.m3u8\n",
                        media_type="application/vnd.apple.mpegurl", headers=HEADERS)
    if request.headers.get("authorization") or codec == "hevc":
        try:
            pending = request.app.state.preparing.get((False, ref))
            languages = await asyncio.shield(pending) if pending else None
            if languages is None:
                languages = await audio_tracks.detect(request.app.state, ref)
        except httpx.HTTPError:
            languages = []
        # Un televisor elige el descodificador HEVC por los CODECS de la lista maestra.
        if len(languages) > 1 or (languages and codec == "hevc" and request.headers.get("authorization")):
            body = audio_tracks.master(f"/api/v1/media/{grant}/track", languages, codec=codec)
            return Response(body, media_type="application/vnd.apple.mpegurl", headers=HEADERS)
    # Con un solo audio no hay nada que elegir: la lista de segmentos ahorra un viaje, como en el directo.
    return await vod_playlist(request, grant, ref, codec=codec)


@router.get("/hls_h264/{grant}.m3u8")
async def master(grant: str, request: Request):
    return await _serve_master(grant, request)


@router.get("/api/v1/media/{grant}/master.m3u8")
async def master_media(grant: str, request: Request):
    return await _serve_master(grant, request)


@router.get("/api/v1/media/{grant}/index.m3u8")
async def playlist(grant: str, request: Request):
    legacy_id, live, codec = checked_grant(request, grant)
    if live:
        return await live_playlist(request, grant, legacy_id)
    return await vod_playlist(request, grant, legacy_id, codec=codec)


async def vod_playlist(request, grant, legacy_id, track="", codec="h264"):
    src_prefix = "hls" if codec == "hevc" else "hls_h264"
    seg_prefix = "seg" if codec == "hevc" else "seg_h264"
    text = await _fetch_vod_playlist(request.app.state, src_prefix, legacy_id)
    lines = []
    expected = re.compile(rf"/{seg_prefix}/{re.escape(legacy_id)}/([0-9]+)\.ts")
    for line in text.splitlines():
        if line.startswith("#"):
            # The original VOD endpoint has no external keys, audio groups or URI attributes.
            if "URI=" in line.upper():
                raise HTTPException(502, "Formato de lista no compatible")
            lines.append(line)
        elif line:
            part = expected.fullmatch(line)
            if not part:
                raise HTTPException(502, "Formato de segmento no compatible")
            suffix = f"/track/{track}" if track else ""
            lines.append(f"/api/v1/media/{grant}{suffix}/{part[1]}.ts")
    return Response("\n".join(lines)+"\n", media_type="application/vnd.apple.mpegurl", headers=HEADERS)


@router.get("/api/v1/media/{grant}/{number}.ts")
async def segment(grant: str, number: int, request: Request):
    legacy_id, live, codec = checked_grant(request, grant)
    if live or number < 0 or number > 200000:
        raise HTTPException(404, "Segmento no encontrado")
    seg_prefix = "seg" if codec == "hevc" else "seg_h264"
    cached = _lru_get(request.app.state, "vod_raw_segs", (seg_prefix, legacy_id, number))
    if cached is not None:
        return Response(cached, media_type="video/mp2t", headers=HEADERS)
    return await stream_segment(request, f"/{seg_prefix}/{legacy_id}/{number}.ts")


async def track_context(request, grant, track):
    ref, live, codec = checked_grant(request, grant)
    if live:
        raise HTTPException(404, "Pista no disponible")
    try:
        languages = await audio_tracks.detect(request.app.state, ref)
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Pistas temporalmente no disponibles") from exc
    audio_tracks.select(track, languages)
    return ref, languages, codec


@router.get("/api/v1/media/{grant}/track/{track}/index.m3u8")
async def track_playlist(request: Request, grant: str, track: str):
    ref, _, codec = await track_context(request, grant, track)
    return await vod_playlist(request, grant, ref, track, codec=codec)


@router.get("/api/v1/media/{grant}/track/{track}/{number}.ts")
async def track_segment(request: Request, grant: str, track: str, number: int):
    ref, languages, codec = await track_context(request, grant, track)
    if not 0 <= number <= 200000:
        raise HTTPException(404, "Segmento no encontrado")
    app = request.app.state
    seg_prefix = "seg" if codec == "hevc" else "seg_h264"
    try:
        data = await _get_track_seg(app, seg_prefix, ref, track, languages, number)
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Segmento temporalmente no disponible") from exc
    return Response(data, media_type="video/mp2t", headers=HEADERS)


async def live_window(app, ref):
    # Multiple edges can return older windows. Keep only the last advancing
    # playlist per station. Rewrite its opaque segment URLs per grant below.
    windows = app.live_windows
    path = f"/live_proxy/{ref}.m3u8"
    for attempt in range(2):
        previous = windows.get(ref)
        try:
            response = await app.upstream.get(path, timeout=10)
            response.raise_for_status()
            body = response.text
            if not body.startswith("#EXTM3U") or len(body) > 131072:
                raise HTTPException(502, "Lista de directo no válida")
            seq = re.search(r"(?m)^#EXT-X-MEDIA-SEQUENCE:(\d+)", body)
            if not seq:
                return body
            count = sum(s.startswith("/live_proxy/") for s in body.splitlines())
            if not count:
                raise HTTPException(502, "Lista de directo vacía")
            edge = int(seq[1]) + count
            previous = windows.get(ref)
            if not previous or edge > previous[0]:
                windows[ref] = (edge, time.monotonic(), body)
                windows.move_to_end(ref)
                if len(windows) > 256:
                    windows.popitem(last=False)
                return body
        except httpx.HTTPError:
            previous = windows.get(ref)
        if previous and time.monotonic() - previous[1] < 18:
            return previous[2]
        if not attempt:
            # The resolver deduplicates concurrent refreshes of the same channel.
            try:
                refresh = await app.upstream.post(
                    "/api/live/play/" + quote(ref[5:], safe="") + "?force=1", timeout=12)
                refresh.raise_for_status()
            except httpx.HTTPError:
                break
    # Permit an encoder restart on the next connection, never rewind this response.
    if previous and windows.get(ref) is previous and time.monotonic() - previous[1] > 40:
        windows.pop(ref, None)
    raise HTTPException(503, "Señal temporalmente no disponible")


async def live_playlist(request, grant, ref):
    app = request.app.state
    pending = app.preparing.get((True, ref))
    body = await asyncio.shield(pending) if pending else None
    if not body:
        body = await live_window(app, ref)
    elif app.preparing.get((True, ref)) is pending:
        app.preparing.pop((True, ref))
    # Only expose opaque IDs for paths actually returned by the local resolver.
    segments = request.app.state.live_segments
    lines = []
    for raw in body.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            if "URI=" in line.upper():
                raise HTTPException(502, "Lista externa no admitida")
        elif line:
            if not line.startswith(f"/live_proxy/{ref}/") or len(line) > 8192:
                raise HTTPException(502, "Segmento de directo no válido")
            part = digest(line)
            segments[part] = (ref, line)
            segments.move_to_end(part)
            if len(segments) > 16384:
                segments.popitem(last=False)
            line = f"/api/v1/media/{grant}/live/{part}.ts"
        lines.append(line)
    return Response("\n".join(lines)+"\n", media_type="application/vnd.apple.mpegurl", headers=HEADERS)


@router.get("/api/v1/media/{grant}/live/{part}.ts")
async def live_segment(request: Request, grant: str, part: str):
    ref, live, _ = checked_grant(request, grant)
    found = request.app.state.live_segments.get(part)
    if not live or not found or found[0] != ref:
        raise HTTPException(404, "Segmento no disponible")
    return await stream_segment(request, found[1])


async def stream_segment(request, path):
    upstream = request.app.state.upstream
    upstream_request = upstream.build_request("GET", path)
    try:
        response = await upstream.send(upstream_request, stream=True)
    except httpx.RequestError as exc:
        raise HTTPException(503, "Segmento temporalmente no disponible") from exc
    if response.status_code != 200:
        await response.aclose()
        raise HTTPException(404 if response.status_code == 404 else 503, "Segmento no disponible")
    async def body():
        try:
            async for chunk in response.aiter_bytes():
                yield chunk
        finally:
            await response.aclose()
    headers = dict(HEADERS)
    # The decoded size is only known when the upstream did not compress the body.
    if "Content-Length" in response.headers and "Content-Encoding" not in response.headers:
        headers["Content-Length"] = response.headers["Content-Length"]
    return StreamingResponse(body(), media_type="video/mp2t", headers=headers)
