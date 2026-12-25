"""Catálogo SQLite de solo lectura con FTS5 (trigram) e índices.

El archivo ``catalog.db`` lo construye ``scripts/build_catalog.py`` a partir del
``catalogo_completo.db`` del backend viejo, y ``scripts/optimize_catalog.py`` le deja hechas
las tablas de lectura rápida en cada refresco: con ellas responde ``catalog_fast.py``. Las
consultas de este módulo son la alternativa para una base sin optimizar:

- Búsquedas de 1–2 caracteres: prefijo por índice sobre ``name_norm``/``alias_norm``.
- Búsquedas de 3+ caracteres: ``titles_fts MATCH`` (FTS5 trigram) sobre el texto
  normalizado en Python (minúsculas, sin acentos).

La tabla FTS lleva los campos de ordenación como columnas ``UNINDEXED`` para no
tener que hacer JOIN con ``titles`` (que disparaba full scans). El orden y el
recuento se resuelven en Python sobre el conjunto de candidatos; ``item_json`` se
sirve pre-serializado solo para la página solicitada.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import unicodedata
from pathlib import Path

from . import config
from .catalog_fast import open_fast


def normalize(s: str | None) -> str:
    """Minúsculas + sin acentos + espacios colapsados (paridad con la PWA)."""
    if not s:
        return ""
    s = s.lower()
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(s.split())


def _fts_query(q: str) -> str:
    # Trigram: la consulta va entre comillas; se escapan las comillas internas.
    return '"' + q.replace('"', '""') + '"'


def _num(v, default: float) -> float:
    if v is None or v == "":
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _sort_key(sort: str):
    if sort == "score":
        return lambda c: (-_num(c.get("score_num"), float("-inf")), c.get("name_norm") or "")
    if sort == "recent":
        return lambda c: (-_num(c.get("updated_num"), 0.0), c.get("name_norm") or "")
    return lambda c: c.get("name_norm") or ""


def _dumps(item: dict) -> bytes:
    return json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode()


class Catalog:
    def __init__(self, db_path: Path | str):
        self.path = str(db_path)
        self._conn = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True,
                                     check_same_thread=False, timeout=5)
        self._conn.row_factory = sqlite3.Row
        try:
            self._conn.execute("PRAGMA query_only=ON")
            # name_norm/alias_norm ya están normalizados (minúsculas), así que el
            # LIKE debe ser case-sensitive para poder usar los índices de prefijo.
            self._conn.execute("PRAGMA case_sensitive_like=ON")
            # La base cabe entera: se mapea en la memoria que comparten los dos servicios.
            self._conn.execute("PRAGMA mmap_size=268435456")
            self._conn.execute("PRAGMA cache_size=-32000")
        except sqlite3.DatabaseError:
            pass
        self._lock = threading.RLock()
        try:
            self._conn.execute("SELECT 1 FROM titles LIMIT 1")
        except sqlite3.DatabaseError as e:
            self._conn.close()
            raise RuntimeError(
                "catalog.db no construido; ejecuta 'python scripts/build_catalog.py'"
            ) from e
        self._version = self._load_version()
        self._stats = self._compute_stats()
        self._genres: list[dict] | None = None
        # Índice en memoria: contentId -> (set(géneros), set(actores)).
        self._index: dict | None = None
        self._actor_to_ids: dict | None = None
        self.fast = open_fast(self._conn, self._lock)

    # -- infra ------------------------------------------------------------ #
    def _load_version(self) -> str:
        try:
            row = self._conn.execute(
                "SELECT value FROM meta WHERE key='version'"
            ).fetchone()
            return row["value"] if row else "0"
        except sqlite3.DatabaseError:
            return "0"

    def _compute_stats(self) -> dict:
        try:
            total = self._conn.execute("SELECT COUNT(*) FROM titles").fetchone()[0]
            by = dict(
                self._conn.execute(
                    "SELECT programType, COUNT(*) FROM titles GROUP BY programType"
                ).fetchall()
            )
            return {"total": total, "byType": by}
        except sqlite3.DatabaseError:
            return {"total": 0, "byType": {}}

    @property
    def version(self) -> str:
        return self._version

    @property
    def stats(self) -> dict:
        return self._stats

    # -- búsqueda --------------------------------------------------------- #
    def search(
        self,
        q: str = "",
        typ: str = "all",
        sort: str = "name",
        limit: int = 100,
        offset: int = 0,
        genre: str | None = None,
        actor: str | None = None,
        hidden: set[str] | None = None,
    ) -> tuple[list[dict], int]:
        if self.fast:
            rows, total = self.search_raw(q, typ, sort, limit, offset, genre, actor, hidden)
            return [json.loads(r) for r in rows], total
        q = normalize(q)
        typ = typ or "all"
        limit = max(0, min(int(limit), 500))
        offset = max(0, int(offset))

        with self._lock:
            if q or genre or actor:
                if q:
                    cands = self._prefix_candidates(q) if len(q) < 3 else self._fts_candidates(q)
                else:
                    rows = self._conn.execute(
                        "SELECT contentId, programType, name_norm, score_num, updated_num FROM titles"
                    )
                    cands = [dict(row) for row in rows]
                if typ != "all":
                    cands = [c for c in cands if c["programType"] == typ]
                if hidden:
                    cands = [c for c in cands if c["contentId"] not in hidden]
                if cands and (genre or actor):
                    self._ensure_index()
                    assert self._index is not None
                    cands = [
                        c for c in cands
                        if (not genre or genre in self._index[c["contentId"]][0])
                        and (not actor or actor in self._index[c["contentId"]][1])
                    ]
                cands.sort(key=_sort_key(sort))
                ids = [c["contentId"] for c in cands[offset : offset + limit]]
                return self._fetch_items(ids), len(cands)
            if hidden:
                where = ["contentId NOT IN (" + ",".join("?" for _ in hidden) + ")"]
                args = list(hidden)
                if typ != "all":
                    where.append("programType = ?")
                    args.append(typ)
                base = " FROM titles WHERE " + " AND ".join(where)
                order = {
                    "recent": "updated_num DESC, name COLLATE NOCASE",
                    "score": "score_num DESC, name COLLATE NOCASE",
                }.get(sort, "name COLLATE NOCASE")
                total = self._conn.execute("SELECT COUNT(*)" + base, args).fetchone()[0]
                rows = self._conn.execute(
                    "SELECT item_json" + base + " ORDER BY " + order + ", contentId LIMIT ? OFFSET ?",
                    args + [limit, offset],
                )
            else:
                total = self._count_all(typ)
                rows = self._all_rows(typ, sort, limit, offset)
            items = [json.loads(r["item_json"]) for r in rows]
            return items, total

    def search_raw(self, q="", typ="all", sort="name", limit=100, offset=0,
                   genre=None, actor=None, hidden=None) -> tuple[list[bytes], int]:
        """Como ``search``, con cada ficha en el JSON ya guardado: se responde sin rehacerlo."""
        if not self.fast:
            items, total = self.search(q, typ, sort, limit, offset, genre, actor, hidden)
            return [_dumps(i) for i in items], total
        return self.fast.search(normalize(q), typ or "all", sort, max(0, min(int(limit), 500)),
                                 max(0, int(offset)), genre, actor, frozenset(hidden or ()))

    def _prefix_candidates(self, q: str) -> list[dict]:
        prefix = q + "%"
        seen: dict[str, dict] = {}
        for col in ("name_norm", "alias_norm"):
            sql = (
                "SELECT contentId, programType, name_norm, score_num, updated_num "
                f"FROM titles WHERE {col} LIKE ?"
            )
            for r in self._conn.execute(sql, (prefix,)):
                cid = r["contentId"]
                if cid not in seen:
                    seen[cid] = {
                        "contentId": cid,
                        "programType": r["programType"],
                        "name_norm": r["name_norm"] or "",
                        "score_num": r["score_num"],
                        "updated_num": r["updated_num"],
                    }
        return list(seen.values())

    def _fts_candidates(self, q: str) -> list[dict]:
        rows = self._conn.execute(
            "SELECT contentId, programType, name_norm, score_num, updated_num "
            "FROM titles_fts WHERE titles_fts MATCH ?",
            (_fts_query(q),),
        ).fetchall()
        return [
            {
                "contentId": r["contentId"],
                "programType": r["programType"],
                "name_norm": r["name_norm"] or "",
                "score_num": r["score_num"],
                "updated_num": r["updated_num"],
            }
            for r in rows
        ]

    def _fetch_items(self, ids: list[str]) -> list[dict]:
        if not ids:
            return []
        placeholders = ",".join("?" * len(ids))
        rows = self._conn.execute(
            f"SELECT contentId, item_json FROM titles WHERE contentId IN ({placeholders})",
            ids,
        ).fetchall()
        by_id = {r["contentId"]: json.loads(r["item_json"]) for r in rows}
        return [by_id[i] for i in ids if i in by_id]

    def _count_all(self, typ: str) -> int:
        if typ in ("", "all"):
            return self._stats.get("total", 0)
        return self._stats.get("byType", {}).get(typ, 0)

    def _all_rows(self, typ, sort, limit, offset):
        order = {
            "recent": "ORDER BY updated_num DESC, name COLLATE NOCASE",
            "score": "ORDER BY score_num DESC, name COLLATE NOCASE",
        }.get(sort, "ORDER BY name COLLATE NOCASE")
        if typ in ("", "all"):
            where = ""
            params: list = [limit, offset]
        else:
            where = "WHERE programType = ?"
            params = [typ, limit, offset]
        sql = f"SELECT contentId, item_json FROM titles {where} {order} LIMIT ? OFFSET ?"
        return self._conn.execute(sql, params).fetchall()

    # -- facetas: géneros, actores, navegación y recomendación ------------ #
    def _ensure_index(self) -> None:
        """Construye (una vez) el índice en memoria contentId -> (géneros, actores)."""
        with self._lock:
            if self._index is not None:
                return
            idx: dict[str, tuple] = {}
            actor_to_ids: dict[str, set] = {}
            for r in self._conn.execute(
                "SELECT contentId, programType, tags, score_num, item_json FROM titles"
            ):
                genres = {x.strip() for x in (r["tags"] or "").split(",") if x.strip()}
                try:
                    actors = {
                        x.strip()
                        for x in (json.loads(r["item_json"]).get("actorDisplay") or "").split(",")
                        if x.strip()
                    }
                except Exception:
                    actors = set()
                idx[r["contentId"]] = (
                    genres,
                    actors,
                    r["programType"],
                    r["score_num"] or 0.0,
                )
                for a in actors:
                    actor_to_ids.setdefault(a, set()).add(r["contentId"])
            self._index = idx
            self._actor_to_ids = actor_to_ids

    def get_genres(self) -> list[dict]:
        """Géneros distintos con su número de títulos (ordenados por frecuencia)."""
        with self._lock:
            if self._genres is None and self.fast:
                self._genres = self.fast.genres()
            if self._genres is None:
                counts: dict[str, int] = {}
                for (tags,) in self._conn.execute("SELECT tags FROM titles"):
                    for t in (tags or "").split(","):
                        t = t.strip()
                        if t:
                            counts[t] = counts.get(t, 0) + 1
                self._genres = [
                    {"name": k, "count": v}
                    for k, v in sorted(counts.items(), key=lambda x: -x[1])
                ]
            return self._genres

    def get_actors(self, limit: int = 200) -> list[dict]:
        """Actores más frecuentes con su número de títulos."""
        if self.fast:
            return self.fast.actors(limit)
        self._ensure_index()
        with self._lock:
            counts = sorted(
                ((k, len(v)) for k, v in self._actor_to_ids.items()),
                key=lambda x: -x[1],
            )
        return [{"name": k, "count": v} for k, v in counts[:limit]]

    def browse(
        self,
        typ: str = "all",
        genre: str | None = None,
        actor: str | None = None,
        sort: str = "recent",
        limit: int = 36,
        offset: int = 0,
    ) -> tuple[list[dict], int]:
        """Navegación por tipo/género/actor (sin búsqueda de texto)."""
        typ = typ or "all"
        limit = max(0, min(int(limit), 500))
        offset = max(0, int(offset))

        if actor:
            # Camino por actor: usamos el índice en memoria.
            self._ensure_index()
            with self._lock:
                ids = list(self._actor_to_ids.get(actor, set()))
            items = self._fetch_items(ids)
            if typ not in ("", "all"):
                items = [i for i in items if i.get("programType") == typ]
            if genre:
                items = [
                    i for i in items
                    if genre in {x.strip() for x in (i.get("tags") or "").split(",")}
                ]
            if sort == "score":
                items.sort(key=lambda i: -(i.get("score") or 0))
            elif sort == "recent":
                items.sort(key=lambda i: i.get("updateTime") or "", reverse=True)
            else:
                items.sort(key=lambda i: (i.get("name") or "").lower())
            total = len(items)
            return items[offset : offset + limit], total

        where: list[str] = []
        params: list = []
        if typ not in ("", "all"):
            where.append("programType = ?")
            params.append(typ)
        if genre:
            where.append("(',' || tags || ',') LIKE ?")
            params.append("%," + genre + ",%")
        w = " WHERE " + " AND ".join(where) if where else ""
        order = {
            "recent": "ORDER BY updated_num DESC, name COLLATE NOCASE",
            "score": "ORDER BY score_num DESC, name COLLATE NOCASE",
        }.get(sort, "ORDER BY name COLLATE NOCASE")
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) FROM titles" + w, params).fetchone()[0]
            rows = self._conn.execute(
                f"SELECT contentId, item_json FROM titles{w} {order} LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
        return [json.loads(r["item_json"]) for r in rows], total

    def similar(self, content_id: str, limit: int = 12) -> list[dict]:
        """Títulos parecidos por género/actores (para «te puede gustar»)."""
        item = self.get_item(content_id)
        if not item:
            return []
        genres = {x.strip() for x in (item.get("tags") or "").split(",") if x.strip()}
        actors = {x.strip() for x in (item.get("actorDisplay") or "").split(",") if x.strip()}
        ptype = item.get("programType")
        self._ensure_index()
        with self._lock:
            idx = self._index
        scored: list[tuple[int, float, str]] = []
        for cid, (g, a, pt, sc) in idx.items():
            if cid == content_id:
                continue
            s = len(genres & g) * 2 + len(actors & a)
            if ptype and pt == ptype:
                s += 1
            if s > 0:
                scored.append((s, sc, cid))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        ids = [x[2] for x in scored[:limit]]
        return self._fetch_items(ids)

    # -- ficha ------------------------------------------------------------ #
    def get_item_raw(self, content_id: str) -> bytes | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT item_json FROM titles WHERE contentId = ?", (content_id,)
            ).fetchone()
        return row["item_json"].encode() if row else None

    def get_item(self, content_id: str) -> dict | None:
        raw = self.get_item_raw(content_id)
        return json.loads(raw) if raw else None

    def get_items_raw(self, content_ids: list[str]) -> dict[str, bytes]:
        """Las fichas que existan, por id y en una sola consulta. La lista va como JSON porque
        SQLite limita el número de parámetros y la de una cuenta no tiene tope."""
        with self._lock:
            return dict(self._conn.execute(
                "SELECT contentId, CAST(item_json AS BLOB) FROM titles "
                "WHERE contentId IN (SELECT value FROM json_each(?))", (json.dumps(content_ids),)).fetchall())

    def private_title(self, key):
        with self._lock:
            return self._conn.execute("SELECT 1 FROM adult_titles WHERE contentId=?", (key,)).fetchone()

    def private_page(self, offset, size, hidden):
        with self._lock:
            if not self._conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='adult_titles'").fetchone():
                return [], 0
            keys = [r[0] for r in self._conn.execute("SELECT contentId FROM adult_titles ORDER BY contentId")
                    if r[0] not in hidden]
            items = [json.loads(self._conn.execute(
                "SELECT item_json FROM adult_titles WHERE contentId=?", (key,)).fetchone()[0])
                for key in keys[offset:offset+size]]
        return items, len(keys)

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass


_catalog: Catalog | None = None
_catalog_lock = threading.Lock()


def get_catalog() -> Catalog:
    global _catalog
    with _catalog_lock:
        if _catalog is None:
            _catalog = Catalog(config.CATALOG_DB)
        return _catalog
