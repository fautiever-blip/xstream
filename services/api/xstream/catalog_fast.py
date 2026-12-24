"""Lectura de ``catalog.db`` sin ordenar, filtrar ni recorrer tablas en cada petición.

``scripts/optimize_catalog.py`` deja hechas las tablas en el refresco diario. Al abrir se
cargan los listados y el texto de búsqueda (unos 20 MB); la ficha en JSON se lee de SQLite
por id y solo para la página pedida.

Este archivo es idéntico en ``/opt/xstream/app`` y en la API de la plataforma.
"""
from __future__ import annotations

import sqlite3
from array import array
from functools import lru_cache
from itertools import compress, islice

VERSION = "1"  # debe coincidir con optimize_catalog.VERSION
SIMILAR = 24   # parecidos guardados por ficha, como en optimize_catalog
_NONE = array("i")
_ZERO_ONE = bytes.maketrans(b"01", b"\0\1")
_SPARSE = 1500  # como en optimize_catalog: listas hasta aquí, mapas de bits a partir de aquí


def _ids(blob: bytes) -> array:
    out = array("i")
    out.frombytes(blob)
    return out


class FastCatalog:
    """Comparte la conexión y el cerrojo del ``Catalog`` que lo abre."""

    def __init__(self, conn: sqlite3.Connection, lock):
        self._conn, self._lock = conn, lock
        self._lists = {(g, t, s): _ids(b) for g, t, s, b in conn.execute("SELECT genre, type, sort, ids FROM listing")}
        self._member = {(g, t): int.from_bytes(b, "little")
                        for g, t, b in conn.execute("SELECT genre, type, bits FROM member")}
        self._text = ["", *(r[0] or "" for r in conn.execute("SELECT search_text FROM titles ORDER BY id"))]
        self._size = len(self._text) // 8 + 1
        self._count = dict(conn.execute("SELECT g, n FROM gram").fetchall())
        self._rank = {}
        for sort in ("recent", "score", "name"):
            rank = self._rank[sort] = array("i", bytes(4 * len(self._text)))
            for position, i in enumerate(self._lists["*", "all", sort]):
                rank[i] = position
        self._hidden_bits = lru_cache(maxsize=64)(self._find_hidden)
        self._visible = lru_cache(maxsize=256)(self._without_hidden)

    # -- páginas ----------------------------------------------------------- #
    def search(self, q="", typ="all", sort="recent", limit=24, offset=0,
               genre=None, actor=None, hidden=frozenset()) -> tuple[list[bytes], int]:
        """Fichas en JSON de la página pedida y total. ``q`` llega ya normalizada."""
        sort = sort if sort in self._rank else "name"
        if q or actor:
            ids, total = self._find(q, typ, sort, limit, offset, genre, actor, hidden)
        elif genre == "*":
            return [], 0
        else:
            key = (genre or "", typ, sort)
            order = self._visible(key, hidden) if hidden else self._lists.get(key, _NONE)
            ids, total = order[offset:offset + limit], len(order)
        return self.items(ids), total

    def items(self, ids) -> list[bytes]:
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        with self._lock:
            found = dict(self._conn.execute(
                f"SELECT id, CAST(item_json AS BLOB) FROM titles WHERE id IN ({marks})", list(ids)).fetchall())
        return [found[i] for i in ids]

    def _find_hidden(self, hidden: frozenset) -> int:
        marks = ",".join("?" * len(hidden))
        with self._lock:
            return sum(1 << r[0] for r in self._conn.execute(
                f"SELECT id FROM titles WHERE contentId IN ({marks})", list(hidden)))

    def _without_hidden(self, key: tuple, hidden: frozenset) -> array:
        out = self._hidden_bits(hidden).to_bytes(self._size, "little")
        return array("i", [i for i in self._lists.get(key, _NONE) if not out[i >> 3] >> (i & 7) & 1])

    # -- texto y actores --------------------------------------------------- #
    def _gram(self, g: str):
        """Ids que contienen ``g``: ``array`` si son pocos, mapa de bits (``int``) si son muchos."""
        with self._lock:
            blob = self._conn.execute("SELECT ids FROM gram WHERE g=?", (g,)).fetchone()[0]
        return int.from_bytes(blob, "little") if self._count[g] > _SPARSE else _ids(blob)

    def _flags(self, bits: int) -> bytes:
        """Un byte 0/1 por id: permite recorrer listados enteros sin bucles de Python."""
        return format(bits, "b").encode().translate(_ZERO_ONE)[::-1].ljust(len(self._text), b"\0")

    def _matches(self, q: str):
        """Ids cuyo texto contiene ``q`` (3+ letras), como en ``_gram``."""
        count = self._count
        if q in count:
            return self._gram(q)
        # Si todos los trozos de un tamaño son muy comunes, los de una letra más están guardados.
        for size in range(3, len(q)):
            n, g = min((count.get(g, 0), g) for g in {q[k:k + size] for k in range(len(q) - size + 1)})
            if n == 0:
                break
            if n <= _SPARSE:
                text = self._text
                return [i for i in self._gram(g) if q in text[i]]
        return _NONE

    def _starting(self, q: str, typ: str, sort: str) -> array:
        """Ids cuyo nombre o alias empieza por ``q`` (1-2 letras), ya en el orden pedido."""
        with self._lock:
            row = self._conn.execute("SELECT ids FROM prefix WHERE p=? AND type=? AND sort=?", (q, typ, sort)).fetchone()
        return _ids(row[0]) if row else _NONE

    def actor_ids(self, actor: str) -> list[int]:
        with self._lock:
            return [r[0] for r in self._conn.execute("SELECT title_id FROM title_actor WHERE actor=?", (actor,))]

    def _find(self, q, typ, sort, limit, offset, genre, actor, hidden):
        end = offset + limit
        allowed = self._member.get((genre or "", typ), 0)
        if hidden:
            allowed &= ~self._hidden_bits(hidden)
        hits = self.actor_ids(actor) if actor else None
        ordered = 0 < len(q) < 3
        if q:
            found = self._starting(q, typ, sort) if ordered else self._matches(q)
            if hits is None:
                hits = found
            elif isinstance(found, int):
                allowed &= found
            else:
                only = set(hits)
                hits = [i for i in found if i in only]
        order = self._lists.get((genre or "*", typ, sort), _NONE)
        if isinstance(hits, int):
            hits &= allowed
            flags = self._flags(hits)
            return list(islice(compress(order, map(flags.__getitem__, order)), offset, end)), hits.bit_count()
        if genre or hidden or actor or not ordered:
            bits = allowed.to_bytes(self._size, "little")
            hits = [i for i in hits if bits[i >> 3] >> (i & 7) & 1]
        if not ordered:
            hits.sort(key=self._rank[sort].__getitem__)
        return hits[offset:end], len(hits)

    # -- facetas y similares ------------------------------------------------ #
    def genres(self) -> list[dict]:
        found = [(-len(ids), g) for (g, t, s), ids in self._lists.items() if t == "all" and s == "recent" and g not in ("", "*")]
        return [{"name": g, "count": -n} for n, g in sorted(found)]

    def actors(self, limit: int) -> list[dict]:
        with self._lock:
            return [{"name": n, "count": c} for n, c in self._conn.execute(
                "SELECT name, n FROM actor ORDER BY pos LIMIT ?", (max(0, limit),))]

    def similar(self, content_id: str, limit: int) -> list[bytes]:
        """Hasta ``SIMILAR`` parecidos; vacío si la ficha es posterior al último refresco."""
        with self._lock:
            row = self._conn.execute("SELECT ids FROM similar WHERE contentId=?", (content_id,)).fetchone()
        return self.items(_ids(row[0])[:max(0, limit)]) if row else []


def open_fast(conn: sqlite3.Connection, lock) -> FastCatalog | None:
    """``None`` si la base aún no está optimizada: el ``Catalog`` usa entonces sus consultas."""
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta WHERE key IN ('fast', 'version')").fetchall())
        if meta.get("fast") == f"{VERSION}:{meta.get('version', '')}":
            return FastCatalog(conn, lock)
    except (sqlite3.DatabaseError, KeyError):
        pass
    print("[catalog] AVISO: catalog.db sin optimizar; ejecuta scripts/optimize_catalog.py", flush=True)
    return None
