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
from concurrent.futures import FIRST_COMPLETED, wait
import os
import re
import secrets
import time
import urllib.parse

import aiohttp

from .media import MediaClient, MediaPolicyError, check_url, read_bounded, start_probe, transport_url

from . import config
from .live_watch import health
from .metrics import metrics
from .resolver import SingleFlight, alongside, portal_call, url_expiry
from vendor import portal_live

LIVE_SESSION_PREFIX = "live_"


# El proveedor publica cada canal en varios CDN y contesta en 0,2 s. Si uno calla este tiempo se
# pregunta también al siguiente, y vale el primero que dé la lista.
LIVE_SILENCE = 1.0
# Con el directo en marcha: lo que se espera una lista o el comienzo de un segmento.
LIVE_PATIENCE = 2.0
# A veces el CDN tarda un momento en publicar una señal que acaba de pedirse.
RECHECK = 0.4
PLAYLIST_MAX = 256 * 1024
NO_ANSWER = "sin respuesta"
ROUTE = ("mediaUrl", "baseUrl", "authBase")
_unknown_hosts: set[str] = set()


class NoSignal(RuntimeError):
    """Todos los CDN del canal contestan que no existe: el proveedor no lo está emitiendo."""


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or ""


def _routes(cdns, play_code: str, license_: str, prefer: str = "") -> list[dict]:
    """Los CDN permitidos con su firma. Primero ``prefer``, el que ya está sirviendo este canal."""
    found, last = [], None
    for host, auth_base in cdns:
        try:
            url = transport_url(f"http://{host}/live/{play_code}.m3u8")
            portal_live.live_headers(auth_base, license_)
        except (RuntimeError, MediaPolicyError) as e:
            last = e
            if isinstance(e, MediaPolicyError) and host not in _unknown_hosts and len(_unknown_hosts) < 64:
                _unknown_hosts.add(host)
                print(f"[live] CDN fuera de la lista permitida: {host}", flush=True)
            continue
        found.append({"mediaUrl": url, "baseUrl": url.rsplit("/", 1)[0], "authBase": auth_base})
    if not found:
        raise last or RuntimeError("sin CDN de directo")
    return sorted(found, key=lambda r: _host(r["mediaUrl"]) != prefer)


def _first_playlist(routes: list[dict], license_: str, silence: float):
    """(ruta, lista, respuestas fallidas) del primer CDN que la dé; sin ruta si no la da ninguno."""
    left, waiting, answers = list(routes), {}, []
    deadline = time.monotonic() + 8
    try:
        while left or waiting:
            if left:
                route = left.pop(0)
                headers, _ = portal_live.live_headers(route["authBase"], license_)
                waiting[start_probe(route["mediaUrl"], headers, 8, PLAYLIST_MAX)] = route
            done, _ = wait(waiting, timeout=silence if left else max(0.0, deadline - time.monotonic()),
                           return_when=FIRST_COMPLETED)
            if not done and not left:
                answers.append(NO_ANSWER)
                break
            for call in done:
                route = waiting.pop(call)
                try:
                    status, body = call.result()
                except Exception as e:  # noqa: BLE001 - queda el otro CDN
                    answers.append(type(e).__name__)
                    continue
                if status == 200 and body.startswith(b"#EXTM3U"):
                    return route, body, answers
                answers.append(status)
        return None, b"", answers
    finally:
        for call in waiting:
            call.cancel()


