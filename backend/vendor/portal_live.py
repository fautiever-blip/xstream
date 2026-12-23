"""Helpers del protocolo de TV en vivo (Magis/Xuper PortalCore + CDN Ranger).

Flujo verificado (mismo que kino-plugin-xuper / XUPER-HYDRA):
  1. ``v4/startPlayLive``  -> ``liveAddressList`` con ``playCode`` + ``license``.
  2. ``v14/getSlbInfo``    -> ``cdn_list`` con ``tag="live"`` y ``url_list`` con
     ``sign_type=cfl`` (los ``sign_type=cs`` rechazan clientes externos).
  3. ``GET http://<main_addr>/live/<playCode>.m3u8`` con:
     - ``Content-Auth: <authBase>&sign2_method=sign_o3&instance=0&start_moment=<ms>&sign2=<md5(...) >``
     - ``Content-License: <license>``
     - ``User-Agent: Ranger/4.9.4-17294ac0``, ``App``, ``App-Version``, ``X-Buffer: 0``.
  4. El CDN responde una playlist HLS con segmentos TS en otro host.

La firma ``sign_o3`` es MD5 de ``token=...&sign2_method=sign_o3&instance=0&start_moment=<ms>``
concatenado con un SALT fijo de 21 bytes (para mensajes < 512 MB coincide con
el padding estándar de MD5).
"""
from __future__ import annotations

import hashlib
import re

LIVE_UA = "Ranger/4.9.4-17294ac0"
LIVE_APP = "com.android.msandroid"
LIVE_APP_VERSION = "49902"

_SIGN_SALT = bytes(
    [115, 97, 108, 116, 51, 51, 51, 51, 61, 52, 152, 13, 10, 21, 50, 201, 195, 130, 23, 8, 192]
)


def sign_o3(token: str, start_moment_ms: int) -> str:
    head = f"token={token}&sign2_method=sign_o3&instance=0&start_moment={start_moment_ms}".encode(
        "utf-8"
    )
    return hashlib.md5(head + _SIGN_SALT).hexdigest()


def token_of(url: str | None) -> str:
    m = re.search(r"token=([0-9A-Fa-f]{32})", str(url or ""))
    return m.group(1) if m else ""


def expired_of(s: str | None) -> int:
    m = re.search(r"expired=(\d+)", str(s or ""))
    return int(m.group(1)) if m else 0


def bare_host(main_addr: str | None) -> str:
    s = str(main_addr or "").strip()
    for p in ("https://", "http://"):
        if s.startswith(p):
            s = s[len(p):]
            break
    i = s.find("/")
    return (s[:i] if i >= 0 else s).strip()


def live_signal(play: dict) -> dict | None:
    """Primera entrada de ``liveAddressList`` con license (playCode + license)."""
    for a in (play or {}).get("liveAddressList") or []:
        if isinstance(a, dict) and a.get("license"):
            return a
    return None


def live_cdns(slb: dict) -> list[tuple[str, str]]:
    """CDNs de directo con firma cfl: [(host, authBase)]. Fallback: cualquier
    ``url_list`` con ``token=`` si el portal no publica ninguno cfl."""
    out: list[tuple[str, str]] = []
    fallback: list[tuple[str, str]] = []
    for cdn in (slb or {}).get("cdn_list") or []:
        if str(cdn.get("tag")) != "live":
            continue
        for u in cdn.get("url_list") or []:
            if not isinstance(u, dict):
                continue
            auth = str(u.get("url") or "")
            host = bare_host(cdn.get("main_addr"))
            if not auth or not host:
                continue
            if "sign_type=cfl" in auth or str(u.get("sign_type")) == "cfl":
                out.append((host, auth))
            elif "token=" in auth:
                fallback.append((host, auth))
    return out if out else fallback


def live_headers(auth_base: str, license_: str, now_ms: int | None = None) -> tuple[dict, int]:
    """Cabeceras firmadas para la playlist/segmentos del directo.

    Devuelve (headers, now_ms) para que el llamador conserve el ``start_moment``
    usado en la firma si quiere reconstruirla."""
    import time

    now_ms = int(now_ms if now_ms is not None else time.time() * 1000)
    token = token_of(auth_base)
    if not token:
        raise RuntimeError("Content-Auth del CDN live sin token")
    return {
        "Content-Auth": (
            f"{auth_base}&sign2_method=sign_o3&instance=0&start_moment={now_ms}"
            f"&sign2={sign_o3(token, now_ms)}"
        ),
        "Content-License": license_,
        "User-Agent": LIVE_UA,
        "App": LIVE_APP,
        "App-Version": LIVE_APP_VERSION,
        "X-Buffer": "0",
    }, now_ms
