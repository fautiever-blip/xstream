"""Resolución de TV en vivo (Magis/Xuper) + proxy HLS local.

Flujo verificado sin emulador y sin cuenta (semillas anónimas; VIP opcional):
``v4/startPlayLive`` -> señal (playCode+license) -> ``v14/getSlbInfo`` -> CDN
``tag=live`` con firma cfl -> playlist ``/live/<playCode>.m3u8`` firmada con
``sign_o3`` -> proxy HLS local que reescribe los segmentos (el CDN rota de host).

La sesión queda en ``SessionStore`` con ``sessionId = live_<channelCode>``.
"""
from __future__ import annotations

import asyncio
import time
import urllib.parse
import urllib.request

from . import config
from .resolver import SingleFlight, portal_call, url_expiry
from vendor import portal_live

LIVE_SESSION_PREFIX = "live_"


def _http_get(url, headers=None, rng=None, timeout=20, max_bytes=None):
    h = dict(headers or {})
    h.setdefault("User-Agent", portal_live.LIVE_UA)
    if rng:
        h["Range"] = rng
    req = urllib.request.Request(url, headers=h)
    r = urllib.request.urlopen(req, timeout=timeout)
    data = r.read() if max_bytes is None else r.read(max_bytes)
    try:
        r.close()
    except Exception:
        pass
    return getattr(r, "status", 200), data


def resolve_live(channel_code: str, title: str | None = None) -> dict:
    """Resuelve un canal en vivo y devuelve la sesión (playlist HLS directa)."""
    code = str(channel_code or "").strip()
    if not code:
        raise RuntimeError("channelCode vacío")

    # 1) Señal actual del canal: playCode + license (rotación de semillas).
    play = portal_call(
        "v4/startPlayLive",
        {"channelCode": code, "columnId": 0, "type": "1"},
        timeout=20,
    )
    signal = portal_live.live_signal(play)
    if not signal:
        raise RuntimeError(f"startPlayLive no devolvió señal para {code}")
    play_code = signal.get("playCode") or code
    license_ = signal["license"]

    # 2) CDNs de directo (firma cfl; fallback a cualquier url_list con token).
    slb = portal_call(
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
        timeout=20,
    )
    cdns = portal_live.live_cdns(slb)
    if not cdns:
        raise RuntimeError(f"getSlbInfo no expuso CDN live cfl para {code}")

    # 3) Firmar y abrir la playlist (reintento: el CDN propaga la señal con
    #    un par de segundos de retraso en ocasiones).
    last = None
    for host, auth_base in cdns:
        url = f"http://{host}/live/{play_code}.m3u8"
        try:
            headers, now_ms = portal_live.live_headers(auth_base, license_)
        except RuntimeError as e:
            last = e
            continue
        for attempt in range(2):
            try:
                st, body = _http_get(url, headers, timeout=12, max_bytes=4096)
            except Exception as e:  # noqa: BLE001
                last = e
                break
            if st == 200 and body.startswith(b"#EXTM3U"):
                now = int(time.time())
                expires = url_expiry(license_) or portal_live.expired_of(auth_base)
                return {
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
    d = {k: v for k, v in s.items() if k not in ("headers", "authBase", "license")}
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


async def resolve_and_store_live(
    store,
    channel_code: str,
    title: str | None = None,
    force: bool = False,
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
        store.put(sess)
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
def rewrite_live_playlist(body: bytes, sid: str, base_url: str) -> bytes:
    text = body.decode("utf-8", "replace")
    lines = []
    for line in text.splitlines():
        ls = line.rstrip("\r")
        if ls and not ls.startswith("#") and not ls.startswith("/live_proxy/"):
            seg = ls.strip()
            if seg.startswith("http"):
                enc = urllib.parse.quote(seg, safe="")
            else:
                enc = urllib.parse.quote(base_url + "/" + seg, safe="")
            lines.append(f"/live_proxy/{sid}/{enc}")
        else:
            lines.append(ls)
    return ("\n".join(lines) + "\n").encode("utf-8")