def resolve_live(channel_code: str, title: str | None = None, prefer: str = "", rounds: int = 2) -> dict:
    """Resuelve un canal en vivo y devuelve la sesión (playlist HLS directa).

    ``NoSignal`` si el proveedor no lo emite; con ``rounds=1`` lo dice sin preguntar otra vez."""
    code = str(channel_code or "").strip()
    if not code:
        raise RuntimeError("channelCode vacío")

    # 1) Señal actual + CDNs en paralelo (independientes en PortalCore).
    with alongside(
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
    ) as slb_fut:
        play = portal_call(
            "v4/startPlayLive", {"channelCode": code, "columnId": 0, "type": "1"}, 20
        )
        slb = slb_fut.result()

    signal = portal_live.live_signal(play)
    if not signal:
        raise RuntimeError(f"startPlayLive no devolvió señal para {code}")
    play_code = signal.get("playCode") or code
    license_ = signal["license"]

    cdns = portal_live.live_cdns(slb)
    if not cdns:
        raise RuntimeError(f"getSlbInfo no expuso CDN live cfl para {code}")

    # 3) Firmar y abrir la playlist en el primer CDN que responda.
    routes = _routes(cdns, play_code, license_, prefer)
    for turn in range(rounds):
        if turn:
            time.sleep(RECHECK)
        with metrics.timed("live.playlist"):
            # La segunda vez se pregunta a todos a la par: ya se ha esperado bastante.
            route, body, answers = _first_playlist(routes, license_, 0 if turn else LIVE_SILENCE)
        if route:
            now = int(time.time())
            expires = url_expiry(license_) or portal_live.expired_of(route["authBase"])
            return {
                "_startup_playlist": (time.monotonic(), body),
                "sessionId": LIVE_SESSION_PREFIX + code,
                "channelCode": code,
                "title": title or code,
                # Guardamos la base de firma y la licencia (no solo las
                # cabeceras) para re-firmar sign_o3 en cada fetch del proxy:
                # el CDN valida frescura del start_moment.
                **route,
                "headers": portal_live.live_headers(route["authBase"], license_)[0],
                "license": license_,
                # Los demás CDN del canal, por si este falla a mitad.
                "backups": [r for r in routes if r is not route],
                "isHls": True,
                "quality": "live",
                "resolver": "direct",
                "resolvedAt": now,
                "expiresAt": expires if expires > now else now + 7200,
            }
        if NO_ANSWER in answers:
            break
    if answers and all(answer == 404 for answer in answers):
        raise NoSignal(f"404 en {len(answers)} CDN")
    raise RuntimeError(f"No se pudo abrir el canal en vivo: {answers}")


def live_session_public(s: dict, reused: bool | None = None) -> dict:
    d = {k: v for k, v in s.items() if k not in ("headers", "authBase", "license", "backups", "_startup_playlist")}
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
    code = str(channel_code).strip()
    session_id = LIVE_SESSION_PREFIX + code
    cur = store.get(session_id)
    if not force:
        if cur and cur.get("expiresAt", 0) > time.time() + 30:
            age = time.time() - cur.get("resolvedAt", 0)
            # Re-resolver si la señal es vieja: el edge invalida licencias
            # antes de su `expired` (devuelve 409) y re-resolver es barato.
            if age < config.LIVE_RESOLVE_MAX_AGE:
                return cur, True

    # Quien ya esté viendo el canal sigue en el mismo CDN, aunque otro conteste antes.
    recent = cur and time.time() - cur.get("resolvedAt", 0) < 2 * config.LIVE_RESOLVE_MAX_AGE
    prefer = _host(cur["mediaUrl"]) if recent and cur.get("mediaUrl") else ""

    async def factory():
        try:
            sess = await asyncio.to_thread(
                resolve_live, channel_code, title, prefer, 1 if health.is_off(code) else 2)
        except NoSignal:
            health.seen(code, False)
            raise
        health.seen(code, True)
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


def other_cdn(store, s: dict, tried=()) -> dict | None:
    """Pasa el canal a otro de sus CDN y devuelve la sesión que queda, o nada si no tiene más."""
    now = store.get(s["sessionId"])
    if now and now.get("mediaUrl") != s["mediaUrl"]:
        return now if _host(now.get("mediaUrl") or "") not in tried else None  # Ya lo cambió otro espectador.
    backups = s.get("backups") or []
    route = next((b for b in backups if _host(b["mediaUrl"]) not in tried), None)
    if route is None:
        return None
    moved = dict(s, **route, backups=[b for b in backups if b is not route] + [{k: s[k] for k in ROUTE}])
    store.put(moved)
    metrics.incr("live.cdn_changes")
    print(f"[live] {s.get('title')}: falla {_host(s['mediaUrl'])}, sigue {_host(moved['mediaUrl'])}", flush=True)
    return moved


