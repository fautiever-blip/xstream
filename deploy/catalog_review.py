"""Read-only Xstream catalogue review. Run with the origin application's Python."""
import argparse
import datetime as dt
import html
import json
import os
import sqlite3
import tempfile
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

MOVIE, SERIES, EPISODES, REVIEW = "Películas", "Series y temporadas", "Más episodios", "Posibles duplicados"


def normalized(name):
    return "".join(c for c in unicodedata.normalize("NFD", name.casefold()) if c.isalnum())


def number(value):
    return int(value) if str(value).isdigit() else None


def read_catalog(db):
    sql = """SELECT contentId, name, programType, substr(releaseTime,1,4),
             json_extract(item_json,'$.updateCount') FROM titles"""
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        base = {str(i): (n, kind, year, number(count)) for i, n, kind, year, count in conn.execute(sql)}
    if not base:
        raise ValueError("Catálogo base vacío")
    return base


def source_pages(directory):
    if directory:
        for path in sorted(directory.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            yield [dict(item, contentId=cid) for cid, item in data["items"].items()]
        return
    from app.resolver import portal_call

    for column in ("76177", "76178"):
        params = dict(columnId=column, language="es", pageNum=1, pageSize=500, audio="",
                      tags="", year="", originalCountry="", score="")
        response = portal_call("v3/filterByContent", params, timeout=30)
        items = response["assetList"]
        if len(items) != min(int(response["totalSize"]), params["pageSize"]):
            raise ValueError("Página incompleta")
        yield items


def combine(pages):
    rows = {}
    for items in pages:
        if not items:
            raise ValueError("Consulta vacía")
        for item in items:
            if not item.get("contentId") or not item.get("name") or item.get("programType") not in ("movie", "teleplay"):
                raise ValueError("Ficha incompleta o tipo no reconocido")
            key = str(item["contentId"])
            if key not in rows or (item.get("updateTime") or "") > (rows[key].get("updateTime") or ""):
                rows[key] = item
    if not rows:
        raise ValueError("Sin resultados")
    return rows


def compare(base, rows):
    names = defaultdict(list)
    for cid, (name, kind, year, _) in base.items():
        if name and year:
            names[normalized(name), kind, year].append(cid)
    changes = []
    for cid, item in rows.items():
        name, kind = item["name"], item["programType"]
        year = (item.get("releaseTime") or "")[:4]
        count = number(item.get("updateCount")) if kind == "teleplay" else None
        previous = None
        matches = []
        if cid in base:
            previous = base[cid][3]
            if kind != "teleplay" or base[cid][1] != kind or previous is None or count is None or count <= previous:
                continue
            group = EPISODES
        else:
            matches = names.get((normalized(name), kind, year), [])
            group = REVIEW if matches else MOVIE if kind == "movie" else SERIES
        changes.append(dict(group=group, name=name, year=year, cid=cid, old=previous, new=count,
                            date=(item.get("updateTime") or "")[:10], matches=matches))
    return sorted(changes, key=lambda r: (r["date"], r["name"]), reverse=True)


def report(base, rows, changes, scope):
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%d/%m/%Y · %H:%M UTC")
    counts = Counter(r["group"] for r in changes)
    additions = len(rows.keys() - base.keys())
    episodes = sum(r["new"] - r["old"] for r in changes if r["group"] == EPISODES)
    fmt = lambda n: f"{n:,}".replace(",", ".")
    esc = html.escape
    parts = ["""<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Xstream · Novedades</title>
<style>
*{box-sizing:border-box}body{background:#100d11;color:#fff;margin:auto;padding:4vw;max-width:1120px;font:16px/1.5 system-ui,sans-serif}
header,article{display:flex;align-items:center;justify-content:space-between;gap:14px}
header{flex-wrap:wrap}strong{font-size:26px;letter-spacing:-1px}strong b{color:#ff345d}
h1{font-size:clamp(32px,5vw,58px);letter-spacing:-.045em;line-height:1.08;margin-bottom:12px}
small,p{color:#c6bbc2}nav{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:10px;margin:26px 0}
a{padding:16px;background:#370e1b;color:white;text-decoration:none;border-radius:14px}a b{display:block;font-size:30px}
a:hover,a:focus{outline:2px solid white}input{font:inherit;color:inherit;background:#201b20;border:1px solid #77676e;padding:13px 16px;border-radius:12px;width:100%}
h2{margin:40px 0 10px;border-left:5px solid #d60836;padding-left:12px}
article{border-bottom:1px solid #352c34;padding:13px 0}article b{display:block}
article div:last-child{text-align:right;flex-shrink:0}article[hidden],section[hidden]{display:none}
em{font-style:normal;color:#ff7791}details{font-size:12px;color:#c6bbc2;overflow-wrap:anywhere;cursor:pointer}
</style><header><strong><b>X</b>stream</strong>""", f"<small>{stamp}</small></header>",
             "<h1>Novedades del catálogo</h1>",
             f"<p>{fmt(len(rows))} fichas consultadas y contrastadas con las {fmt(len(base))} del VPS. "
             f"{additions} identificadores nuevos y {episodes} episodios adicionales declarados en fichas conocidas.</p>",
             f"<p>{esc(scope)} La comparación es parcial. No comprueba reproducción ni identifica bajas. "
             "El catálogo publicado permanece intacto.</p><nav>"]
    groups = [MOVIE, SERIES, EPISODES, REVIEW]
    for index, group in enumerate(groups):
        parts.append(f'<a href="#g{index}"><b>{counts[group]}</b>{group}</a>')
    parts.append('</nav><input type="search" aria-label="Buscar título" placeholder="Buscar por título o identificador">')
    for index, group in enumerate(groups):
        parts.append(f'<section id="g{index}"><h2>{group}</h2>')
        if group == REVIEW:
            parts.append("<p>Coinciden el nombre normalizado, tipo y año con otra ficha del VPS. Revisa los identificadores antes de importar.</p>")
        if group == SERIES:
            parts.append("<p>Cada temporada puede tener su propia ficha.</p>")
        for r in changes:
            if r["group"] != group:
                continue
            info = ""
            if group == EPISODES:
                info = f'{r["old"]} → {r["new"]} <em>+{r["new"] - r["old"]}</em>'
            elif r["new"] is not None:
                info = f'{r["new"]} ep.'
            ids = esc(r["cid"])
            if r["matches"]:
                ids += "<br>En el VPS · " + esc(", ".join(r["matches"]))
            parts.append(f'<article><div><b>{esc(r["name"])}</b><small>{esc(r["year"])}</small>'
                         f'<details><summary>Identificadores</summary>{ids}</details></div>'
                         f'<div>{info}<br><small>{esc(r["date"])}</small></div></article>')
        parts.append("</section>")
    parts.append("""<script>
const norm=s=>s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
document.querySelector('input').oninput=e=>{
 const q=norm(e.target.value.trim());
 for(const section of document.querySelectorAll('section')){
  for(const row of section.querySelectorAll('article')) row.hidden=!norm(row.textContent).includes(q);
  section.hidden=!!q&&!section.querySelector('article:not([hidden])');
 }
}
</script></html>""")
    return "".join(parts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path("/opt/xstream/data/catalog.db"))
    parser.add_argument("--source-dir", type=Path, help="Respuestas locales ya normalizadas")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--scope", default="Primeras 500 fichas de cine y 500 de series, sin garantía de orden cronológico.")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".html" or args.output.resolve() == args.db.resolve():
        parser.error("Indica un archivo HTML independiente de la base de datos")
    base = read_catalog(args.db)
    rows = combine(source_pages(args.source_dir))
    changes = compare(base, rows)
    result = report(base, rows, changes, args.scope)
    with tempfile.NamedTemporaryFile(mode="w", dir=args.output.parent, encoding="utf-8", delete=False) as handle:
        handle.write(result)
    os.replace(handle.name, args.output)
    print(json.dumps(dict(base=len(base), checked=len(rows), changes=Counter(r["group"] for r in changes))))


if __name__ == "__main__":
    main()
