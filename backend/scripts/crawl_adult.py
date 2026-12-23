"""Crawler del catálogo VOD adulto (columna ``masnew_adult``) -> catalog.db.

``getNextColumns(columnCode=masnew_adult)`` devuelve las 39 subcolumnas (Recentes,
Creampie, Europa-EUA, Ásia, Brazzers, …), cada una con ``assetList`` de títulos.
Se insertan en la tabla ``adult_titles`` de ``data/catalog.db`` (mismo esquema que
``titles``) y la app los sirve con ``/api/vod?type=adult``.

Sin cuenta VIP: usa semillas anónimas (``anon_call``).
Uso:
    /opt/xstream/venv/bin/python scripts/crawl_adult.py
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.catalog import normalize  # noqa: E402
from app.config import CATALOG_DB  # noqa: E402
from app.resolver import anon_call  # noqa: E402

ADULT_ROOT = "masnew_adult"


def _num(v) -> float | None:
    try:
        if v in (None, ""):
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def main() -> None:
    call = lambda ep, bean: anon_call(ep, bean, timeout=20)  # noqa: E731
    r = call(
        "getNextColumns",
        {"columnCode": ADULT_ROOT, "pageNum": 1, "pageSize": 200, "version": ""},
    )
    cols = r.get("recommendList") or []
    print("subcolumnas adultas:", len(cols), "totalSize:", r.get("totalSize"), flush=True)

    seen: dict[str, dict] = {}
    for c in cols:
        cname = c.get("name") or ""
        for a in (c.get("assetList") or []):
            cid = a.get("contentId")
            if cid and cid not in seen:
                a = dict(a)
                a["_column"] = cname
                seen[cid] = a
        time.sleep(0.3)

    titles = sorted(seen.values(), key=lambda a: (a.get("name") or "").lower())
    print("títulos únicos:", len(titles), flush=True)

    db = str(CATALOG_DB)
    con = sqlite3.connect(db, timeout=30)
    try:
        con.execute(
            """CREATE TABLE IF NOT EXISTS adult_titles (
                contentId TEXT PRIMARY KEY,
                name TEXT,
                alias TEXT,
                programType TEXT,
                type TEXT,
                tags TEXT,
                releaseTime TEXT,
                originalCountry TEXT,
                score_num REAL,
                updated_num INTEGER,
                name_norm TEXT,
                alias_norm TEXT,
                search_text TEXT,
                item_json TEXT
            )"""
        )
        now = int(time.time())
        for a in titles:
            name = (a.get("name") or "").strip()
            alias = (a.get("alias") or "").strip()
            ptype = a.get("programType") or "movie"
            tags = a.get("tags") or "Adult"
            pl = a.get("posterList") or []
            poster_url = ""
            for p in pl:
                if isinstance(p, dict) and p.get("fileUrl"):
                    poster_url = p["fileUrl"]
                    if p.get("fileType") in ("icon", "poster"):
                        break
            try:
                updated = int(
                    time.mktime(
                        time.strptime(a.get("updateTime") or "", "%Y-%m-%d %H:%M:%S")
                    )
                )
            except Exception:
                updated = now
            item = {
                "type": a.get("type"),
                "contentId": a.get("contentId"),
                "name": name,
                "programType": ptype,
                "duration": a.get("duration"),
                "tags": tags,
                "description": a.get("description"),
                "director": a.get("director"),
                "volumnCount": a.get("volumnCount"),
                "updateCount": a.get("updateCount"),
                "updateTime": a.get("updateTime"),
                "actorDisplay": a.get("actorDisplay"),
                "originalCountry": a.get("originalCountry"),
                "releaseTime": a.get("releaseTime"),
                "moreAudio": a.get("moreAudio"),
                "moreSubtitle": a.get("moreSubtitle"),
                "contentType": a.get("contentType"),
                "alias": alias,
                "score": a.get("score"),
                "viewPoint": a.get("viewPoint"),
                "posterList": pl,
                "posterUrl": poster_url,
                "adultColumn": a.get("_column"),
            }
            con.execute(
                """INSERT OR REPLACE INTO adult_titles
                   (contentId, name, alias, programType, type, tags, releaseTime,
                    originalCountry, score_num, updated_num, name_norm, alias_norm,
                    search_text, item_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    a.get("contentId"),
                    name,
                    alias,
                    ptype,
                    str(a.get("type") or ""),
                    tags,
                    a.get("releaseTime"),
                    a.get("originalCountry"),
                    _num(a.get("score")),
                    updated,
                    normalize(name),
                    normalize(alias),
                    normalize(f"{name} {alias} {tags}"),
                    json.dumps(item, ensure_ascii=False),
                ),
            )
        con.commit()
        n = con.execute("SELECT COUNT(*) FROM adult_titles").fetchone()[0]
    finally:
        con.close()
    print("adult_titles en catalog.db:", n, flush=True)


if __name__ == "__main__":
    main()
