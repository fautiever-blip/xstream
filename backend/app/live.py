"""Catálogo de canales en vivo (1.036) precomprimido en memoria.

Carga ``live_channels.json`` una vez, normaliza la búsqueda y precomprime el
cuerpo completo (gzip + brotli) para servirlo sin trabajo por petición.
"""
from __future__ import annotations

import gzip
import json
import threading

try:
    import brotli
except Exception:  # pragma: no cover
    brotli = None

from . import config
from .catalog import normalize

_FIELDS = ("name", "alias", "channelCode", "tags")


class LiveStore:
    def __init__(self, path) -> None:
        self.channels: list[dict] = []
        self._by_code: dict[str, dict] | None = None
        self._lock = threading.Lock()
        self._compressed: dict[str, bytes] = {}
        if path.exists():
            with open(path, encoding="utf-8") as f:
                self.channels = json.load(f)
        self._precompress()

    def _precompress(self) -> None:
        body = self._body_bytes()
        self._compressed["gzip"] = gzip.compress(body, 6)
        self._compressed["br"] = (
            brotli.compress(body, quality=5) if brotli else None
        )

    def _body_bytes(self) -> bytes:
        payload = json.dumps(
            {"total": len(self.channels), "items": self.channels},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return payload.encode("utf-8")

    @property
    def total(self) -> int:
        return len(self.channels)

    def get(self, channel_code: str) -> dict | None:
        """Ficha de un canal por channelCode (índice en memoria, una vez)."""
        code = str(channel_code or "")
        if not code:
            return None
        if self._by_code is None:
            self._by_code = {}
            for c in self.channels:
                k = c.get("channelCode")
                if k:
                    self._by_code[k] = c
        return self._by_code.get(code)

    def filter(self, q: str, limit: int = 5000, offset: int = 0):
        """Búsqueda en memoria (paridad con el endpoint viejo)."""
        q = normalize(q)
        if not q:
            items = self.channels
        else:
            items = [c for c in self.channels if q in self._haystack(c)]
        total = len(items)
        return items[offset : offset + limit], total

    def _haystack(self, c: dict) -> str:
        return normalize(" ".join(str(c.get(k) or "") for k in _FIELDS))

    def compressed(self, encoding: str) -> bytes | None:
        if encoding == "gzip":
            return self._compressed.get("gzip")
        if encoding == "br":
            return self._compressed.get("br") or self._compressed.get("gzip")
        return None

    def full_body(self) -> bytes:
        return self._body_bytes()


_live: LiveStore | None = None
_live_lock = threading.Lock()


def get_live() -> LiveStore:
    global _live
    with _live_lock:
        if _live is None:
            _live = LiveStore(config.LIVE_JSON)
        return _live
