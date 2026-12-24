"""Refresca ``data/live_channels.json`` desde PortalCore (sin VIP, semillas anónimas).

Recorre ``ChannelList`` (76182) y las 38 subcategorías de Live (``getNextColumns
columnCode=masnew_live``) con ``v6/getLiveData``, deduplica por ``channelCode`` y
guarda la lista completa (incluye la categoría 18+). El shape de cada canal es el
mismo que ya usa ``app/live.py`` (respuesta cruda de getLiveData).

- Incremental: parte de los canales que ya hay en el archivo; si una columna
  falla por rate-limit del pool, conserva lo anterior y reintenta al final.
- Nunca escribe un archivo vacío (aborta con exit 1 si el resultado es 0).

Uso:
    /opt/xstream/venv/bin/python scripts/refresh_live.py
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import LIVE_JSON  # noqa: E402
from app.resolver import anon_call  # noqa: E402

CHANNEL_LIST_COLUMN = 76182
LIVE_ROOT = "masnew_live"


def fetch_column(call, column_id: int) -> list[dict]:
    out: list[dict] = []
    page = 1
    while True:
        d = call(
            "v6/getLiveData",
            {
                "columnId": column_id,
                "pageNum": page,
                "pageSize": 200,
                "dataVersion": "",
                "expireTimeStr": "",
            },
        )
        lst = (d or {}).get("channelList") or []
        out.extend(lst)
        if not lst:
            break
        page += 1
        if page > 60:
            break
    return out


def main() -> None:
    path = str(LIVE_JSON)
    seen: dict[str, dict] = {}
    try:
        with open(path, encoding="utf-8") as f:
            for ch in json.load(f):
                code = ch.get("channelCode")
                if code:
                    seen[code] = ch
        print("canales previos en archivo:", len(seen), flush=True)
    except Exception:
        pass

    call = lambda ep, bean: anon_call(ep, bean)  # noqa: E731

    tree = call(
        "getNextColumns",
        {"columnCode": LIVE_ROOT, "pageNum": 1, "pageSize": 200, "version": ""},
    )
    cats = [
        {"id": int(c["columnId"]), "name": c.get("name")}
        for c in (tree or {}).get("recommendList") or []
        if c.get("columnId")
    ]
    print("categorías Live:", len(cats), [c["name"] for c in cats], flush=True)

    cols = [{"id": CHANNEL_LIST_COLUMN, "name": "ChannelList"}] + cats
    failed: list[dict] = []
    for col in cols:
        lst: list[dict] = []
        for attempt in range(3):
            try:
                lst = fetch_column(call, col["id"])
                break
            except Exception as e:  # noqa: BLE001
                if attempt < 2:
                    time.sleep(3.0 * (attempt + 1))
                    continue
                print("columna", col["id"], col["name"], "ERR", repr(e)[:100], flush=True)
        if not lst:
            failed.append(col)
            continue
        for ch in lst:
            code = ch.get("channelCode")
            if code:
                seen[code] = ch
        print("columna", col["id"], col["name"], "->", len(lst), flush=True)
        time.sleep(1.0)

    # Segunda pasada para las columnas que fallaron por rate-limit.
    for col in failed:
        try:
            time.sleep(6.0)
            lst = fetch_column(call, col["id"])
            for ch in lst:
                code = ch.get("channelCode")
                if code:
                    seen[code] = ch
            print("reintento columna", col["id"], col["name"], "->", len(lst), flush=True)
        except Exception as e:  # noqa: BLE001
            print("reintento columna", col["id"], col["name"], "ERR", repr(e)[:100], flush=True)

    chans = sorted(seen.values(), key=lambda c: (c.get("name") or "").lower())
    print("canales únicos:", len(chans), flush=True)
    if not chans:
        print("ABORTO: 0 canales; no se toca el archivo", flush=True)
        sys.exit(1)

    from scripts.refresh_catalog import choose_live_image_host, normalize_posters, rewrite_poster_url  # noqa: E402

    cdn_host = choose_live_image_host()
    normalized = []
    for ch in chans:
        fixed_ch, _ = normalize_posters(ch, cdn_host, None)
        for field in ("icon", "logo"):
            if isinstance(fixed_ch.get(field), str) and fixed_ch[field]:
                fixed_ch[field] = rewrite_poster_url(fixed_ch[field], cdn_host, None)
        normalized.append(fixed_ch)

    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(normalized, f, ensure_ascii=False)
    try:
        os.chmod(tmp, 0o644)
    except OSError:
        pass
    os.replace(tmp, path)
    print("escrito:", path, "con CDN:", cdn_host, flush=True)


if __name__ == "__main__":
    main()
