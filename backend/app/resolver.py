"""Resolución de sesiones de reproducción.

- **720p directo**: PortalCore + CDN sin emulador (``portal_client`` + ``idxg``).
- **1080p emulador**: adaptador opcional que importa ``xuper_engine`` del
  backend viejo (solo local, requiere ADB/emulador).

Concurrencia: semáforo ``RESOLVE_CONCURRENCY`` + *single-flight* por clave
``(contentId, quality, episodio)`` para no saturar PortalCore; los que esperan la
misma clave reciben la sesión con ``reused: true``.

Sesiones por episodio (720p series): episodio 1 -> ``<contentId>`` (compatible),
episodio N>=2 -> ``<contentId>_e<N>``.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from functools import lru_cache
import importlib.util
import sys
import threading
import time
import urllib.parse
from .media import MediaPolicyError, probe, start_probe, transport_url

from . import config
from .catalog import get_catalog
from .metrics import metrics
from .player import DiskCache
from .sessions import SessionStore
from vendor import idxg as idxg_mod
from vendor import portal_client as portal

SLB_BEAN = {
    "hasPay": "0",
    "userIdentity": "1",
    "type": "merge",
    "appVer": "49920",
    "lang": "es",
    "encMediaSupported": 1,
    "liveCodeList": ["masnew_live"],
    "appParams": "",
    "reserve1": "02:00:00:00:00:00",
    "pipFlag": "0",
}

# Rotación de semillas anónimas (round-robin) con cooldown por semilla agotada.
_seed_cursor = 0
_seed_lock = threading.Lock()
_seed_cooldown: dict[str, float] = {}


def _seed_key(seed: dict) -> str:
    return str(seed.get("userId") or seed.get("userToken") or "")


def _mark_seed_cooldown(seed: dict, seconds: float = 1800.0) -> None:
    key = _seed_key(seed)
    if not key:
        return
    with _seed_lock:
        _seed_cooldown[key] = time.monotonic() + seconds


def _pick_seeds(seeds: list, count: int) -> list:
    global _seed_cursor
    if not seeds:
        return []
    now = time.monotonic()
    with _seed_lock:
        for k in [k for k, until in _seed_cooldown.items() if until <= now]:
            _seed_cooldown.pop(k, None)
        healthy = [s for s in seeds if _seed_cooldown.get(_seed_key(s), 0.0) <= now]
        pool = healthy if healthy else list(seeds)
        n = len(pool)
        want = min(count, n)
        start = _seed_cursor % n
        _seed_cursor += 1
    # Strided traversal avoids getting trapped in contiguous expired tail blocks
    # while spreading concurrent load across healthy seeds.
    import math

    step = 1
    if n > 10:
        for candidate in (11, 7, 5, 3, 2):
            if math.gcd(candidate, n) == 1:
                step = candidate
                break
    return [pool[(start + i * step) % n] for i in range(want)]


def _seed_is_expired(err: Exception) -> bool:
    """True si el error es de sesión vencida o desplazada (token/semilla rechazados)."""
    msg = str(err)
    return any(
        k in msg
        for k in ("aaa100027", "aaa100028", "aaa100083", "登录已过期", "未登录", "其他设备", "login")
    )


def anon_call(endpoint: str, fields: dict, timeout: int = 20, _refreshed: bool = False):
    """Llamada PortalCore con sesión anónima (pool público de semillas), rotando.

    PortalCore aplica *rate-limiting* y revocación por lote en el pool: con
    semillas contiguas vencidas (``aaa100027``/``aaa100083``), se recorre con
    paso espaciado evitando las enfriadas y, si todo falla por sesión, se
    refresca el pool una vez.
    """
    seeds = portal.load_seeds()
    if not seeds:
        raise RuntimeError("no hay semillas anónimas disponibles")
    attempts = min(len(seeds), max(config.ANON_SEED_ATTEMPTS, 18))
    last = None
    expired = False
    for seed in _pick_seeds(seeds, attempts):
        try:
            s = portal.Session(seed)
            return s.call(endpoint, fields, timeout=timeout)
        except Exception as e:  # noqa: BLE001 - rotar a la siguiente semilla
            last = e
            if _seed_is_expired(e):
                expired = True
                _mark_seed_cooldown(seed)
                continue
            time.sleep(0.02)
            continue
    # Un solo refresco del pool si todo falló por sesión vencida (evita bucle).
    if expired and not _refreshed:
        try:
            portal.load_seeds(force=True)
            with _seed_lock:
                _seed_cooldown.clear()
            return anon_call(endpoint, fields, timeout=timeout, _refreshed=True)
        except Exception as e:  # noqa: BLE001
            last = e
    raise last if last is not None else RuntimeError("anon_call sin semillas utilizables")


def portal_call(endpoint: str, fields: dict, timeout: int = 20):
    # Fixed metric names only. Never record customer, title or upstream identifiers.
    phase = {"v4/startPlayLive": "live.signal", "v14/getSlbInfo": "portal.routing",
             "v4/getItemData": "vod.episodes", "v10/startPlayVOD": "vod.start"}
    with metrics.timed(phase.get(endpoint, "portal.other")):
        return _portal_call(endpoint, fields, timeout)


def _portal_call(endpoint: str, fields: dict, timeout: int):
    """Resolución: 720p por semillas anónimas; VIP solo como respaldo opcional."""
    anon_err = None
    try:
        return anon_call(endpoint, fields, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        anon_err = e
    if config.ALLOW_VIP_FALLBACK:
        try:
            return portal.vip_call(endpoint, fields, timeout=timeout)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(
                f"{endpoint}: anónimo ({str(anon_err)[:120]}) y VIP ({str(e)[:120]}) fallaron"
            ) from e
    raise RuntimeError(f"{endpoint} (anónimo): {str(anon_err)[:200]}") from anon_err


# Un hilo más por resolución. asyncio no corre más de 32 a la vez, así que ninguna espera turno.
_side_calls = ThreadPoolExecutor(max_workers=32, thread_name_prefix="xst-portal")


@contextmanager
def alongside(fn, *args):
    """Ejecuta ``fn`` a la vez que el bloque. Al salir, también con error, ya ha terminado: así
    ``RESOLVE_CONCURRENCY`` sigue acotando las llamadas simultáneas a PortalCore."""
    call = _side_calls.submit(fn, *args)
    try:
        yield call
    finally:
        wait([call])


_resolve_sem: asyncio.Semaphore | None = None


def get_semaphore() -> asyncio.Semaphore:
    global _resolve_sem
    if _resolve_sem is None:
        _resolve_sem = asyncio.Semaphore(config.RESOLVE_CONCURRENCY)
    return _resolve_sem


class SingleFlight:
    """Dedup de tareas asíncronas por clave (los esperadores comparten resultado)."""

    def __init__(self) -> None:
        self._inflight: dict[object, asyncio.Future] = {}
        self._lock = asyncio.Lock()

    async def do(self, key, factory):
        async with self._lock:
            fut = self._inflight.get(key)
            if fut is None:
                fut = asyncio.ensure_future(factory())
                self._inflight[key] = fut
        try:
            return await fut
        finally:
            async with self._lock:
                if self._inflight.get(key) is fut:
                    self._inflight.pop(key, None)


_sf = SingleFlight()


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #
def url_expiry(url: str | None) -> int:
    try:
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(url or "").query)
        return int(qs.get("expired", ["0"])[0])
    except Exception:
        return 0


def compute_session_id(content_id: str, item: dict, quality: str, episode: int) -> str:
    if quality == "1080":
        return content_id + "_1080"
    if (item or {}).get("programType") == "teleplay" and int(episode or 1) >= 2:
        return f"{content_id}_e{int(episode)}"
    return content_id


def media_probe(session: dict) -> bool:
    url = session.get("mediaUrl")
    if not url:
        return False
    try:
        h = dict(session.get("headers") or {})
        h.setdefault("User-Agent", "xuper/50200")
        h["Range"] = "bytes=0-187"
        status, data = probe(url, h, 8, 64)
        return status in (200, 206) and data[:1] == b"\x47"
    except Exception:
        return False


def valid_session(s: dict | None, probe: bool = False) -> bool:
    if not s:
        return False
    exp = s.get("expiresAt") or url_expiry(s.get("mediaUrl", ""))
    if exp and exp < time.time() + config.SESSION_REUSE_MARGIN:
        return False
    if probe and not media_probe(s):
        return False
    return True


def session_public(s: dict, reused: bool | None = None) -> dict:
    d = {k: v for k, v in s.items() if k != "segments"}
    d.pop("headers", None)
    d.pop("backups", None)  # Llevan firmas, como las cabeceras.
    d["segmentCount"] = len(s.get("segments", []))
    d["hls"] = f"/hls/{s['sessionId']}.m3u8"
    d["hlsH264"] = f"/hls_h264/{s['sessionId']}.m3u8"
    d["stream"] = f"/api/stream/{s['sessionId']}.ts"
    d["watch"] = f"/?play={s['contentId']}"
    d["expiresIn"] = max(0, int((s.get("expiresAt") or 0) - time.time()))
    if s.get("audioInfo"):
        d["audioInfo"] = s["audioInfo"]
    if s.get("audioLangs"):
        d["audioLangs"] = s["audioLangs"]
    if reused is not None:
        d["reused"] = reused
    return d


# --------------------------------------------------------------------------- #
# Resolución directa 720p (bloqueante; se ejecuta en un hilo)
# --------------------------------------------------------------------------- #
def _quality_rank(q) -> int:
    q = str(q or "").lower()
    if "4k" in q or "2160" in q:
        return 4
    if "1080" in q:
        return 3
    if "720" in q:
        return 2
    if "480" in q:
        return 1
    return 0


def _tracks_from_play(play) -> list[tuple]:
    out = []
    if not isinstance(play, dict):
        return out
    for ep in play.get("episodeList") or []:
        for tm in ep.get("totalMovieList") or []:
            for m in tm.get("movieList") or []:
                if isinstance(m, dict) and m.get("contentId"):
                    out.append((tm.get("quality") or m.get("quality"), m))
    return out


@lru_cache(maxsize=1)
def _index_cache() -> DiskCache:
    """Índices ``.idxg`` ya descargados: unos 256 MB, más de 5000 vídeos."""
    return DiskCache(config.SEGCACHE_DIR / "indexes", 256 * 1024**2)


def _saved_index(name: str) -> dict | None:
    data = _index_cache().get(name)
    try:
        return idxg_mod.parse_idxg(data) if data else None
    except Exception:  # noqa: BLE001 - dañado en disco: se vuelve a descargar
        return None


def _start_get(url, headers=None, rng=None, timeout=20, max_bytes=None, sized=False):
    h = dict(headers or {})
    h.setdefault("User-Agent", "Ranger/4.9.4-17294ac0")
    if rng:
        h["Range"] = rng
    return start_probe(url, h, timeout, max_bytes, sized)


def _other_cdns(cands: list, used: str, path: str, headers: dict) -> list:
    """Los demás CDN con el mismo archivo, cada uno con su firma. No se comprueban al abrir el título,
    que tardaría más: solo se les pide algo si el elegido se queda callado."""
    found = {}
    for _, base, authq, _ in cands:
        if base == used or base in found:
            continue
        try:
            url = transport_url(base + path)
        except MediaPolicyError:
            continue
        found[base] = {"mediaUrl": url, "headers": {**headers, "Content-Auth": authq}}
    return list(found.values())


def resolve_direct(content_id: str, item: dict, episode_index: int, session_id: str) -> dict:
    ptype = (item or {}).get("programType") or ""
    series_flag = ptype == "teleplay" or (
        str((item or {}).get("type")) == "0" and ptype != "movie"
    )
    episode_name = None
    with alongside(portal_call, "v14/getSlbInfo", dict(SLB_BEAN), 20) as slb_fut:
        if series_flag:
            data = portal_call(
                "v4/getItemData",
                {
                    "contentId": content_id,
                    "language": "es",
                    "macAddr": "",
                    "sortType": "0",
                    "type": "0",
                },
                timeout=20,
            )
            asset = (data or {}).get("assetData") or {}
            eps = asset.get("simpleProgramList") or []
            if not eps:
                raise RuntimeError("La serie no tiene episodios disponibles en el portal")
            eps = sorted(eps, key=lambda e: (e.get("seriesNumber") or 0))
            idx = max(0, min(int(episode_index or 0), len(eps) - 1))
            ep = eps[idx]
            ep_cid = ep.get("contentId")
            play = portal_call(
                "v10/startPlayVOD",
                {
                    "contentId": ep_cid,
                    "seriesContentId": content_id,
                    "startTime": 0,
                    "type": "0",
                    "columnId": 76178,
                    "authType": "",
                },
                timeout=20,
            )
            episode_name = ep.get("name")
        else:
            play = portal_call(
                "v10/startPlayVOD",
                {
                    "contentId": content_id,
                    "seriesContentId": "",
                    "startTime": 0,
                    "type": "1",
                    "columnId": 0,
                    "authType": "",
                },
                timeout=20,
            )
        tracks = _tracks_from_play(play)
        if not tracks:
            raise RuntimeError("El portal no devolvió pistas de vídeo para " + content_id)
        tracks.sort(
            key=lambda x: (
                _quality_rank(x[0]),
                1 if str(x[1].get("videoFormat", "")).lower() == "ts" else 0,
            ),
            reverse=True,
        )
        best_q, best = tracks[0]
        # Idiomas de audio que reporta el proveedor (p.ej. "spa,spa,eng"). Se expone
        # en la sesión pública para que la PWA/Roku muestren las pistas disponibles.
        audio_info = str(best.get("audioInfo") or "").strip()
        audio_langs = [x.strip().lower() for x in audio_info.split(",") if x.strip()]
        lic = ""
        for l in best.get("licenseList") or []:
            if isinstance(l, dict) and l.get("license"):
                lic = l["license"]
                break
        if not lic:
            raise RuntimeError("La pista no trae Content-License")
        media_code = best.get("contentId")
        ext = "ts" if str(best.get("videoFormat", "")).lower() == "ts" else "mp4"
        if ext != "ts":
            ext = "ts"

        slb = slb_fut.result()
    cands = []
    for cdn in (slb or {}).get("cdn_list") or []:
        if str(cdn.get("tag") or "").lower() != "vod":
            continue
        base = str(cdn.get("main_addr") or "").strip()
        if not base:
            continue
        if not base.startswith("http"):
            base = "http://" + base.strip("/")
        base = base.rstrip("/")
        for u in cdn.get("url_list") or []:
            authq = str(u.get("url") or "")
            if not authq:
                continue
            pri = 0 if ("sign_type=cfl" in authq or str(u.get("tag") or "") == "free") else 1
            cands.append((pri, base, authq, cdn.get("cdn_id")))
    cands.sort(key=lambda x: x[0])
    if not cands:
        raise RuntimeError("v14/getSlbInfo no expuso CDN VOD")

    index_name = _index_cache().filename(media_code)
    saved = _saved_index(index_name)
    last_err = None
    chosen = None
    for pri, base, authq, cdn_id in cands:
        hdrs = {
            "Content-Auth": authq,
            "Content-License": lic,
            "User-Agent": "Ranger/4.9.4-17294ac0",
            "App": "com.android.msandroid",
            "App-Version": "49920",
        }
        try:
            media_url = transport_url(f"{base}/vod/{media_code}_media.{ext}")
            idxg_url = transport_url(f"{base}/vod/{media_code}_idx.idxg")
            probe_fut = _start_get(media_url, hdrs, "bytes=0-187", 15, 256, sized=True)
            idx_fut = None if saved else _start_get(idxg_url, hdrs, None, 20, None)
            try:
                with metrics.timed("vod.probe"):
                    st, head, size = probe_fut.result()
                if not head.startswith(b"\x47"):
                    raise RuntimeError("media.ts sin sincronía MPEG-TS")
                idx = saved
                if idx is None or idx["total_size"] != size:
                    # Sin índice guardado, o el archivo ya no mide lo que decía.
                    idx_fut = idx_fut or _start_get(idxg_url, hdrs, None, 20, None)
                    with metrics.timed("vod.index"):
                        st2, idx_raw = idx_fut.result()
                    if len(idx_raw) < 0x62 or idx_raw[4:8] != b"idxg":
                        raise RuntimeError("idxg inválido")
                    idx = idxg_mod.parse_idxg(idx_raw)
                    if idx["total_size"] == size:
                        _index_cache().put(index_name, idx_raw)
            finally:
                if idx_fut:
                    idx_fut.cancel()  # Si este CDN falla, el siguiente no espera a su índice.
            segs = idxg_mod.segments_from_idxg(idx)
            if not segs:
                raise RuntimeError("idxg sin segmentos")
            now0 = int(time.time())
            exps = [x for x in (url_expiry(lic), url_expiry(authq)) if x > now0]
            chosen = {
                "mediaUrl": media_url,
                "idxgUrl": idxg_url,
                "headers": hdrs,
                "backups": _other_cdns(cands, base, f"/vod/{media_code}_media.{ext}", hdrs),
                "idx": idx,
                "segments": segs,
                "expiresAt": min(exps) if exps else (now0 + 7200),
            }
            break
        except Exception as e:  # noqa: BLE001
            last_err = e
            continue
    if not chosen:
        raise RuntimeError(
            "No se pudo abrir el CDN directo: " + (repr(last_err)[:200] if last_err else "desconocido")
        )

    now = int(time.time())
    idx = chosen["idx"]
    return {
        "sessionId": session_id,
        "contentId": content_id,
        "title": item.get("name"),
        "programType": ptype,
        "episodeName": episode_name,
        "quality": str(best_q or "720p"),
        "resolver": "direct",
        "mediaCode": media_code,
        "audioInfo": audio_info,
        "audioLangs": audio_langs,
        "videoFormat": str(best.get("videoFormat") or ""),
        "encodeFormat": str(best.get("encodeFormat") or ""),
        "mediaUrl": chosen["mediaUrl"],
        "idxgUrl": chosen["idxgUrl"],
        "headers": chosen["headers"],
        "backups": chosen["backups"],
        "filename": idx["filename"],
        "totalSize": idx["total_size"],
        "totalDurationMs": idx["total_duration_ms"],
        "segments": chosen["segments"],
        "resolvedAt": now,
        "expiresAt": chosen["expiresAt"],
    }


# --------------------------------------------------------------------------- #
# Adaptador 1080p (emulador, opcional)
# --------------------------------------------------------------------------- #
def load_emulator_engine():
    old = str(config.OLD_BACKEND_DIR)
    if old not in sys.path:
        sys.path.insert(0, old)
    spec = importlib.util.find_spec("xuper_engine")
    if spec is None:
        raise RuntimeError(
            "xuper_engine no disponible (adaptador 1080p requiere el backend viejo y ADB)"
        )
    return importlib.import_module("xuper_engine")


def resolve_emulator(content_id: str, item: dict, session_id: str) -> dict:
    eng = load_emulator_engine()
    ptype = item.get("programType")
    extra_type = str(
        item.get("type") if item.get("type") not in (None, "") else ("0" if ptype == "teleplay" else "1")
    )
    entrance = "masnew_series01" if ptype == "teleplay" else "masnew_movies01"
    res = eng.resolve_content(
        content_id, extra_type=extra_type, extra_play_type="1", entrance=entrance
    )
    now = int(time.time())
    return {
        "sessionId": session_id,
        "contentId": content_id,
        "title": item.get("name"),
        "programType": ptype,
        "quality": "1080p",
        "resolver": "emulator",
        "mediaCode": res["mediaCode"],
        "mediaUrl": res["mediaUrl"],
        "idxgUrl": res["idxgUrl"],
        "filename": res["filename"],
        "totalSize": res["totalSize"],
        "totalDurationMs": res["totalDurationMs"],
        "segments": res["segments"],
        "resolvedAt": now,
        "expiresAt": url_expiry(res["mediaUrl"]) or (now + 3600),
        "resumeDialogDismissed": res.get("resumeDialogDismissed", False),
    }


# --------------------------------------------------------------------------- #
# Orquestación async
# --------------------------------------------------------------------------- #
class ResolveError(Exception):
    def __init__(self, message: str, status: int = 500):
        super().__init__(message)
        self.status = status


class NotFoundError(ResolveError):
    def __init__(self, message: str = "contentId no encontrado"):
        super().__init__(message, 404)


class Resolver:
    def __init__(self, store: SessionStore) -> None:
        self.store = store

    async def resolve_and_store(
        self,
        content_id: str,
        quality: str = "720",
        force: bool = False,
        episode: int = 1,
    ) -> tuple[dict, bool]:
        quality = "1080" if str(quality).lower() in ("1080", "1080p", "emulator", "app", "full") else "720"
        try:
            episode = max(1, int(episode))
        except (TypeError, ValueError):
            episode = 1

        item = get_catalog().get_item(content_id)
        if item is None:
            raise NotFoundError()
        session_id = compute_session_id(content_id, item, quality, episode)

        # camino rápido: reutilizar sesión vigente.
        cur = self.store.get(session_id)
        if cur and not force and valid_session(cur, probe=False):
            if time.time() - cur.get("resolvedAt", 0) < config.SESSION_PROBE_AGE:
                return cur, True
            if await asyncio.to_thread(valid_session, cur, True):
                return cur, True

        key = (content_id, quality, episode)
        return await _sf.do(
            key, lambda: self._resolve_locked(content_id, item, quality, episode, session_id, force)
        )

    async def _resolve_locked(
        self,
        content_id: str,
        item: dict,
        quality: str,
        episode: int,
        session_id: str,
        force: bool = False,
    ) -> tuple[dict, bool]:
        # Re-verificar dentro del single-flight (otro hilo pudo resolver antes).
        # Con force se ignora la sesión en caché y se vuelve a resolver.
        if not force:
            cur = self.store.get(session_id)
            if cur and valid_session(cur, probe=False):
                return cur, True

        metrics.incr("resolve.requests")
        t0 = time.time()
        sem = get_semaphore()
        async with sem:
            try:
                if quality == "720":
                    episode_index = episode - 1
                    sess = await asyncio.to_thread(
                        resolve_direct, content_id, item, episode_index, session_id
                    )
                else:
                    sess = await asyncio.to_thread(
                        resolve_emulator, content_id, item, session_id
                    )
            except ResolveError:
                raise
            except Exception as e:  # noqa: BLE001
                metrics.incr("resolve.errors")
                print(f"[resolve] ERROR {content_id} quality={quality}: {e}", flush=True)
                if quality == "720":
                    raise ResolveError(
                        str(e) + " (para 1080p con emulador usa ?quality=1080)"
                    ) from e
                raise ResolveError(str(e)) from e
        metrics.record_latency("resolve", (time.time() - t0) * 1000)
        self.store.put(sess)
        metrics.incr("resolve.ok")
        return sess, False