async def fetch_playlist(store, media, s: dict) -> tuple[dict, bytes] | None:
    """La lista del momento y la sesión que la dio.

    Un CDN callado recibe la pregunta otra vez, porque tropieza y a la siguiente contesta. Si
    vuelve a callar, o falla, sigue otro. Un permiso caducado se pide de nuevo una sola vez."""
    silent = renewed = False
    tried = set()
    while True:
        status = 0
        try:
            async with asyncio.timeout(LIVE_PATIENCE):
                resp = await media.open_stream(s["mediaUrl"], signed_headers(s))
                status = resp.status
                if status in (200, 206):
                    async with resp:
                        return s, await read_bounded(resp, PLAYLIST_MAX)
                await resp.release()
        except TimeoutError:
            if not silent:
                silent = True
                continue
        except (aiohttp.ClientError, OSError, MediaPolicyError):
            pass
        if status in _LIVE_RETRY_STATUS and not renewed:
            renewed = True
            s = await refresh_live_session(store, s.get("channelCode"), s.get("title"))
        else:
            tried.add(_host(s["mediaUrl"]))
            s = other_cdn(store, s, tried)
        if not s:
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


# Lo que se ha enseñado de cada canal: {sid: ({segmento: número}, siguiente número, cuándo)}.
_served: OrderedDict[str, tuple[dict[str, int], int, float]] = OrderedDict()
_REMEMBERED = 64


def _numbering(sid: str, first: int, names: list[str]) -> int:
    """Número del primer segmento, siguiendo la cuenta que ya veía la gente.

    Uno de cada cuatro canales sale de varios servidores que numeran los mismos segmentos cada uno a su
    manera, y según cuál conteste la cuenta salta o retrocede: el reproductor se para o vuelve atrás.
    Se casan por el último segmento ya enseñado. Si no hay ninguno, se sigue la cuenta del proveedor
    cuando encaja con la que se llevaba, y si no, tras el último."""
    now = time.monotonic()
    known, following, shown = _served.pop(sid, ({}, 0, 0.0))
    start = first
    if known and now - shown < 60:
        met = next((i for i in reversed(range(len(names))) if names[i] in known), None)
        if met is not None:
            start = known[names[met]] - met
        elif not 0 <= first - following <= 12:  # Lo que cabe en un minuto.
            start = following + 1 - len(names)
    else:
        known, following = {}, 0
    known = {**known, **{name: start + i for i, name in enumerate(names)}}
    while len(known) > _REMEMBERED:
        del known[min(known, key=known.get)]
    _served[sid] = known, max(following, start + len(names)), now
    if len(_served) > 256:
        _served.popitem(last=False)
    return start


def rewrite_live_playlist(body: bytes, sid: str, session: dict) -> bytes:
    if not valid_live_session(session, sid) or not body.startswith(b"#EXTM3U"):
        raise MediaPolicyError("Lista de directo no válida")
    lines = []
    names = []
    sequence = None
    count = 0
    for raw in body.decode("utf-8", "replace").splitlines():
        line = raw.strip()
        if line.startswith("#"):
            if "URI=" in line.upper():
                raise MediaPolicyError("Referencia externa no permitida")
            if re.fullmatch(r"#EXT-X-MEDIA-SEQUENCE:\d{1,18}", line):
                sequence = len(lines)
        elif line:
            count += 1
            if count > 256:
                raise MediaPolicyError("Demasiados segmentos")
            url = _segment_url(line, session)
            names.append(url.rsplit("/", 1)[1])
            handle = _issue(sid, url)
            line = f"/live_proxy/{sid}/{handle}"
        lines.append(line)
    if not count:
        raise MediaPolicyError("Lista sin segmentos")
    if sequence is not None:
        tag, _, first = lines[sequence].partition(":")
        lines[sequence] = f"{tag}:{_numbering(sid, int(first), names)}"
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
                    # Quien pida el segmento espera a esta descarga: una muda no puede retenerlo.
                    with metrics.timed("live.prefetch"):
                        async with asyncio.timeout(3 * LIVE_PATIENCE):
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
