"""Deja ``catalog.db`` preparada para que leerla no cueste nada.

El catálogo solo cambia en el refresco diario, así que aquí se hace una vez el trabajo
que antes se repetía en cada petición: ordenar, filtrar por género, buscar texto y
calcular similares. ``app/catalog_fast.py`` lee estas tablas:

- ``titles.id``            puesto en «recientes»: los estrenos quedan juntos en disco.
- ``listing``              (género, tipo, orden) -> ids ya ordenados. Género ``''`` = todos;
                           ``'*'`` = todos, desempatando sin acentos (orden de las búsquedas).
- ``member``               (género, tipo) -> mapa de bits de ids.
- ``gram``                 trozo de texto -> ids que lo contienen: todos los de 3 letras y, cuando
                           son demasiado comunes para acotar (> SPARSE), los de una letra más.
- ``prefix``               (1 o 2 letras, tipo, orden) -> ids cuyo nombre o alias empieza así.
- ``title_actor``/``actor``  actor -> títulos, y actores por número de títulos.
- ``similar``              contentId -> ids de los más parecidos (también para ``adult_titles``).

Las tablas e índices anteriores se conservan, así que el código antiguo sigue funcionando.

Uso suelto:  python scripts/optimize_catalog.py [--db data/catalog.db]
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from array import array
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

VERSION = "1"        # debe coincidir con catalog_fast.VERSION
SPARSE = 1500        # hasta aquí se guarda la lista de ids; por encima, un mapa de bits
SIMILAR = 24

ORDER = {"recent": "updated_num DESC, ", "score": "score_num DESC, ", "name": ""}
INDEXES = {
    "idx_titles_name": "name COLLATE NOCASE",
    "idx_titles_type_name": "programType, name COLLATE NOCASE",
    "idx_titles_updated": "updated_num DESC, name COLLATE NOCASE",
    "idx_titles_type_updated": "programType, updated_num DESC, name COLLATE NOCASE",
    "idx_titles_score": "score_num DESC, name COLLATE NOCASE",
    "idx_titles_type_score": "programType, score_num DESC, name COLLATE NOCASE",
    "idx_prefix_name": "name_norm, contentId, programType, score_num, updated_num",
    "idx_prefix_alias": "alias_norm, contentId, programType, name_norm, score_num, updated_num",
}


def split_names(value: str | None) -> list[str]:
    return list(dict.fromkeys(x.strip() for x in (value or "").split(",") if x.strip()))


def to_bits(ids, size: int) -> bytes:
    out = bytearray(size)
    for i in ids:
        out[i >> 3] |= 1 << (i & 7)
    return bytes(out)


def _cluster_titles(con: sqlite3.Connection) -> None:
    """Reescribe ``titles`` por recencia con id entero, JSON compacto e índices correctos."""
    cols = [(r[1], r[2] or "TEXT") for r in con.execute("PRAGMA table_info(titles)") if r[1] != "id"]
    names = ", ".join(n for n, _ in cols)
    values = names.replace(
        "item_json", "CASE WHEN json_valid(item_json) THEN json(item_json) ELSE item_json END")
    order = "ORDER BY updated_num DESC, name COLLATE NOCASE, contentId"
    con.execute("DROP TABLE IF EXISTS titles_new")
    con.execute("CREATE TABLE titles_new (id INTEGER PRIMARY KEY, " + ", ".join(
        f"{n} {t}" + (" NOT NULL UNIQUE" if n == "contentId" else "") for n, t in cols) + ")")
    con.execute(f"INSERT INTO titles_new(id, {names}) "
                f"SELECT row_number() OVER ({order}), {values} FROM titles {order}")
    con.execute("DROP TABLE titles")
    con.execute("ALTER TABLE titles_new RENAME TO titles")
    for name, columns in INDEXES.items():
        con.execute(f"CREATE INDEX {name} ON titles({columns})")


def _build_listings(con: sqlite3.Connection, kind: dict, genres: dict, size: int) -> None:
    lists: dict[tuple, array] = defaultdict(lambda: array("i"))

    def add(genre, typ, sort, i):
        lists[genre, "all", sort].append(i)
        lists[genre, typ, sort].append(i)

    for sort, first in ORDER.items():
        for (i,) in con.execute(f"SELECT id FROM titles ORDER BY {first}name COLLATE NOCASE, contentId"):
            add("", kind[i], sort, i)
        for (i,) in con.execute(f"SELECT id FROM titles ORDER BY {first}name_norm, contentId"):
            add("*", kind[i], sort, i)
            for g in genres[i]:
                add(g, kind[i], sort, i)
    con.execute("CREATE TABLE listing (genre TEXT, type TEXT, sort TEXT, ids BLOB, PRIMARY KEY(genre, type, sort))")
    con.executemany("INSERT INTO listing VALUES(?,?,?,?)",
                    ((g, t, s, ids.tobytes()) for (g, t, s), ids in sorted(lists.items())))
    con.execute("CREATE TABLE member (genre TEXT, type TEXT, bits BLOB, PRIMARY KEY(genre, type))")
    con.executemany("INSERT INTO member VALUES(?,?,?)",
                    ((g, t, to_bits(ids, size)) for (g, t, s), ids in sorted(lists.items())
                     if s == "recent" and g != "*"))


def _build_actors(con: sqlite3.Connection, actors: dict) -> dict[str, list[int]]:
    by_actor: dict[str, list[int]] = {}
    for i, names in actors.items():
        for a in names:
            by_actor.setdefault(a, []).append(i)
    con.execute("CREATE TABLE title_actor (actor TEXT, title_id INTEGER, PRIMARY KEY(actor, title_id)) WITHOUT ROWID")
    con.executemany("INSERT INTO title_actor VALUES(?,?)",
                    ((a, i) for a in sorted(by_actor) for i in by_actor[a]))
    con.execute("CREATE TABLE actor (pos INTEGER PRIMARY KEY, name TEXT, n INTEGER)")
    top = sorted(((-len(ids), a) for a, ids in by_actor.items()))
    con.executemany("INSERT INTO actor VALUES(?,?,?)", ((p, a, -n) for p, (n, a) in enumerate(top)))
    return by_actor


def _build_similar(con, kind, genres, actors, by_actor, score) -> None:
    """2 puntos por género común, 1 por actor común y 1 por mismo tipo; empata la nota.

    Un bit por título, ordenados de mejor a peor nota: así «los mejores con N géneros en
    común» son los bits más bajos del mapa que tiene N géneros en común.
    """
    order = sorted(kind, key=lambda i: (-score[i], i))
    pos = {i: p for p, i in enumerate(order)}
    size = len(order) // 8 + 1
    having: dict[str, list[int]] = defaultdict(list)
    of_type: dict[str, list[int]] = defaultdict(list)
    for p, i in enumerate(order):
        of_type[kind[i]].append(p)
        for g in genres[i]:
            having[g].append(p)
    genre_bits = {g: int.from_bytes(to_bits(ps, size), "little") for g, ps in having.items()}
    type_bits = {t: int.from_bytes(to_bits(ps, size), "little") for t, ps in of_type.items()}
    everyone = (1 << len(order)) - 1
    near = (1 << 4096) - 1

    def best(bits: int, need: int) -> list[int]:
        out: list[int] = []
        for part in (bits & near, bits & ~near):     # casi siempre basta el primer tramo
            while part and len(out) < need:
                low = part & -part
                out.append(low.bit_length() - 1)
                part ^= low
        return out

    base: dict[tuple, list] = {}

    def without_actors(t: str, gs: frozenset) -> list[tuple[int, int]]:
        found = base.get((t, gs))
        if found is None:
            count = [0, 0, 0, 0]                     # contador binario por título
            for g in gs:
                carry = genre_bits[g]
                for k in range(4):
                    count[k], carry = count[k] ^ carry, count[k] & carry
            found = base[t, gs] = []
            for common in range(len(gs), -1, -1):
                bits = everyone
                for k in range(4):
                    bits &= count[k] if common >> k & 1 else ~count[k]
                for same in (1, 0):
                    points, need = 2 * common + same, SIMILAR + 1 - len(found)
                    if points and need > 0:
                        side = bits & type_bits.get(t, 0) if same else bits & ~type_bits.get(t, 0)
                        found += ((-points, p) for p in best(side, need))
                if len(found) > SIMILAR:
                    break
        return found

    sets = {i: frozenset(gs) for i, gs in genres.items()}

    def closest(i: int | None, typ: str, gs: frozenset, names: list[str]) -> bytes:
        shared: dict[int, int] = {}
        for a in names:
            for j in by_actor.get(a, ()):
                shared[j] = shared.get(j, 0) + 1
        shared.pop(i, None)
        skip = {pos[j] for j in shared}
        skip.add(pos.get(i))
        cand = [c for c in without_actors(typ, gs) if c[1] not in skip]
        cand += [(-(2 * len(gs & sets[j]) + n + (kind[j] == typ)), pos[j]) for j, n in shared.items()]
        cand.sort()
        return array("i", (order[p] for _, p in cand[:SIMILAR])).tobytes()

    def rows():
        for i, content_id in con.execute("SELECT id, contentId FROM titles").fetchall():
            yield content_id, closest(i, kind[i], sets[i], actors[i])
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='adult_titles'").fetchone():
            for content_id, item in con.execute("SELECT contentId, item_json FROM adult_titles").fetchall():
                item = json.loads(item)
                gs = frozenset(g for g in split_names(item.get("tags")) if g in genre_bits)
                yield content_id, closest(None, item.get("programType"), gs, split_names(item.get("actorDisplay")))

    con.execute("CREATE TABLE similar (contentId TEXT PRIMARY KEY, ids BLOB)")
    con.executemany("INSERT OR IGNORE INTO similar VALUES(?,?)", rows())


def _build_grams(con: sqlite3.Connection, size: int) -> None:
    texts = [""]
    threes: dict[str, array] = defaultdict(lambda: array("i"))
    for i, text in con.execute("SELECT id, search_text FROM titles ORDER BY id"):
        texts.append(text or "")
        for g in {texts[i][k:k + 3] for k in range(len(texts[i]) - 2)}:
            threes[g].append(i)
    con.execute("CREATE TABLE gram (g TEXT PRIMARY KEY, n INTEGER, ids BLOB)")
    common: dict[str, array] = {}

    def save(g: str, ids: array) -> None:
        dense = len(ids) > SPARSE
        con.execute("INSERT INTO gram VALUES(?,?,?)", (g, len(ids), to_bits(ids, size) if dense else ids.tobytes()))
        if dense:
            common[g] = ids

    for g, ids in sorted(threes.items()):
        save(g, ids)
    # Un trozo muy común no acota nada, así que se alarga letra a letra hasta que deja de serlo.
    # Al buscar siempre hay o un mapa exacto o una lista de menos de SPARSE candidatos.
    while common:
        shorter, common = common, {}
        starts: dict[str, list[str]] = defaultdict(list)
        for g in shorter:
            starts[g[:-1]].append(g)
        for g in sorted(shorter):
            for h in starts.get(g[1:], ()):
                phrase = g + h[-1]
                ids = array("i", [i for i in min(shorter[g], shorter[h], key=len) if phrase in texts[i]])
                if ids:
                    save(phrase, ids)

    starts_with: dict[int, tuple] = {}
    for i, typ, name, alias in con.execute("SELECT id, programType, name_norm, alias_norm FROM titles"):
        starts_with[i] = typ, {s[:n] for s in (name or "", alias or "") for n in (1, 2) if len(s) >= n}
    prefixes: dict[tuple, array] = defaultdict(lambda: array("i"))
    for sort, blob in con.execute("SELECT sort, ids FROM listing WHERE genre='*' AND type='all'"):
        for i in array("i", blob):
            typ, found = starts_with[i]
            for p in found:
                prefixes[p, "all", sort].append(i)
                prefixes[p, typ, sort].append(i)
    con.execute("CREATE TABLE prefix (p TEXT, type TEXT, sort TEXT, ids BLOB, PRIMARY KEY(p, type, sort))")
    con.executemany("INSERT INTO prefix VALUES(?,?,?,?)", ((*key, ids.tobytes()) for key, ids in sorted(prefixes.items())))


def optimize(con: sqlite3.Connection, log=print) -> None:
    """Reconstruye las tablas de lectura rápida sobre una copia de trabajo de la base."""
    start = last = time.perf_counter()

    def step(name):
        nonlocal last
        now = time.perf_counter()
        log(f"[optimize_catalog] {now - last:5.1f} s  {name}", flush=True)
        last = now

    factory, con.row_factory = con.row_factory, None
    try:
        for table in ("listing", "member", "gram", "prefix", "title_actor", "actor", "similar"):
            con.execute(f"DROP TABLE IF EXISTS {table}")
        _cluster_titles(con)
        step("titles por recencia e índices")
        kind, genres, actors, score = {}, {}, {}, {}
        for i, typ, tags, num, item in con.execute("SELECT id, programType, tags, score_num, item_json FROM titles"):
            kind[i], score[i] = typ, num or 0.0
            genres[i] = [g for g in split_names(tags) if g != "*"]
            actors[i] = split_names(json.loads(item).get("actorDisplay"))
        size = len(kind) // 8 + 1
        _build_listings(con, kind, genres, size)
        step("listados")
        by_actor = _build_actors(con, actors)
        step("actores")
        _build_similar(con, kind, genres, actors, by_actor, score)
        step("similares")
        _build_grams(con, size)
        step("búsqueda")
        con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        # Ligado a la versión del catálogo: si alguien la cambia sin pasar por aquí, el lector lo nota.
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('fast', ? || ':' || ifnull("
                    "(SELECT value FROM meta WHERE key='version'), ''))", (VERSION,))
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='titles_fts'").fetchone():
            # El refresco borra y reinserta todo el FTS: sin esto crece cada día.
            con.execute("INSERT INTO titles_fts(titles_fts) VALUES('optimize')")
        con.commit()
        con.execute("PRAGMA journal_mode=DELETE")    # en WAL no se puede cambiar el tamaño de página
        con.execute("PRAGMA page_size=16384")
        con.execute("VACUUM")
        con.execute("ANALYZE titles")
        con.commit()
        check = con.execute("PRAGMA quick_check").fetchone()[0]
        total = con.execute("SELECT length(ids) / 4 FROM listing WHERE genre='' AND type='all' AND sort='recent'").fetchone()
        if check != "ok" or not total or total[0] != len(kind):
            raise RuntimeError(f"catalog.db no supera la comprobación: {check}, {total}, {len(kind)}")
        step("VACUUM, ANALYZE y comprobación")
        log(f"[optimize_catalog] {len(kind)} títulos en {time.perf_counter() - start:.1f} s", flush=True)
    finally:
        con.row_factory = factory


def optimize_file(db_path: Path) -> None:
    """Optimiza sobre una copia y la cambia de golpe: quien esté leyendo no se entera."""
    tmp = db_path.with_name(f".{db_path.name}.opt.{os.getpid()}")
    try:
        src = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
        dst = sqlite3.connect(tmp, timeout=30)
        try:
            src.backup(dst)
            optimize(dst)
        finally:
            src.close()
            dst.close()
        os.chmod(tmp, 0o644)
        os.replace(tmp, db_path)
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    from app.config import CATALOG_DB

    parser = argparse.ArgumentParser(description="Precalcula listados y búsquedas en catalog.db.")
    parser.add_argument("--db", type=Path, default=CATALOG_DB)
    optimize_file(parser.parse_args().db)
