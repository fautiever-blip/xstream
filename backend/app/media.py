"""Proxy CDN asíncrono (aiohttp): sesión persistente, streaming por chunks y
Range/206 correctos con corte si el cliente se desconecta.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import re
import socket
import threading
from collections.abc import Sequence
from concurrent.futures import Future
from urllib.parse import urlsplit, urlunsplit

import aiohttp
from yarl import URL


class MediaPolicyError(ValueError):
    """The supplied location or upstream response violates the CDN policy."""


def check_url(url: str):
    if (
        not isinstance(url, str)
        or len(url) > 8192
        or re.search(r"[\x00-\x20\x7f\\]", url)
    ):
        raise MediaPolicyError("URL de medios no válida")
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        port = parts.port
    except ValueError as exc:
        raise MediaPolicyError("Origen de medios no válido") from exc
    domains = [
        d.strip().lower()
        for d in os.getenv("XSTREAM_CDN_DOMAINS", "").split(",")
        if d.strip()
    ]
    if (
        parts.scheme not in ("http", "https")
        or parts.username is not None
        or parts.fragment
        or not re.fullmatch(r"[a-z0-9.-]+", host)
        or host.endswith(".")
        or port not in (None, 443 if parts.scheme == "https" else 80)
        or not parts.path.startswith(("/live/", "/vod/"))
        or not re.fullmatch(r"/[a-zA-Z0-9._/-]+", parts.path)
        or any(p in ("", ".", "..") for p in parts.path.split("/")[1:])
        or (domains and not any(host == d or host.endswith("." + d) for d in domains))
    ):
        raise MediaPolicyError("Origen de medios no permitido")
    return parts


def transport_url(url: str) -> str:
    parts = check_url(url)
    if parts.scheme == "https":
        return url
    setting = "XSTREAM_HTTP_LIVE_HOSTS" if parts.path.startswith("/live/") else "XSTREAM_HTTP_VOD_HOSTS"
    exceptions = {host.strip().lower() for host in os.getenv(setting, "").split(",") if host.strip()}
    if parts.hostname in exceptions:
        return url
    # Preserve signed query bytes and never retry over plaintext after TLS failure.
    return urlunsplit(("https", parts.hostname, parts.path, parts.query, ""))


def public_socket(addr_info):
    # Check the selected numeric destination, not a separate DNS lookup.
    family, kind, proto, _, address = addr_info
    ip = ipaddress.ip_address(address[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        raise OSError("Dirección de red no permitida")
    return socket.socket(family, kind, proto)


def validate_response(resp):
    coding = resp.headers.getall("Content-Encoding", [])
    if 300 <= resp.status < 400 or any(s.strip().lower() != "identity" for s in coding):
        resp.close()
        raise MediaPolicyError("Redirección o codificación inesperada del CDN")
    return resp


async def read_bounded(resp, limit, alive=lambda: None):
    data = bytearray()
    async for chunk in resp.content.iter_chunked(65536):
        alive()
        if len(data) + len(chunk) > limit:
            raise MediaPolicyError("Respuesta de medios demasiado grande")
        data.extend(chunk)
    return bytes(data)


# Cliente del servidor, su bucle y el hilo que lo corre. El resolver trabaja en otros hilos, pero
# sus sondas pasan por aquí: un cliente por sonda repetía DNS, TCP y TLS en cada una.
_server: tuple[MediaClient, asyncio.AbstractEventLoop, int] | None = None


def serve_probes(client: MediaClient) -> None:
    """Las sondas usarán las conexiones de ``client``. Se llama al arrancar, desde su bucle."""
    global _server
    _server = client, asyncio.get_running_loop(), threading.get_ident()


def start_probe(url, headers, timeout, max_bytes=None, sized=False) -> Future:
    """Lanza una sonda desde un hilo del resolver, sin esperarla. Con ``sized`` devuelve también
    el tamaño del archivo entero."""
    if _server is None:
        raise RuntimeError("Las sondas necesitan el servidor en marcha")
    client, loop, thread = _server
    if threading.get_ident() == thread:
        raise RuntimeError("Esperar una sonda en el bucle del servidor lo bloquearía")
    call = client.sample if sized else client.probe
    return asyncio.run_coroutine_threadsafe(call(url, headers, timeout, max_bytes), loop)


def probe(url, headers, timeout, max_bytes=None):
    """Sync resolver workers use the same connection policy as streaming."""
    return start_probe(url, headers, timeout, max_bytes).result()


DEFAULT_UA = "xuper/50200"
# El CDN tarda 14 ms en contestar, pero un 1 % de las veces más de 4 s sin que haya ningún fallo. Por
# eso una descarga callada no se corta: se lanza otra igual y vale la primera que termine. Los CDN del
# proveedor tropiezan en momentos distintos, así que cada una se pide a uno diferente si lo hay.
SILENCE = 2.0
MAX_TRIES = 4
# Con las 100 de aiohttp, las descargas calladas de 34 películas no dejaban sitio para pedir al otro CDN.
MAX_CONNECTIONS = 500


class MediaClient:
    def __init__(self) -> None:
        self._session: aiohttp.ClientSession | None = None
        self._closed = False

    async def _get(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(
                total=120, connect=20, sock_connect=20, sock_read=120
            )
            self._session = aiohttp.ClientSession(
                timeout=timeout,
                auto_decompress=False,
                trust_env=False,
                connector=aiohttp.TCPConnector(limit=MAX_CONNECTIONS, socket_factory=public_socket),
                cookie_jar=aiohttp.DummyCookieJar(),
            )
        return self._session

    def _headers(self, headers: dict | None, extra: dict | None = None) -> dict:
        h = {
            k: v
            for k, v in (headers or {}).items()
            if k.lower()
            not in {"accept-encoding", "host", "proxy-authorization", "cookie"}
        }
        h["Accept-Encoding"] = "identity"
        h.setdefault("User-Agent", DEFAULT_UA)
        if extra:
            h.update(extra)
        return h

    async def fetch_range(
        self,
        url: str,
        headers: dict | None,
        start: int,
        end: int,
        timeout: float = 30.0,
        backups: Sequence[dict] = (),
    ) -> bytes:
        """Descarga un rango exacto de bytes del CDN (para transcodificar). ``backups`` son otros CDN
        con el mismo archivo, cada uno con su ``mediaUrl`` y sus ``headers``."""
        sources = [(url, headers), *((b["mediaUrl"], b["headers"]) for b in backups)]
        loop = asyncio.get_running_loop()
        began = beat = loop.time()

        def alive():
            nonlocal beat
            beat = loop.time()

        pending, tries, winner = set(), 0, "nadie"
        try:
            async with asyncio.timeout(timeout):
                while True:
                    if tries < MAX_TRIES and (not pending or loop.time() - beat >= SILENCE):
                        source = sources[tries % len(sources)]
                        pending.add(asyncio.create_task(
                            self._range(*source, start, end, alive), name=urlsplit(source[0]).hostname))
                        tries += 1
                        alive()
                    wait = max(0.0, beat + SILENCE - loop.time()) if tries < MAX_TRIES else None
                    done, pending = await asyncio.wait(
                        pending, timeout=wait, return_when=asyncio.FIRST_COMPLETED
                    )
                    failed = None
                    for task in done:
                        failed = task.exception()
                        if failed is None:
                            winner = task.get_name()
                            return task.result()
                    # El fallo de una no descarta a las demás, ni a los CDN sin probar.
                    if failed is not None and not pending and tries >= len(sources):
                        raise failed
        finally:
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            if tries > 1:
                host = urlsplit(url).hostname
                print(f"[cdn] {host} callado: {tries} descargas, {loop.time() - began:.1f} s, "
                      f"sirve {winner}", flush=True)

    async def _range(self, url, headers, start, end, alive) -> bytes:
        h = self._headers(headers, {"Range": f"bytes={start}-{end}"})
        s = await self._get()
        async with s.get(
            URL(transport_url(url), encoded=True), headers=h, allow_redirects=False
        ) as resp:
            alive()
            validate_response(resp)
            if resp.status not in (200, 206):
                raise RuntimeError(f"CDN status {resp.status}")
            return await read_bounded(resp, end - start + 1, alive)

    async def open_stream(
        self, url: str, headers: dict | None, range_header: str | None = None
    ) -> aiohttp.ClientResponse:
        """Abre un stream del CDN; el llamador itera ``resp.content``."""
        h = self._headers(headers)
        if range_header:
            h["Range"] = range_header
        s = await self._get()
        url = transport_url(url)
        return validate_response(
            await s.get(URL(url, encoded=True), headers=h, allow_redirects=False)
        )

    async def probe(
        self, url: str, headers: dict | None, timeout: float, max_bytes: int | None = None
    ) -> tuple[int, bytes]:
        """Estado y cuerpo, entero o hasta ``max_bytes``; vacío si el CDN responde con error."""
        return (await self.sample(url, headers, timeout, max_bytes))[:2]

    async def sample(
        self, url: str, headers: dict | None, timeout: float, max_bytes: int | None = None
    ) -> tuple[int, bytes, int | None]:
        """Como ``probe``, más el tamaño del archivo si el CDN lo dice al servir un rango."""
        async with asyncio.timeout(timeout):
            resp = await self.open_stream(url, headers)
            async with resp:
                if resp.status not in (200, 206):
                    return resp.status, b"", None
                size = resp.headers.get("Content-Range", "").rpartition("/")[2]
                total = int(size) if size.isdecimal() else None
                if max_bytes is not None:
                    data = bytearray()
                    async for chunk in resp.content.iter_chunked(max_bytes):
                        data.extend(chunk[: max_bytes - len(data)])
                        if len(data) >= max_bytes:
                            break
                    return resp.status, bytes(data), total
                return resp.status, await read_bounded(resp, 16 * 1024 * 1024), total

    async def close(self) -> None:
        self._closed = True
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None
