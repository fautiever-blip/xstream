"""Resolución de TV en vivo (Magis/Xuper) + proxy HLS local.

Flujo verificado sin emulador y sin cuenta (semillas anónimas; VIP opcional):
``v4/startPlayLive`` -> señal (playCode+license) -> ``v14/getSlbInfo`` -> CDN
``tag=live`` con firma cfl -> playlist ``/live/<playCode>.m3u8`` firmada con
``sign_o3`` -> proxy HLS local que reescribe los segmentos (el CDN rota de host).

La sesión queda en ``SessionStore`` con ``sessionId = live_<channelCode>``.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import os
import re
import secrets
import time
import urllib.parse
from .media import MediaClient, MediaPolicyError, check_url, probe, read_bounded, transport_url

from . import config
from .metrics import metrics
from .resolver import SingleFlight, portal_call, url_expiry
from vendor import portal_live

LIVE_SESSION_PREFIX = "live_"


def _http_get(url, headers=None, rng=None, timeout=20, max_bytes=None):
    h = dict(headers or {})
    h.setdefault("User-Agent", portal_live.LIVE_UA)
    if rng:
        h["Range"] = rng
    return probe(url, h, timeout, max_bytes)


def resolve_live(channel_code: str, title: str | None = None) -> dict:
    """Resuelve un canal en vivo y devuelve la sesión (playlist HLS directa)."""
    code = str(channel_code or "").strip()
    if not code:
        raise RuntimeError("channelCode vacío")

    # 1) Señal actual + CDNs en paralelo (independientes en PortalCore).
    with ThreadPoolExecutor(max_workers=2) as pool:
        play_fut = pool.submit(
            portal_call,
            "v4/startPlayLive",
            {"channelCode": code, "columnId": 0, "type": "1"},
            20,
        )
        slb_fut = pool.submit(
            portal_call,
            "v14/getSlbInfo",
            {
                "hasPay": "0",
                "userIdentity": "1",
                "type": "merge",
                "appVer": portal_live.LIVE_APP_VERSION,
                "lang": "es",
                "encMediaSupported": 1,
                "liveCodeList": [code],
                "appParams": "",
                "reserve1": "02:00:00:00:00:00",
                "pipFlag": "0",
            },
            20,
        )
        play = play_fut.result()
        slb = slb_fut.result()

    signal = portal_live.live_signal(play)
    if not signal:
        raise RuntimeError(f"startPlayLive no devolvió señal para {code}")
    play_code = signal.get("playCode") or code
    license_ = signal["license"]

    cdns = portal_live.live_cdns(slb)
    if not cdns:
        raise RuntimeError(f"getSlbInfo no expuso CDN live cfl para {code}")

    # 3) Firmar y abrir la playlist (reintento: el CDN propaga la señal con
    #    un par de segundos de retraso en ocasiones).
    last = None
    for host, auth_base in cdns:
        try:
            url = transport_url(f"http://{host}/live/{play_code}.m3u8")
            headers, now_ms = portal_live.live_headers(auth_base, license_)
        except (RuntimeError, MediaPolicyError) as e:
            last = e
            continue
        for attempt in range(2):
            try:
                with metrics.timed("live.playlist"):
                    st, body = _http_get(url, headers, timeout=12, max_bytes=256 * 1024)
            except Exception as e:  # noqa: BLE001
                last = e
                break
            if st == 200 and body.startswith(b"#EXTM3U"):
                now = int(time.time())
                expires = url_expiry(license_) or portal_live.expired_of(auth_base)
                return {
                    "_startup_playlist": (time.monotonic(), body),
                    "sessionId": LIVE_SESSION_PREFIX + code,
                    "channelCode": code,
                    "title": title or code,
                    "mediaUrl": url,
                    "baseUrl": url.rsplit("/", 1)[0],
                    # Guardamos la base de firma y la licencia (no solo las
                    # cabeceras) para re-firmar sign_o3 en cada fetch del proxy:
                    # el CDN valida frescura del start_moment.
                    "headers": headers,
                    "authBase": auth_base,
                    "license": license_,
                    "isHls": True,
                    "quality": "live",
                    "resolver": "direct",
                    "resolvedAt": now,
                    "expiresAt": expires if expires > now else now + 7200,
                }
            if attempt == 0:
                time.sleep(1.5)
            else:
                last = f"HTTP {st} body={body[:60]!r}"
    raise RuntimeError(
        "No se pudo abrir el canal en vivo: " + (repr(last)[:200] if last else "desconocido")
    )


def live_session_public(s: dict, reused: bool | None = None) -> dict:
    d = {k: v for k, v in s.items() if k not in ("headers", "authBase", "license", "_startup_playlist")}
    d.pop("headers", None)
    d.pop("authBase", None)
    d.pop("license", None)
    d["hls"] = f"/live_proxy/{s['sessionId']}.m3u8"
    d["expiresIn"] = max(0, int((s.get("expiresAt") or 0) - time.time()))
    if reused is not None:
        d["reused"] = reused
    return d


def signed_headers(s: dict) -> dict:
    """Cabeceras re-firmadas (sign_o3 fresco) para fetches del proxy."""
    auth_base = s.get("authBase")
    license_ = s.get("license")
    if auth_base and license_:
        headers, _ = portal_live.live_headers(auth_base, license_)
        return headers
    return dict(s.get("headers") or {})


# --------------------------------------------------------------------------- #
# Orquestación (single-flight por canal)
# --------------------------------------------------------------------------- #
_sf = SingleFlight()
# In-memory only. Never persist provider playlists or return raw segment URLs.
_startup = OrderedDict()


def take_playlist(session):
    entry = _startup.pop(session["sessionId"], None)
    if entry and entry[0] is session and time.monotonic() - entry[1] < 1.5:
        return entry[2]
    return None


async def resolve_and_store_live(
    store,
    channel_code: str,
    title: str | None = None,
    force: bool = False,
    media=None,
) -> tuple[dict, bool]:
    session_id = LIVE_SESSION_PREFIX + str(channel_code).strip()
    if not force:
        cur = store.get(session_id)
        if cur and cur.get("expiresAt", 0) > time.time() + 30:
            age = time.time() - cur.get("resolvedAt", 0)
            # Re-resolver si la señal es vieja: el edge invalida licencias
            # antes de su `expired` (devuelve 409) y re-resolver es barato.
            if age < config.LIVE_RESOLVE_MAX_AGE:
                return cur, True

    async def factory():
        sess = await asyncio.to_thread(resolve_live, channel_code, title)
        initial = sess.pop("_startup_playlist", None)
        store.put(sess)
        if initial:
            _startup[session_id] = (sess, *initial)
            _startup.move_to_end(session_id)
            if len(_startup) > 32:
                _startup.popitem(last=False)
            if media is not None:
                prefetch_live_segments(initial[1], session_id, sess, media)
        return sess

    return await _sf.do(("live", session_id), factory), False


# Estados del edge de live que indican señal/edge inválido: se re-resuelve.
_LIVE_RETRY_STATUS = (401, 403, 409)


async def refresh_live_session(store, channel_code: str, title: str | None = None) -> dict | None:
    """Re-resuelve un canal (por 409/403 del edge) y devuelve la sesión nueva."""
    try:
        sess, _ = await resolve_and_store_live(store, channel_code, title, force=True)
        return sess
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Proxy HLS del directo
# --------------------------------------------------------------------------- #
# Only playlist-issued opaque handles reach the segment endpoint. Neither an
# HTTP path parameter nor the client-facing playlist can carry a destination.
_segments = OrderedDict()
_handles = {}
_SEGMENT_TTL = 180
_MAX_SEGMENTS = 16384


def valid_live_session(s, sid):
    if not s or not sid.startswith(LIVE_SESSION_PREFIX) or sid != s.get("sessionId"):
        return False
    code = str(s.get("channelCode") or "").strip()
    if not code or sid != LIVE_SESSION_PREFIX + code or not s.get("isHls"):
        return False
    try:
        parts = check_url(s.get("mediaUrl"))
    except MediaPolicyError:
        return False
    return (parts.path.endswith(".m3u8") and parts.path.count("/") == 2
            and parts.path.startswith("/live/")
            and s.get("baseUrl") == parts._replace(path="/live", query="").geturl())


def _segment_url(value, session):
    if not value or value.startswith("//") or any(ch in value for ch in ("\\", "#", "%")):
        raise MediaPolicyError("Segmento no válido")
    if any(p in (".","..") for p in value.split("/")):
        raise MediaPolicyError("Ruta de segmento no válida")
    url = urllib.parse.urljoin(session["baseUrl"] + "/", value)
    origin = check_url(session["mediaUrl"])
    dest = check_url(url)
    allowed = {h.strip().lower() for h in os.getenv("XSTREAM_LIVE_SEGMENT_HOSTS", "").split(",") if h.strip()}
    if (dest.scheme != origin.scheme or (dest.netloc != origin.netloc and dest.hostname not in allowed)
            or dest.query or dest.port != origin.port):
        raise MediaPolicyError("Destino de segmento no permitido")
    folder = origin.path.removesuffix(".m3u8") + "/"
    if not dest.path.startswith(folder) or not re.fullmatch(r"[A-Za-z0-9._-]+\.ts", dest.path[len(folder):]):
        raise MediaPolicyError("Segmento ajeno al canal")
    return url


def _issue(sid, url):
    now = time.monotonic()
    key = (sid, url)
    while _segments:
        oldest = next(iter(_segments))
        end, pair = _segments[oldest]
        if end > now and len(_segments) < _MAX_SEGMENTS:
            break
        del _segments[oldest]
        del _handles[pair]
    handle = _handles.get(key) or secrets.token_urlsafe(24)
    _handles[key] = handle
    _segments[handle] = (now + _SEGMENT_TTL, key)
    _segments.move_to_end(handle)
    return handle


def resolve_segment(session, sid, handle):
    if not valid_live_session(session, sid) or not re.fullmatch("[A-Za-z0-9_-]{32}", handle):
        return None
    issued = _segments.get(handle)
    if not issued or issued[0] <= time.monotonic() or issued[1][0] != sid:
        return None
    try:
        return _segment_url(issued[1][1], session)
    except MediaPolicyError:
        return None


def rewrite_live_playlist(body: bytes, sid: str, session: dict) -> bytes:
    if not valid_live_session(session, sid) or not body.startswith(b"#EXTM3U"):
        raise MediaPolicyError("Lista de directo no válida")
    lines = []
    count = 0
    for raw in body.decode("utf-8", "replace").splitlines():
        line = raw.strip()
        if line.startswith("#"):
            if "URI=" in line.upper():
                raise MediaPolicyError("Referencia externa no permitida")
        elif line:
            count += 1
            if count > 256:
                raise MediaPolicyError("Demasiados segmentos")
            handle = _issue(sid, _segment_url(line, session))
            line = f"/live_proxy/{sid}/{handle}"
        lines.append(line)
    if not count:
        raise MediaPolicyError("Lista sin segmentos")
    return ("\n".join(lines) + "\n").encode("utf-8")


# --------------------------------------------------------------------------- #
# Caché RAM y prefetch de segmentos en vivo
# --------------------------------------------------------------------------- #
_live_seg_cache: OrderedDict[str, tuple[float, bytes, str]] = OrderedDict()
_live_inflight: dict[str, asyncio.Future] = {}
_live_prefetch_sem: asyncio.Semaphore | None = None


def _get_live_prefetch_sem() -> asyncio.Semaphore:
    global _live_prefetch_sem
    if _live_prefetch_sem is None:
        _live_prefetch_sem = asyncio.Semaphore(4)
    return _live_prefetch_sem


def get_cached_live_segment(seg_url: str) -> tuple[bytes, str] | None:
    entry = _live_seg_cache.get(seg_url)
    if not entry:
        return None
    exp, data, content_type = entry
    if exp <= time.monotonic():
        _live_seg_cache.pop(seg_url, None)
        return None
    _live_seg_cache.move_to_end(seg_url)
    return data, content_type


def put_cached_live_segment(
    seg_url: str, data: bytes, content_type: str = "video/MP2T"
) -> None:
    if not data or len(data) > 16 * 1024 * 1024:
        return
    now = time.monotonic()
    while _live_seg_cache:
        oldest = next(iter(_live_seg_cache))
        if _live_seg_cache[oldest][0] > now and len(_live_seg_cache) < config.LIVE_RAM_SEG_CACHE_MAX:
            break
        _live_seg_cache.pop(oldest, None)
    _live_seg_cache[seg_url] = (now + config.LIVE_SEG_CACHE_TTL, data, content_type)
    _live_seg_cache.move_to_end(seg_url)


def get_inflight_live_segment(seg_url: str) -> asyncio.Future | None:
    return _live_inflight.get(seg_url)


def prefetch_live_segments(body: bytes, sid: str, session: dict, media_client) -> None:
    """Prefetch en background de los últimos segmentos del borde en vivo."""
    if not valid_live_session(session, sid) or not body.startswith(b"#EXTM3U"):
        return
    if not isinstance(media_client, MediaClient) and not getattr(media_client, "allow_prefetch", None) is True:
        return
    urls: list[str] = []
    for raw in body.decode("utf-8", "replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            urls.append(_segment_url(line, session))
        except MediaPolicyError:
            continue
    if not urls:
        return
    targets = urls[-config.LIVE_PREFETCH_SEGMENTS :]
    # Empezar por el segmento donde arrancan la mayoría de los reproductores (n-2 / n-3).
    for url in targets:
        if get_cached_live_segment(url) is not None or url in _live_inflight:
            continue

        async def _download(target_url: str = url) -> tuple[bytes, str] | None:
            sem = _get_live_prefetch_sem()
            async with sem:
                resp = None
                try:
                    with metrics.timed("live.prefetch"):
                        resp = await media_client.open_stream(
                            target_url, signed_headers(session)
                        )
                        if resp.status not in (200, 206):
                            resp.release()
                            return None
                        ct = resp.headers.get("Content-Type", "video/MP2T")
                        async with resp:
                            data = await read_bounded(resp, 16 * 1024 * 1024)
                    put_cached_live_segment(target_url, data, ct)
                    return data, ct
                except Exception:  # noqa: BLE001
                    if resp is not None:
                        try:
                            resp.release()
                        except Exception:
                            pass
                    return None
                finally:
                    _live_inflight.pop(target_url, None)

        fut = asyncio.ensure_future(_download())
        _live_inflight[url] = fut
