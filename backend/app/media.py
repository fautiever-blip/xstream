"""Proxy CDN asíncrono (aiohttp): sesión persistente, streaming por chunks y
Range/206 correctos con corte si el cliente se desconecta.
"""
from __future__ import annotations

import aiohttp

DEFAULT_UA = "xuper/50200"


class MediaClient:
    def __init__(self) -> None:
        self._session: aiohttp.ClientSession | None = None
        self._closed = False

    async def _get(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=120, connect=20, sock_connect=20, sock_read=120)
            self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    def _headers(self, headers: dict | None, extra: dict | None = None) -> dict:
        h = dict(headers or {})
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
    ) -> bytes:
        """Descarga un rango exacto de bytes del CDN (para transcodificar)."""
        h = self._headers(headers, {"Range": f"bytes={start}-{end}"})
        s = await self._get()
        t = aiohttp.ClientTimeout(total=timeout)
        async with s.get(url, headers=h, timeout=t) as resp:
            if resp.status not in (200, 206):
                raise RuntimeError(f"CDN status {resp.status}")
            data = await resp.read()
        return data

    async def open_stream(
        self, url: str, headers: dict | None, range_header: str | None = None
    ) -> aiohttp.ClientResponse:
        """Abre un stream del CDN; el llamador itera ``resp.content``."""
        h = self._headers(headers)
        if range_header:
            h["Range"] = range_header
        s = await self._get()
        return await s.get(url, headers=h)

    async def close(self) -> None:
        self._closed = True
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None
