"""Actualización diaria del catálogo VOD y reparación de pósters.

Conecta a PortalCore mediante semillas anónimas (``v3/filterByContent`` para
películas ``76177`` y series ``76178``), fusiona los estrenos y temporadas nuevas
en ``data/catalog.db``, normaliza todas las URLs de pósters hacia un espejo CDN
verificado (evitando dominios caídos), recalcula ``updated_num`` con las fechas
reales de publicación/actualización (y relega fichas sin póster al final), y
reemplaza ``catalog.db`` de forma atómica con permisos legibles.

Uso:
    /opt/xstream/venv/bin/python scripts/refresh_catalog.py
    /opt/xstream/venv/bin/python scripts/refresh_catalog.py --with-live
    /opt/xstream/venv/bin/python scripts/refresh_catalog.py --repair-only
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import os
import re
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse, urlunparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.catalog import normalize  # noqa: E402
from app.config import CATALOG_DB, LIVE_JSON  # noqa: E402
from scripts.optimize_catalog import optimize  # noqa: E402

IMAGE_HOST_CANDIDATES = (
    "cftpbe.39114gi1.com",
    "rsoinrbinevu.sk2udp5ku.com",
    "rzpncf.jhgc9hga.xyz",
)
DEFAULT_IMAGE_HOST = IMAGE_HOST_CANDIDATES[0]
DEFAULT_COLUMNS = ("76177", "76178")
RECENT_WINDOW_DAYS = 730
DEFAULT_SAMPLE_PATH = "/public/images/40edea61-cb02-4cd0-a71c-ebfafd9d3ffd.jpg"
_ISO_DATE_RE = re.compile(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")


def _float_score(val) -> float:
    if val is None or val == "":
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


def parse_timestamp(value: str | None) -> int:
    """Convierte ``updateTime`` o ``releaseTime`` (ISO/fecha/año) a epoch UTC."""
    if not value or not isinstance(value, str):
        return 0
    s = value.strip()
    if not s:
        return 0
    for candidate in (s.replace("Z", "+00:00"),):
        try:
            parsed = dt.datetime.fromisoformat(candidate)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            return max(0, int(parsed.timestamp()))
        except ValueError:
            pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = dt.datetime.strptime(s, fmt).replace(tzinfo=dt.timezone.utc)
            return max(0, int(parsed.timestamp()))
        except ValueError:
            pass
    m = _ISO_DATE_RE.match(s)
    if m:
        year = int(m.group(1))
        month = int(m.group(2) or 1)
        day = int(m.group(3) or 1)
        if 1900 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= 31:
            try:
                return max(0, int(calendar.timegm((year, month, day, 0, 0, 0))))
            except Exception:
                return 0
    return 0


def compute_updated_num(
    item: dict,
    now: int,
    has_poster: bool,
    recent_window_days: int = RECENT_WINDOW_DAYS,
) -> int:
    """Ordena lo más nuevo primero sin que re-indexados antiguos tapen estrenos."""
    if not has_poster:
        return 0
    cap = now + 86400
    rt_ts = min(parse_timestamp(item.get("releaseTime")), cap)
    ut_ts = min(parse_timestamp(item.get("updateTime")), cap)
    if rt_ts == 0:
        return ut_ts or 1
    if rt_ts >= max(0, now - recent_window_days * 86400):
        return max(rt_ts, ut_ts)
    return rt_ts


def rewrite_poster_url(
    url: str | None,
    target_host: str = DEFAULT_IMAGE_HOST,
    replace_hosts: set[str] | None = None,
) -> str:
    """Reescribe URLs ``/public/images/...`` al espejo CDN activo y usa HTTPS."""
    if not isinstance(url, str):
        return ""
    clean = url.strip()
    if not clean:
        return ""
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    if "/public/images/" in parsed.path and (
        replace_hosts is None or parsed.netloc.lower() in replace_hosts
    ):
        return urlunparse(("https", target_host, parsed.path, "", parsed.query, ""))
    if parsed.scheme == "http":
        return urlunparse(("https", parsed.netloc, parsed.path, "", parsed.query, ""))
    return clean


def normalize_posters(
    item: dict,
    target_host: str = DEFAULT_IMAGE_HOST,
    replace_hosts: set[str] | None = None,
) -> tuple[dict, bool]:
    """Repara ``posterList`` y ``posterUrl`` de una ficha; devuelve ``(item, has_poster)``."""
    raw_list = item.get("posterList")
    cleaned: list[dict] = []
    seen_urls: set[str] = set()
    if isinstance(raw_list, list):
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            fixed_url = rewrite_poster_url(entry.get("fileUrl"), target_host, replace_hosts)
            if not fixed_url.startswith("https://"):
                continue
            key = f"{entry.get('fileType', '')}|{fixed_url}"
            if key in seen_urls:
                continue
            seen_urls.add(key)
            updated_entry = dict(entry)
            updated_entry["fileUrl"] = fixed_url
            cleaned.append(updated_entry)
    out = dict(item)
    out["posterList"] = cleaned
    if isinstance(out.get("posterUrl"), str) and out.get("posterUrl"):
        out["posterUrl"] = rewrite_poster_url(out["posterUrl"], target_host, replace_hosts)
    has_poster = bool(cleaned) or (
        isinstance(out.get("posterUrl"), str) and out["posterUrl"].startswith("https://")
    )
    return out, has_poster


def _probe_url(url: str, timeout: float = 6.0) -> bool:
    try:
        req = urllib.request.Request(
            url,
            method="HEAD",
            headers={"User-Agent": "Mozilla/5.0 XstreamCatalogRefresh/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def choose_live_image_host(
    candidates: tuple[str, ...] = IMAGE_HOST_CANDIDATES,
    sample_path: str = DEFAULT_SAMPLE_PATH,
) -> str:
    """Elige el primer espejo CDN que responda HTTP 200 al activo de prueba."""
    for host in candidates:
        if _probe_url(f"https://{host}{sample_path}"):
            return host
    return candidates[0]


def fetch_column_pages(
    call,
    column_id: str,
    max_pages: int = 10,
    page_size: int = 500,
) -> list[dict]:
    """Descarga hasta ``max_pages`` páginas desde PortalCore ``v3/filterByContent``."""
    collected: list[dict] = []
    for page in range(1, max_pages + 1):
        params = {
            "columnId": str(column_id),
            "language": "es",
            "pageNum": page,
            "pageSize": page_size,
            "audio": "",
            "tags": "",
            "year": "",
            "originalCountry": "",
            "score": "",
        }
        data = None
        for attempt in range(2):
            try:
                data = call("v3/filterByContent", params, timeout=30)
                break
            except Exception as exc:
                if attempt < 1:
                    time.sleep(3.0)
                    continue
                print(
                    f"[refresh_catalog] AVISO columna {column_id} page={page}: {str(exc)[:120]}",
                    flush=True,
                )
                return collected
        assets = (data or {}).get("assetList") or []
        if not assets:
            break
        collected.extend(assets)
        total_size = int((data or {}).get("totalSize") or 0)
        if len(assets) < page_size or (total_size and page * page_size >= total_size):
            break
        time.sleep(0.8)
    return collected


def merge_fetched_item(existing: dict | None, fresh: dict) -> dict:
    """Fusiona un item fresco de PortalCore preservando campos ricos previos si faltan."""
    if not existing:
        return dict(fresh)
    merged = dict(existing)
    for key, value in fresh.items():
        if value is not None and value != "" and value != []:
            merged[key] = value
    if fresh.get("posterList"):
        merged["posterList"] = fresh["posterList"]
    return merged


def _rebuild_fts(con: sqlite3.Connection) -> None:
    cols = [r[1] for r in con.execute("PRAGMA table_info(titles_fts)").fetchall()]
    if not cols:
        return
    available = {r[1] for r in con.execute("PRAGMA table_info(titles)").fetchall()}
    if not set(cols).issubset(available):
        return
    col_sql = ", ".join(cols)
    con.execute("DELETE FROM titles_fts")
    con.execute(f"INSERT INTO titles_fts({col_sql}) SELECT {col_sql} FROM titles")


def refresh_live_posters(
    live_path: Path,
    target_host: str,
    replace_hosts: set[str] | None = None,
) -> int:
    """Normaliza los pósters de ``live_channels.json`` y guarda atómicamente."""
    if not live_path.is_file():
        return 0
    raw = json.loads(live_path.read_text(encoding="utf-8"))
    is_dict = isinstance(raw, dict)
    channels = raw.get("items", []) if is_dict else raw
    repaired = 0
    updated_channels = []
    for ch in channels:
        if not isinstance(ch, dict):
            updated_channels.append(ch)
            continue
        fixed_ch, _ = normalize_posters(ch, target_host, replace_hosts)
        for field in ("icon", "logo"):
            if isinstance(fixed_ch.get(field), str) and fixed_ch[field]:
                fixed_ch[field] = rewrite_poster_url(fixed_ch[field], target_host, replace_hosts)
        if fixed_ch != ch:
            repaired += 1
        updated_channels.append(fixed_ch)
    payload = dict(raw, items=updated_channels) if is_dict else updated_channels
    tmp = live_path.with_name(f".{live_path.name}.new.{os.getpid()}")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    try:
        os.chmod(tmp, 0o644)
    except OSError:
        pass
    os.replace(tmp, live_path)
    return repaired


def refresh_catalog_db(
    db_path: Path,
    fetched_items: list[dict],
    target_host: str = DEFAULT_IMAGE_HOST,
    replace_hosts: set[str] | None = None,
    now: int | None = None,
) -> dict:
    """Actualiza ``titles`` / ``adult_titles`` / ``titles_fts`` sobre copia atómica."""
    now = int(now or time.time())
    if not db_path.is_file():
        raise FileNotFoundError(f"No existe catalog.db en {db_path}")

    tmp_db = db_path.with_name(f".{db_path.name}.new.{os.getpid()}")
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(tmp_db) + suffix)
        if p.exists():
            p.unlink()

    src_con = sqlite3.connect(
        db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30
    )
    dst_con = sqlite3.connect(str(tmp_db), timeout=30)
    try:
        src_con.backup(dst_con)
    finally:
        src_con.close()

    dst_con.row_factory = sqlite3.Row
    inserted = 0
    updated_from_portal = 0
    repaired_rows = 0
    adult_repaired = 0
    no_poster_rows = 0

    try:
        existing_map: dict[str, dict] = {}
        for r in dst_con.execute("SELECT contentId, item_json FROM titles"):
            existing_map[r["contentId"]] = json.loads(r["item_json"])

        merged_fresh: dict[str, dict] = {}
        for raw in fetched_items:
            cid = str(raw.get("contentId") or "").strip()
            name = str(raw.get("name") or "").strip()
            ptype = raw.get("programType")
            if not cid or not name or ptype not in ("movie", "teleplay"):
                continue
            prev_same = merged_fresh.get(cid) or existing_map.get(cid)
            merged_fresh[cid] = merge_fetched_item(prev_same, raw)

        fts_dirty = False
        batch_updates: list[tuple] = []

        for cid, existing in existing_map.items():
            fresh = merged_fresh.pop(cid, None)
            base_item = fresh if fresh is not None else existing
            fixed_item, has_poster = normalize_posters(base_item, target_host, replace_hosts)
            if not has_poster:
                no_poster_rows += 1
            if fresh is not None:
                updated_from_portal += 1
            new_updated_num = compute_updated_num(fixed_item, now, has_poster)
            name = (fixed_item.get("name") or "").strip()
            alias = (fixed_item.get("alias") or "").strip()
            tags = fixed_item.get("tags") or ""
            ptype = fixed_item.get("programType") or "movie"
            norm_name = normalize(name)
            norm_alias = normalize(alias)
            search_text = normalize(f"{name} {alias} {tags} {fixed_item.get('actorDisplay') or ''}")
            score_num = _float_score(fixed_item.get("score"))
            item_json = json.dumps(fixed_item, ensure_ascii=False)
            batch_updates.append(
                (
                    name,
                    alias,
                    ptype,
                    str(fixed_item.get("type") or ""),
                    tags,
                    fixed_item.get("releaseTime"),
                    fixed_item.get("originalCountry"),
                    score_num,
                    new_updated_num,
                    norm_name,
                    norm_alias,
                    search_text,
                    item_json,
                    cid,
                )
            )
            if fixed_item != existing or fresh is not None:
                repaired_rows += 1
            if fresh is not None:
                fts_dirty = True

        if batch_updates:
            dst_con.executemany(
                """UPDATE titles
                   SET name=?, alias=?, programType=?, type=?, tags=?, releaseTime=?,
                       originalCountry=?, score_num=?, updated_num=?, name_norm=?,
                       alias_norm=?, search_text=?, item_json=?
                   WHERE contentId=?""",
                batch_updates,
            )

        insert_rows: list[tuple] = []
        for cid, fresh in merged_fresh.items():
            fixed_item, has_poster = normalize_posters(fresh, target_host, replace_hosts)
            if not has_poster:
                no_poster_rows += 1
            new_updated_num = compute_updated_num(fixed_item, now, has_poster)
            name = (fixed_item.get("name") or "").strip()
            alias = (fixed_item.get("alias") or "").strip()
            tags = fixed_item.get("tags") or ""
            ptype = fixed_item.get("programType") or "movie"
            norm_name = normalize(name)
            norm_alias = normalize(alias)
            search_text = normalize(f"{name} {alias} {tags} {fixed_item.get('actorDisplay') or ''}")
            score_num = _float_score(fixed_item.get("score"))
            item_json = json.dumps(fixed_item, ensure_ascii=False)
            insert_rows.append(
                (
                    cid,
                    name,
                    alias,
                    ptype,
                    str(fixed_item.get("type") or ""),
                    tags,
                    fixed_item.get("releaseTime"),
                    fixed_item.get("originalCountry"),
                    score_num,
                    new_updated_num,
                    norm_name,
                    norm_alias,
                    search_text,
                    item_json,
                )
            )
            inserted += 1
            fts_dirty = True

        if insert_rows:
            dst_con.executemany(
                """INSERT INTO titles
                   (contentId, name, alias, programType, type, tags, releaseTime,
                    originalCountry, score_num, updated_num, name_norm, alias_norm,
                    search_text, item_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                insert_rows,
            )

        has_adult = (
            dst_con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='adult_titles'"
            ).fetchone()
            is not None
        )
        if has_adult:
            adult_updates: list[tuple] = []
            for r in dst_con.execute("SELECT contentId, updated_num, item_json FROM adult_titles"):
                item = json.loads(r["item_json"])
                fixed_item, has_poster = normalize_posters(item, target_host, replace_hosts)
                new_un = compute_updated_num(fixed_item, now, has_poster)
                if fixed_item != item or new_un != r["updated_num"]:
                    adult_updates.append(
                        (new_un, json.dumps(fixed_item, ensure_ascii=False), r["contentId"])
                    )
                    adult_repaired += 1
            if adult_updates:
                dst_con.executemany(
                    "UPDATE adult_titles SET updated_num=?, item_json=? WHERE contentId=?",
                    adult_updates,
                )

        # Siempre sincronizamos FTS con el updated_num real para que busquedas sort=recent reflejen los cambios.
        _rebuild_fts(dst_con)

        total = dst_con.execute("SELECT COUNT(*) FROM titles").fetchone()[0]
        has_meta = (
            dst_con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'"
            ).fetchone()
            is not None
        )
        if has_meta:
            dst_con.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES('version', ?)",
                (f"{total}-{now}",),
            )
            dst_con.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES('builtAt', ?)",
                (str(now),),
            )

        dst_con.commit()
        # Listados, búsquedas y similares ya hechos, índices correctos y archivo sin huecos.
        # Si algo falla aquí, no se publica nada y sigue en servicio el catálogo anterior.
        optimize(dst_con)
        try:
            dst_con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            dst_con.execute("PRAGMA journal_mode=DELETE")
        except sqlite3.DatabaseError:
            pass
    finally:
        dst_con.close()

    try:
        os.chmod(tmp_db, 0o644)
    except OSError:
        pass
    os.replace(tmp_db, db_path)
    for suffix in ("-wal", "-shm"):
        side = Path(str(db_path) + suffix)
        if side.exists():
            try:
                side.unlink()
            except OSError:
                pass

    return {
        "total": total,
        "inserted": inserted,
        "updated_from_portal": updated_from_portal,
        "repaired_rows": repaired_rows,
        "adult_repaired": adult_repaired,
        "no_poster_rows": no_poster_rows,
        "fts_rebuilt": True if fts_dirty or batch_updates else False,
        "image_host": target_host,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresca catalog.db y repara pósters CDN.")
    parser.add_argument("--db", type=Path, default=CATALOG_DB)
    parser.add_argument("--live", type=Path, default=LIVE_JSON)
    parser.add_argument("--pages", type=int, default=4, help="Páginas por columna (500/pág).")
    parser.add_argument("--repair-only", action="store_true", help="No consulta PortalCore; solo repara URLs y fechas.")
    parser.add_argument("--with-live", action="store_true", help="Ejecuta refresh_live antes de normalizar live_channels.json.")
    args = parser.parse_args()

    target_host = choose_live_image_host()
    print(f"[refresh_catalog] CDN verificada: {target_host}", flush=True)

    fetched: list[dict] = []
    if not args.repair_only:
        from app.resolver import anon_call  # noqa: E402

        for col in DEFAULT_COLUMNS:
            try:
                items = fetch_column_pages(anon_call, col, max_pages=args.pages)
                print(f"[refresh_catalog] columna {col}: {len(items)} títulos recibidos", flush=True)
                fetched.extend(items)
            except Exception as exc:  # noqa: BLE001
                print(f"[refresh_catalog] AVISO columna {col}: {exc}", flush=True)

    stats = refresh_catalog_db(args.db, fetched, target_host=target_host, replace_hosts=None)
    print(f"[refresh_catalog] DB actualizada: {stats}", flush=True)

    if args.with_live:
        from scripts import refresh_live  # noqa: E402

        refresh_live.main()
    live_fixed = refresh_live_posters(args.live, target_host=target_host, replace_hosts=None)
    print(f"[refresh_catalog] live_channels.json normalizados: {live_fixed}", flush=True)


if __name__ == "__main__":
    main()
