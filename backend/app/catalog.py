"""Catálogo SQLite de solo lectura con FTS5 (trigram) e índices.

El archivo ``catalog.db`` lo construye ``scripts/build_catalog.py`` a partir del
``catalogo_completo.db`` del backend viejo. Este módulo solo lo lee:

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


class Catalog:
    def __init__(self, db_path: Path | str):
        self.path = str(db_path)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA query_only=ON")
            # name_norm/alias_norm ya están normalizados (minúsculas), así que el
            # LIKE debe ser case-sensitive para poder usar los índices de prefijo.
            self._conn.execute("PRAGMA case_sensitive_like=ON")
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
        # Catálogo adulto opcional (tabla adult_titles, construida por
        # scripts/crawl_adult.py). Se sirve con type=adult.
        self._has_adult = self._table_exists("adult_titles")
        self._adult_total = 0
        if self._has_adult:
            try:
                self._adult_total = self._conn.execute(
                    "SELECT COUNT(*) FROM adult_titles"
                ).fetchone()[0]
            except sqlite3.DatabaseError:
                self._has_adult = False
        self._stats = self._compute_stats()
        self._genres: list[dict] | None = None
        # Índice en memoria: contentId -> (set(géneros), set(actores)).
        self._index: dict | None = None
        self._actor_to_ids: dict | None = None

    # -- infra ------------------------------------------------------------ #
    def _table_exists(self, name: str) -> bool:
        try:
            row = self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (name,),
            ).fetchone()
            return row is not None
        except sqlite3.DatabaseError:
            return False

    def _table_for(self, typ: str) -> str:
        if typ == "adult" and self._has_adult:
            return "adult_titles"
        return "titles"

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
            if self._has_adult:
                by["adult"] = self._adult_total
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
    ) -> tuple[list[dict], int]:
        q = normalize(q)
        typ = typ or "all"
        limit = max(0, min(int(limit), 500))
        offset = max(0, int(offset))
        table = self._table_for(typ)
        if typ == "adult":
            # Catálogo adulto: pequeño (~400), búsqueda simple con LIKE.
            with self._lock:
                where = []
                params: list = []
                if q:
                    like = "%" + q + "%"
                    where.append("(name_norm LIKE ? OR alias_norm LIKE ?)")
                    params += [like, like]
                w = " WHERE " + " AND ".join(where) if where else ""
                total = self._conn.execute(
                    f"SELECT COUNT(*) FROM {table}" + w, params
                ).fetchone()[0]
                order = "ORDER BY name COLLATE NOCASE"
                rows = self._conn.execute(
                    f"SELECT contentId, item_json FROM {table}{w} {order} LIMIT ? OFFSET ?",
                    params + [limit, offset],
                ).fetchall()
            return [json.loads(r["item_json"]) for r in rows], total

        with self._lock:
            if q:
                if len(q) < 3:
                    cands = self._prefix_candidates(q)
                else:
                    cands = self._fts_candidates(q)
                if typ not in ("", "all"):
                    cands = [c for c in cands if c["programType"] == typ]
                total = len(cands)
                cands.sort(key=_sort_key(sort))
                ids = [c["contentId"] for c in cands[offset : offset + limit]]
                items = self._fetch_items(ids)
                return items, total

            total = self._count_all(typ)
            rows = self._all_rows(typ, sort, limit, offset)
            items = [json.loads(r["item_json"]) for r in rows]
            return items, total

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
        if typ == "adult" and self._has_adult:
            return self._adult_total
        return self._stats.get("byType", {}).get(typ, 0)

    def _all_rows(self, typ, sort, limit, offset):
        order = {
            "recent": "ORDER BY updated_num DESC, name COLLATE NOCASE",
            "score": "ORDER BY score_num DESC, name COLLATE NOCASE",
        }.get(sort, "ORDER BY name COLLATE NOCASE")
        table = self._table_for(typ)
        if typ in ("", "all"):
            where = ""
            params: list = [limit, offset]
        elif typ == "adult":
            where = ""
            params = [limit, offset]
        else:
            where = "WHERE programType = ?"
            params = [typ, limit, offset]
        sql = f"SELECT contentId, item_json FROM {table} {where} {order} LIMIT ? OFFSET ?"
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
            # Camino por actor: usamos el índice en memoria (solo catálogo general).
            if typ == "adult":
                return [], 0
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
        if typ not in ("", "all", "adult"):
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
        table = self._table_for(typ)
        with self._lock:
            total = self._conn.execute(
                f"SELECT COUNT(*) FROM {table}" + w, params
            ).fetchone()[0]
            rows = self._conn.execute(
                f"SELECT contentId, item_json FROM {table}{w} {order} LIMIT ? OFFSET ?",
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
    def get_item(self, content_id: str, include_adult=True) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT item_json FROM titles WHERE contentId = ?", (content_id,)
            ).fetchone()
            if not row and include_adult and self._has_adult:
                row = self._conn.execute(
                    "SELECT item_json FROM adult_titles WHERE contentId = ?",
                    (content_id,),
                ).fetchone()
        if not row:
            return None
        return json.loads(row["item_json"])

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
