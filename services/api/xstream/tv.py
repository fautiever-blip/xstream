"""Native TV view models. Geometry uses the 1920 × 1080 Xstream design plane.
Only data and a closed set of actions travel over HTTPS. Clients own focus, video and input.
"""
import hmac
import io
import math
import os
import time
from functools import lru_cache
from typing import Literal

import qrcode
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import library, support, tv_media
from .accounts import account_context, hash_password, limit, no_store
from .protected_media import schedule_preload

router = APIRouter(prefix="/api/v1/tv")
WHITE, MUTED, PINK, RED = "FAFAFC", "B6B6C1", "FF365D", "D60836"
BG, SURFACE, WINE = "09090B", "19191E", "370E1B"
BOLD, SEMI, DISPLAY = "DMSans-Bold", "Sora-SemiBold", "Sora-Bold"
MENU = [
    ("Inicio", "house", "0202"),
    ("TV en vivo", "television-simple", "0201"),
    ("Películas", "film-slate", "0203"),
    ("Series", "film-strip", "0204"),
    ("Anime", "lightning", "0206"),
    ("Infantil", "baby", "0205"),
    ("Explorar", "compass", "0207"),
    ("Mi lista", "bookmark", "0807"),
    ("Ajustes", "gear", "0814"),
]
ACCOUNT = [
    ("Mi cuenta", "user-circle", "0801"),
    ("Membresía", "crown", "0802"),
    ("Pedidos", "receipt", "0804"),
    ("Mi lista", "bookmark", "0806"),
    ("Compartir", "share-network", "0810"),
    ("Control parental", "lock", "0812"),
    ("Reproducción", "monitor-play", "0814"),
    ("Ayuda", "lifebuoy", "0815"),
    ("Acerca de", "info", "0816"),
    ("Almacenamiento", "cube", "0817"),
]
TABS = {
    "0802": ["Planes", "Cupones"],
    "0804": ["Historial de pedidos", "Cambios"],
    "0806": ["Historial", "Favoritos", "Suscripciones", "Adultos"],
    "0810": ["TV", "Celular"],
}
PREFS = [
    ("Audio", "Español", "Inglés", "Portugués"),
    ("Subtítulos", "Sí", "No"),
    ("Idioma", "Español", "Inglés", "Portugués"),
    ("Tamaño", "Normal", "Grande", "Pequeño"),
    ("Estilo", "Blanco", "Amarillo", "Fondo negro"),
    ("Pantalla", "Normal", "16:9", "4:3"),
]
PLANS = [
    dict(id="individual", name="Individual", price="7.99", quality="HD · 720p", screens=1),
    dict(id="casa", name="Casa", price="12.99", quality="Full HD · 1080p", screens=2),
    dict(id="premium", name="Premium", price="16.99", quality="4K · HDR", screens=4),
]
SCHEMA = """
CREATE TABLE IF NOT EXISTS live_shelf (
 user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, channel TEXT,
 favorite INTEGER DEFAULT 0, watched INTEGER DEFAULT 0, PRIMARY KEY(user_id,channel));
CREATE TABLE IF NOT EXISTS tv_options (
 user_id INTEGER PRIMARY KEY REFERENCES users(id), pin TEXT, prefs TEXT DEFAULT '000000');
CREATE TABLE IF NOT EXISTS tv_resume (
 device INTEGER REFERENCES devices(id), content TEXT, episode INTEGER, PRIMARY KEY(device,content));
CREATE TABLE IF NOT EXISTS tv_feedback (
 id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), message TEXT, created INTEGER);
"""


class Track(BaseModel):
    name: str = Field(max_length=100)
    selected: bool = False


class View(BaseModel):
    tuned: str = Field(default="", pattern=r"^[a-f0-9]{0,64}$", exclude=True)
    client: int = Field(default=4, exclude=True)
    hevc: bool = Field(default=False, exclude=True)
    access: str = Field(default="", max_length=64, exclude=True)
    audio: list[Track] = Field(default_factory=list, max_length=128, exclude=True)
    subtitles: list[Track] = Field(default_factory=list, max_length=128, exclude=True)
    page: str = Field(default="0202", pattern=r"^\d{4}$")
    item: str = Field(default="", pattern=r"^[A-Za-z0-9_-]{0,128}$")
    offset: int = Field(default=0, ge=0, le=100000)
    q: str = Field(default="", max_length=60)
    episode: int = Field(default=1, ge=1, le=10000)
    section: str = Field(default="0202", pattern=r"^02[0-9]{2}$")
    origin: str = Field(default="", pattern=r"^\d{0,4}$")


class Change(BaseModel):
    kind: Literal["channel", "pin", "unlock", "pref", "favorite", "clear", "read", "progress", "feedback"]
    value: str = Field(default="", max_length=400)
    item: str = Field(default="", pattern=r"^[A-Za-z0-9_-]{0,128}$")
    episode: int = Field(default=1, ge=1, le=10000)
    position: int = Field(default=0, ge=0, le=86400)
    duration: int = Field(default=0, ge=0, le=86400)
    codec: str | None = Field(default=None, max_length=20)
    startup_ms: int | None = Field(default=None, ge=0, le=600000)
    app: str | None = Field(default=None, max_length=40)


def device(request):
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        return request.app.state.store.device(auth[7:])


@router.post("/change")
def change(data: Change, request: Request):
    user = device(request)
    if "authorization" not in request.headers and data.kind in ("pin", "pref", "read"):
        user = account_context(request)
    if not user:
        raise HTTPException(401, "Vincula tu televisor")
    store, uid = request.app.state.store, user["user_id"]
    val = data.value
    if data.kind == "channel":
        entry = getattr(request.app.state, "guide", {}).get(val)
        if not entry or entry["restricted"]:
            raise HTTPException(404, "Canal no disponible")
        with store.db() as db:
            db.execute("""INSERT INTO live_shelf(user_id,channel,favorite) VALUES(?,?,1)
                          ON CONFLICT(user_id,channel) DO UPDATE SET favorite=1-favorite""", (uid, val))
            present = db.execute("SELECT favorite FROM live_shelf WHERE user_id=? AND channel=?", (uid,val)).fetchone()[0]
        return no_store({"message": "Canal favorito" if present else "Eliminado de favoritos"})
    if data.kind in ("pin", "unlock", "pref"):
        limit(
            request, "pref" if data.kind == "pref" else "pin-" + str(uid), 100 if data.kind == "pref" else 8
        )
        saved = typed = None
        if data.kind != "pref":
            if len(val) != 4 or not val.isascii() or not val.isdigit():
                raise HTTPException(422, "Escribe cuatro dígitos")
            with store.db() as db:
                row = db.execute("SELECT pin FROM tv_options WHERE user_id=?", (uid,)).fetchone()
            saved = row and row["pin"]
            if not saved and data.kind == "unlock":
                raise HTTPException(403, "Primero crea un PIN en Control parental")
            typed = hash_password(val, bytes.fromhex(saved.split(":")[0]) if saved else None)
            if saved and not hmac.compare_digest(saved, typed):
                raise HTTPException(403, "PIN incorrecto")
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO tv_options(user_id) VALUES(?)", (uid,))
            opts = db.execute("SELECT * FROM tv_options WHERE user_id=?", (uid,)).fetchone()
            if data.kind == "pref":
                if (
                    len(val) != 2
                    or not val.isascii()
                    or not val.isdigit()
                    or int(val[0]) >= len(PREFS)
                    or int(val[1]) >= len(PREFS[int(val[0])]) - 1
                ):
                    raise HTTPException(422, "Preferencia no disponible")
                a = list(opts["prefs"])
                a[int(val[0])] = val[1]
                db.execute("UPDATE tv_options SET prefs=? WHERE user_id=?", ("".join(a), uid))
                return no_store({"message": "Preferencia guardada"})
            if opts["pin"] != saved:
                raise HTTPException(409, "El PIN acaba de cambiar. Inténtalo de nuevo.")
            if saved:
                if data.kind == "pin":
                    db.execute("DELETE FROM tv_private WHERE device_id IN (SELECT id FROM devices WHERE user_id=?)", (uid,))
                    db.execute("UPDATE tv_options SET pin=NULL WHERE user_id=?", (uid,))
                    return no_store({"message": "PIN eliminado. Puedes crear otro."})
                access = tv_media.grant_private(db, user["id"])
                return no_store({"message": "PIN verificado", "access": access})
            db.execute("UPDATE tv_options SET pin=? WHERE user_id=?", (typed, uid))
            return no_store({"message": "PIN guardado"})
    if data.kind in ("favorite", "progress"):
        cat = request.app.state.catalog
        item = cat.get_item(data.item) if cat else None
        if not item:
            raise HTTPException(404, "Título no disponible")
        if data.kind == "favorite":
            present = library.save(store, uid, data.item)
            return no_store({"message": "En mi lista" if present else "Eliminado de mi lista"})
        library.progress(store, uid, data.item, data.episode, data.position * 1000, data.duration * 1000)
    elif data.kind == "read":
        store.notifications_read(uid)
    elif data.kind == "clear":
        library.clear(store, uid)
    elif data.kind == "feedback":
        limit(request, "tv-feedback", 6)
        context = support.Context(
            content=data.item, episode=data.episode if "episode" in data.model_fields_set else None,
            codec=data.codec, startup_ms=data.startup_ms, app=data.app)
        support.save(request.app.state, uid, context, reason=val, device=user)
        return no_store({"message": support.SENT})
    return no_store({"message": "Listo"})


@router.get("/plans")
def plans():
    return no_store({"items": PLANS})


@router.get("/share.png")
def share(plan: str = ""):
    if plan and not any(p["id"] == plan for p in PLANS):
        raise HTTPException(404, "Plan no disponible")
    origin = os.getenv("XSTREAM_PWA_ORIGIN", "https://ogcorps.com").rstrip("/")
    buf = io.BytesIO()
    qrcode.make(origin + ("/suscripcion.html#/pago/" + plan if plan else "/")).save(buf, format="PNG")
    return Response(buf.getvalue(), media_type="image/png")


from urllib.parse import urlparse, urlunparse


_IMAGE_CDN_HOST = os.getenv("XSTREAM_IMAGE_CDN_HOST", "cftpbe.39114gi1.com")
_DEAD_IMAGE_HOSTS = frozenset({
    "dio3ka.lpsyujwj.xyz",
    "jhxdvb.o8za4kpx.xyz",
    "sqacjy.s5lm5aydc.xyz",
    "hbyyqx.qtg20rybb.xyz",
    "sekrdq.x81niayvk.xyz",
    "fdfkds.ywmn7882.xyz",
    "ijvnso.zwg6105rs.us",
    "opqrstuv.c45n23v72.com",
    "xwzhnb.rcmjloxuz.com",
    "yzabcdef.3rj3dvc2b.com",
    "udskgr.zzux45id.xyz",
})


def normalize_poster_url(url: str) -> str:
    if not isinstance(url, str):
        return ""
    clean = url.strip()
    if not clean:
        return ""
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    if "/public/images/" in parsed.path and parsed.netloc.lower() in _DEAD_IMAGE_HOSTS:
        return urlunparse(("https", _IMAGE_CDN_HOST, parsed.path, "", parsed.query, ""))
    if parsed.scheme == "http":
        return urlunparse(("https", parsed.netloc, parsed.path, "", parsed.query, ""))
    return clean


def art(item, wide=False):
    for kind in ("stage", "poster", "icon") if wide else ("icon", "poster", "stage"):
        for p in item.get("posterList") or []:
            url = normalize_poster_url(p.get("fileUrl") or "")
            if p.get("fileType") == kind and url.startswith("https://"):
                return url
    return ""


def _with_art(items):
    good = [a for a in items if art(a)]
    return good if good else items


def go(page, op="go", **kw):
    return {"op": op, "state": {"page": page, **kw}}


def change_action(kind, value=""):
    return {"op": "change", "kind": kind, "value": value}


BACK = {"op": "back"}
LINK = {"op": "link"}
ARROWS = "left", "right", "up", "down"


@lru_cache(maxsize=256)
def jumps(layout, active):
    """A qué botón salta cada flecha del mando que no venga ya fijada: al más cercano hacia ese lado.

    Los botones se llaman por su sitio ("key3", "channel0") y no por su contenido, así que las mismas
    disposiciones se repiten en todas las peticiones y basta con calcular cada una la primera vez."""
    names = {b[0] for b in layout}
    others = [b[:5] for b in layout if not b[0].startswith("nav")]
    result = []
    for own, x, y, w, h, *fixed in layout:
        near = {arrow: [] for arrow in ARROWS}
        for name, xx, yy, ww, hh in others:
            u, v = xx - x + (ww - w) / 2, yy - y + (hh - h) / 2
            du, dv, touching = abs(u), abs(v), (h + hh) / 2
            if u and dv < touching:
                near["right" if u > 0 else "left"].append((du + dv * 0.6, name))
            if v and dv >= touching - 2:
                score = dv + du * 0.6 + (300 if du > (w + ww) / 2 else 0)
                near["down" if v > 0 else "up"].append((score, name))
        found = {}
        for arrow, dest in zip(ARROWS, fixed):
            if dest in names or dest.startswith("@"):
                continue
            target = min(near[arrow])[1] if near[arrow] else active if arrow == "left" else ""
            found[arrow] = target if target in names else own
        result.append(found)
    return result


class Screen:
    def __init__(self, app, state, account, live):
        self.app, self.s, self.user, self.live = app, state, account, live
        self.page = state.page
        self.nodes = []
        self.controls = []
        self.focus = ""
        self.shift = 0
        self.cat = app.catalog
        self.thumbs = getattr(app, "thumbs", None)
        self.prefs = "000000"
        self.pin = False
        self.resume = 0
        self.last_episode = 1
        self.unread = False
        with app.store.db() as db:
            self.hidden = frozenset(
                x[0] for x in db.execute("SELECT content_id FROM catalog_overrides WHERE hidden=1")
            )
            if account:
                opts = db.execute(
                    "SELECT * FROM tv_options WHERE user_id=?", (account["user_id"],)
                ).fetchone()
                if opts:
                    self.prefs, self.pin = opts["prefs"], bool(opts["pin"])
                self.unread = db.execute("SELECT 1 FROM notifications WHERE user_id=? AND read=0 LIMIT 1",
                                         (account["user_id"],)).fetchone() is not None
                pos = db.execute(
                    """SELECT position_ms,duration_ms,episode FROM account_progress
                    WHERE user_id=? AND content=? AND updated>=?""",
                    (account["user_id"], state.item, int(time.time()) - 90 * 86400),
                ).fetchone()
                if pos and pos[0] > 5000 and pos[0] + 5000 < pos[1]:
                    self.resume = pos[0] // 1000
                    self.last_episode = pos[2] or 1
        self.item = self.lookup(state.item) if state.page not in ("1201", "1202") else {}
        self.series = self.item.get("programType") == "teleplay"
        self.count = (
            min(10000, max(1, int(self.item.get("updateCount") or self.item.get("volumnCount") or 1)))
            if self.series
            else 1
        )

    def lookup(self, key):
        return (self.cat.get_item(key) or {}) if self.cat and key and key not in self.hidden else {}

    def state(self, page, op="go", **args):
        return go(page, op, **{**self.s.model_dump(exclude={"page"}), **args})

    def rect(self, x, y, w, h, color):
        self.nodes.append(["box", x, y, w, h, color])

    def image(self, x, y, w, h, src):
        if src:
            self.nodes.append(["image", x, y, w, h, src])

    def picture(self, x, y, w, h, src):
        """Arte del catálogo, en miniatura si ya está hecha."""
        self.image(x, y, w, h, self.thumbs.url(src, w, h) if self.thumbs else src)

    def label(self, x, y, w, h, value, size=27, color=WHITE, font="DMSans-Medium", align="left"):
        self.nodes.append(["label", x, y, w, h, str(value or ""), size, color, font, align])

    def title(self, x, y, w, t):
        self.image(x, y + 9, 9, 30, "slash")
        self.label(x + 27, y, w - 27, 48, t, 36, WHITE, SEMI)

    def hit(self, k, x, y, w, h, a, **edges):
        self.controls.append({"id": k, "box": [x, y, w, h], "action": a, "edges": edges})
        if not self.focus:
            self.focus = k

    def button(self, k, x, y, w, h, t, a, ic="", selected=False, size=29, **edges):
        self.rect(x, y, w, h, WINE if selected else "25252D")
        pad = 0
        if ic:
            side = min(39, h - 12)
            self.image(x + 15, y + (h - side) // 2, side, side, ic)
            pad = side + 12
        self.label(
            x + pad + 4,
            y,
            w - pad - 8,
            h,
            ("✓ " if selected else "") + t,
            size,
            WHITE,
            "DMSans-SemiBold",
            "center",
        )
        self.hit(k, x, y, w, h, a, **edges)

    def modal(self, t, x=435, y=321, w=1050, h=438):
        self.controls = []
        self.focus = ""
        self.rect(0, 0, 1920, 1080, "030305CC")
        self.rect(x, y, w, h, SURFACE)
        self.rect(x, y, w, 6, RED)
        self.label(x + 48, y + 39, w - 96, 60, t, 39, WHITE, DISPLAY)

    def message(self, t, body, action=BACK, caption="Volver"):
        self.modal(t)
        self.label(483, 444, 948, 117, body, 29, MUTED)
        self.button("close", 483, 601, 450, 84, caption, action)

    def rail(self, active, account=False):
        self.image(132, 91, 240, 61, "logo")
        for i, (name, icon, page) in enumerate(ACCOUNT if account else MENU):
            y = 198 + i * 78 if account else 207 + i * 84 + (12 if i == 8 else 0)
            w = 375 if account else 285
            if active == page:
                self.rect(105, y, w, 72, WINE)
                self.rect(105, y, 6, 72, RED)
            self.image(133, y + 14, 45, 45, icon + ("-active" if page == active else ""))
            self.label(
                198,
                y,
                w - 93,
                72,
                name,
                28 if account else 30,
                WHITE if active == page else "CBCBD3",
                BOLD if active == page else "DMSans-Medium",
            )
            self.hit(
                "nav" + str(i),
                105,
                y,
                w,
                72,
                go(page, "replace" if account else "home" if i < 7 else "go"),
                up="nav" + str(max(0, i - 1)),
                down="nav" + str(min(9 if account else 8, i + 1)),
                right="@ok",
            )
            if active == page:
                self.active = "nav" + str(i)

    def tools(self):
        for i, (x, ic, target) in enumerate(
            [
                (1080, "magnifying-glass", "0701"),
                (1296, "clock-counter-clockwise", "0806"),
                (1395, "bell", "1001"),
                (1494, "avatar", "0801"),
            ]
        ):
            sz = 60 if i == 3 else 42
            self.image(x + (72 - sz) // 2, 122 - sz // 2, sz, sz, ic)
            self.hit("tool" + str(i), x, 86, 186 if i == 0 else 72, 72, go(target), down="@last")
        if self.unread:
            self.label(1443, 92, 30, 30, "●", 23, PINK)
        self.label(1143, 86, 125, 72, "Buscar", 29, WHITE, BOLD)
        self.label(1600, 98, 128, 48, "@clock", 36, WHITE, BOLD, "right")

    def listing(self, page, limit=13, offset=0, q=""):
        if not self.cat:
            return [], 0
        kind = {"0203": "movie", "0204": "teleplay", "0501": "teleplay"}.get(page, "all")
        genre = {"0206": "Animation", "0205": "Family"}.get(page)
        sort = "score" if page == "0207" else "recent"
        args = (q, kind, sort, limit, offset, genre, None, self.hidden)
        return (self.cat.search if q else self.app.catalog_page)(*args)

    def card(self, k, x, y, w, h, a, mode="", **edges):
        self.rect(x, y, w, h, SURFACE)
        self.picture(x, y, w, h, art(a, bool(mode)))
        name = a.get("name", "")
        if mode:
            hero = mode == "hero"
            self.image(x, y, w, h, "gradient")
            self.label(
                x + (30 if hero else 17),
                y + h - (116 if hero else 58),
                w - (60 if hero else 34),
                63 if hero else 48,
                name,
                46 if hero else 27,
                WHITE,
                DISPLAY if hero else SEMI,
            )
            if hero:
                meta = "Serie" if a.get("programType") == "teleplay" else "Película"
                self.image(x + 30, y + h - 53, 30, 30, "star-active")
                self.label(
                    x + 72,
                    y + h - 60,
                    w - 84,
                    45,
                    f"{a.get('score') or '—'}   ·   {meta}   ·   {str(a.get('releaseTime') or '')[:4]}",
                    27,
                )
        elif not art(a):
            self.label(x + 10, y, w - 20, h, name)
        key = a["contentId"]
        detail = go("0502" if a.get("programType") == "teleplay" else "0401", item=key)
        self.hit(k, x, y, w, h, detail, **edges)

    def home(self):
        p = self.page
        self.rail("0204" if p == "0501" else p)
        self.tools()
        if p == "0201":
            return self.guide()
        items, total = self.listing(p, 18 if p == "0207" else 13)
        items = _with_art(items)[:13]
        special = p in ("0205", "0207")
        for i, a in enumerate(items):
            if special and i < 3:
                x, y, w, h = (438, 204, 840, 474) if i == 0 else (1302, 204 + 249 * (i - 1), 504, 225)
                self.card(
                    "hero" + str(i),
                    x,
                    y,
                    w,
                    h,
                    a,
                    "hero" if not i else "mini",
                    up="hero1" if i == 2 else "tool0",
                    down=("post0", "hero2", "all")[i],
                )
            elif not special and i < 2:
                self.card(
                    "hero" + str(i),
                    438 + i * 696,
                    204,
                    672,
                    378,
                    a,
                    "hero",
                    down="mini" + str(2 * i),
                    up="tool0",
                )
            elif not special and i < 6:
                self.card(
                    "mini" + str(i - 2),
                    438 + 348 * (i - 2),
                    606,
                    324,
                    183,
                    a,
                    "mini",
                    up="hero" + str((i - 2) // 2),
                    down="all" if i == 5 else "post" + str((i - 2) * 2),
                )
            else:
                j = i - (3 if special else 6)
                if j < 7:
                    self.card(
                        "post" + str(j),
                        438 + j * 198,
                        777 if special else 882,
                        180,
                        255,
                        a,
                        up="all" if j >= 5 else "hero0" if special else "mini" + str(j // 2),
                    )
        cy = 708 if special else 813
        self.title(
            438,
            cy,
            990,
            {
                "0202": "Tendencias de hoy",
                "0203": "Éxitos de taquilla",
                "0204": "Series imprescindibles",
                "0205": "Para ver en familia",
                "0206": "Héroes en acción",
            }.get(p, "Selección de la semana"),
        )
        target = {"0205": "0601", "0206": "0602", "0207": "0603", "0204": "0501"}.get(p, "1002")
        self.label(1500, cy, 188, 48, "Ver todo", 28, WHITE, BOLD, "right")
        self.image(1701, cy + 10, 30, 30, "caret-right")
        self.hit(
            "all", 1500, cy, 231, 48, go(target, section=p), up="hero2" if special else "mini3", down="post6"
        )
        self.focus = "hero0" if items else "all"
        self.shift = 210

    def grid(self):
        page = {"0601": "0205", "0602": "0206", "0603": "0207"}.get(self.page, self.s.section)
        self.image(132, 91, 240, 61, "logo")
        items, total = self.listing(page, 20 if page == "0603" else 14, self.s.offset)
        items = _with_art(items)[:14]
        self.title(438, 98, 798, next((n for n, _, p in MENU if p == page), "Explorar"))
        for i, a in enumerate(items):
            self.card("grid" + str(i), 192 + (i % 7) * 222, 213 + (i // 7) * 382, 204, 306, a)
        self.pagination(total, 14, 1254, 91)
        if not items:
            self.message("Sin resultados", "Vuelve al catálogo y elige otra colección.")

    def pagination(self, total, size, x, y):
        off = self.s.offset
        if off:
            self.button(
                "prev", x, y, 216, 66, "Anterior", self.state(self.page, "replace", offset=max(0, off - size))
            )
        if total > off + size:
            self.button(
                "next", x + 237, y, 225, 66, "Siguiente", self.state(self.page, "replace", offset=off + size)
            )

    def stream_action(self, item, kind):
        if not self.user:
            return LINK
        if self.s.client < 5:
            return go("0301", q="update")
        key = item["contentId"] if kind == "adult" else item.get("channelKey", "")
        return {"op": "play", "stream": kind, "item": key, "episode": 1, "start": 0,
                "name": item.get("name") or "Xstream"}

    def guide(self):
        if self.s.client >= 6 and self.page != "0301":
            from .tv_live import draw_guide
            return draw_guide(self)
        if self.page == "0301":
            return self.message("TV en vivo", "Actualiza Xstream TV para reproducir canales en directo.")
        items = self.live.get("items", [])
        if not items:
            return self.message("TV en vivo", "Guía temporalmente no disponible.")
        full = self.page == "0302"
        total = self.live.get("total", 0)
        if full:
            self.title(132, 103, 1100, f"Canales en vivo · {total}")
            self.button("locked", 1350, 93, 426, 72, "Área privada", go("0809"), "lock")
        else:
            self.rect(438, 204, 936, 527, SURFACE)
            self.image(666, 327, 480, 122, "logo")
            self.label(471, 573, 870, 57, f"{total} canales en vivo", 39, WHITE, DISPLAY)
            self.label(471, 648, 870, 48, "OK para abrir la guía completa", 27, MUTED)
            self.hit("guide", 438, 204, 936, 527, go("0302"), right="channel0", up="tool0")
            self.title(438, 777, 915, "Explorar canales")
        for i, item in enumerate(items[:21 if full else 7]):
            x = 132 + 555 * (i // 7) if full else 1398
            self.button("channel" + str(i), x, 204 + i % 7 * (90 if full else 75),
                        528 if full else 408, 72 if full else 66, item.get("name") or "Canal",
                        self.stream_action(item, "live"), "broadcast", size=24)
        self.pagination(total, 21 if full else 7, 750 if full else 438, 873)
        if full:
            self.label(132, 873, 480, 66, f"{self.s.offset + 1} – {self.s.offset + len(items)} de {total}", 27, MUTED)
        self.focus = "channel0" if full else "guide"

    def private(self):
        if not tv_media.check_private(self.app.store, self.user, self.s.access):
            return self.message("Área bloqueada", "Verifica el PIN para continuar.",
                                go("0809", "replace") if self.user else LINK, "Verificar PIN" if self.user else "Vincular TV")
        movies = self.page == "1201"
        self.image(132, 90, 240, 61, "logo")
        self.title(441, 96, 780, "Área privada · 18+")
        self.button("lock", 1380, 81, 390, 78, "Bloquear y salir", BACK, "lock")
        self.button("films", 132, 201, 387, 72, "Películas", go("1201", "replace"), "film-slate", selected=movies)
        self.button("channels", 543, 201, 387, 72, "TV en vivo", go("1202", "replace"), "broadcast", selected=not movies)
        size = 12 if movies else 18
        if movies:
            items, total = self.cat.private_page(self.s.offset, size, self.hidden) if self.cat else ([], 0)
        else:
            items, total = self.live.get("items", []), self.live.get("total", 0)
        self.label(1122, 201, 648, 72, f"{total} " + ("títulos" if movies else "canales"), 27, MUTED, BOLD, "right")
        for i, item in enumerate(items):
            act = self.stream_action(item, "adult" if movies else "live")
            if movies:
                x, y = 132 + (i % 6) * 278, 307 + (i // 6) * 294
                self.rect(x, y, 249, 222, SURFACE)
                self.image(x, y, 249, 222, art(item))
                self.label(x, y + 228, 249, 45, item.get("name"), 23, WHITE, SEMI)
                self.hit("private" + str(i), x, y, 249, 222, act)
            else:
                self.button("private" + str(i), 132 + (i // 6) * 555, 312 + (i % 6) * 90, 528, 72,
                            item.get("name") or "Canal", act, "broadcast", size=24)
        if not items:
            self.label(132, 414, 1500, 90, "Sin contenido disponible en este momento.", 30, MUTED)
        self.pagination(total, size, 1308, 917)
        self.focus = "private0" if items else "films" if movies else "channels"

    def search(self):
        self.image(132, 91, 240, 61, "logo")
        self.rect(132, 206, 522, 81, SURFACE)
        self.label(156, 206, 474, 81, self.s.q or "Título o reparto", 30)
        self.rect(132, 284, 522, 3, PINK)
        numbers = self.page == "0704"
        self.button(
            "abc",
            132,
            322,
            166,
            69,
            "ABC" if numbers else "123",
            self.state("0701" if numbers else "0704", "replace"),
        )
        self.button("erase", 310, 322, 166, 69, "Borrar", {"op": "edit", "value": "erase"})
        self.button("clear", 488, 322, 166, 69, "Limpiar", {"op": "edit", "value": "clear"})
        for i, c in enumerate("1234567890" if numbers else "ABCDEFGHIJKLMNÑOPQRSTUVWXYZ"):
            self.button(
                "key" + str(i), 132 + 76 * (i % 7), 420 + 83 * (i // 7), 66, 69, c, {"op": "edit", "value": c}
            )
        self.button("space", 132, 774, 252, 72, "Espacio", {"op": "edit", "value": " "})
        self.button("search", 402, 774, 252, 72, "Buscar", self.state("0702", "replace"), "magnifying-glass")
        self.button("feedback", 132, 888, 522, 75, "Reportar un problema", go("0705"), "chat-text")
        self.title(720, 106, 680, "Resultados" if self.s.q else "Búsquedas populares")
        items, total = self.listing("0202", 10, self.s.offset, self.s.q.strip())
        self.pagination(total, 10, 1340, 96)
        for i, a in enumerate(items):
            x, y = 720 + i % 5 * 209, 210 + i // 5 * 392
            self.card("result" + str(i), x, y, 189, 284, a)
            self.label(x, y + 294, 189, 45, a["name"], 24)
        if not items:
            self.label(720, 390, 903, 72, "Sin resultados. Prueba con otro título.")
        self.focus = "result0" if self.page == "0702" and items else "key0"

    def report(self):
        """Elegir un motivo lo envía. Lo dibuja el servidor: sirve también en las apps ya instaladas."""
        sent = False
        if self.user:
            with self.app.store.db() as db:
                sent = support.just_sent(db, self.user["id"])
        if sent:
            return self.message("Reporte enviado", "Gracias por avisar. Verás la respuesta en Notificaciones.", BACK, "Cerrar")
        self.modal("Reportar un problema", 465, 112, 990, 856)
        if not self.user:
            self.image(774, 255, 372, 372, "/api/v1/tv/share.png")
            self.label(510, 645, 900, 87, "Abre Mi cuenta · Ayuda en tu celular.", 29, WHITE, BOLD, "center")
            self.button("close", 783, 798, 354, 81, "Cerrar", BACK)
            return
        content, episode = support.last_watched(self.app, self.user["id"])
        title, episode = support.describe(self.app, content, episode)
        about = "Sobre lo último que abriste: " + title + (f" · Episodio {episode}" if episode else "") if title else "¿Qué ha pasado?"
        self.label(513, 217, 894, 48, about, 27, MUTED)
        for i, reason in enumerate(support.REASONS):
            self.button("reason" + str(i), 513, 288 + 93 * i, 543, 78, reason, change_action("feedback", reason))
        self.image(1110, 288, 297, 297, "/api/v1/tv/share.png")
        self.label(1095, 600, 327, 138, "Para escribirlo, abre Mi cuenta · Ayuda en tu celular.", 25, MUTED, "DMSans-Medium", "center")
        self.button("close", 783, 813, 354, 81, "Cerrar", BACK)
        self.focus = "reason0"

    def play(self, ep=1, start=0):
        if not self.user:
            return LINK
        return {"op": "play", "item": self.s.item, "episode": ep, "start": start, "name": self.item["name"]}

    def detail(self):
        a, p = self.item, self.page
        if not a:
            return self.message("Título no disponible", "Regresa al catálogo para elegir otro.")
        self.label(192, 106, 603, 70, a.get("name"), 52, WHITE, DISPLAY)
        self.image(802, 123, 36, 36, "star-active")
        self.label(849, 110, 96, 62, a.get("score") or "—", 33, WHITE, BOLD)
        desc = a.get("description") or a.get("viewPoint") or "Sin descripción disponible."
        self.label(
            192,
            183,
            715,
            39,
            "   ·   ".join(
                str(n)
                for n in (
                    str(a.get("releaseTime") or "")[:4],
                    a.get("originalCountry"),
                    "Serie" if self.series else "Película",
                )
                if n
            ),
            27,
            MUTED,
        )
        self.label(192, 236, 711, 45, str(a.get("tags") or "").replace(",", "  ·  "), 25)
        for i, (label, key) in enumerate([("Dirección", "director"), ("Reparto", "actorDisplay")]):
            self.label(192, 300 + 49 * i, 144, 39, label, 26, WHITE, BOLD)
            self.label(336, 300 + 49 * i, 570, 39, a.get(key) or "Sin datos", 26, MUTED)
        self.label(192, 399, 710, 100, desc, 26)
        self.rect(770, 470, 153, 54, BG)
        self.label(775, 470, 130, 48, "Más ›", 27, PINK, BOLD, "right")
        self.hit(
            "more",
            770,
            470,
            142,
            48,
            self.state("0505" if self.series else "0414"),
            down="play",
            right="preview",
        )
        self.picture(960, 96, 768, 432, art(a, True))
        self.image(1488, 120, 216, 55, "logo")
        self.hit("preview", 960, 96, 768, 432, self.state("0402"), left="more", down="res")
        saved = self.user and self.s.item in library.saved(self.app.store, self.user["user_id"])
        ep = min(self.s.episode, self.count)
        start = self.state("0901") if self.resume else self.play(ep)
        for i, (key, t, ic, act) in enumerate(
            [
                ("play", "Pantalla completa", "corners-out", start),
                ("lang", "Idioma", "subtitles", self.state("0411")),
                ("res", "Resolución", "arrows-down-up", self.state("0412")),
                (
                    "fav",
                    "En mi lista" if saved else "Favorito",
                    "star-active" if saved else "star",
                    change_action("favorite") if self.user else LINK,
                ),
            ]
        ):
            self.button(
                key,
                192 + i * 387,
                543,
                366,
                69,
                t,
                act,
                ic,
                size=27,
                up="more" if i < 2 else "preview",
                down="seasons" if self.series else "rec" + str(i * 2),
            )
        self.focus = "play"
        if self.series:
            self.button(
                "seasons",
                192,
                654,
                345,
                66,
                "Episodios",
                self.state("0503"),
                "caret-down",
                up="play",
                down="ep0",
            )
            self.label(570, 665, 760, 45, str(self.count) + " episodios disponibles", 27, MUTED)
            self.episodes(747)
            self.shift = 216
        y = 855 if self.series else 627
        self.title(192, y, 993, "Quizás te guste")
        recs, _ = self.listing("0204" if self.series else "0203", 10)
        recs = [b for b in _with_art(recs) if b["contentId"] != self.s.item]
        for i, b in enumerate(recs[:7]):
            x = 192 + i * 213
            self.card(
                "rec" + str(i),
                x,
                y + 57,
                177,
                249,
                b,
                up="ep" + str(min(i, self.count - 1))
                if self.series
                else ["play", "lang", "res", "fav"][(i + 1) // 2],
            )
            self.label(x, y + 312, 177, 38, b["name"], 23, MUTED, "DMSans-Medium", "center")
        if p in ("0414", "0505"):
            self.modal(a["name"], 300, 150, 1320, 780)
            self.label(
                348,
                264,
                1224,
                95,
                str(a.get("director") or "") + "   ·   " + str(a.get("actorDisplay") or ""),
                28,
                MUTED,
            )
            self.label(348, 389, 1224, 365, desc, 30)
            self.button("close", 348, 795, 282, 78, "Cerrar", BACK, "x")
        elif p == "0402":
            self.modal(a["name"], 318, 120, 1284, 840)
            self.picture(366, 222, 1188, 612, art(a, True))
            self.button("close", 366, 855, 492, 75, "Cerrar vista previa", BACK)
        elif p == "0503":
            self.modal("Elegir episodios", 450, 204, 1020, 675)
            group = self.s.offset // 45 * 45
            for i, n in enumerate(range(group, min(group + 45, self.count), 9)):
                self.button(
                    "group" + str(i),
                    498,
                    317 + 84 * i,
                    924,
                    69,
                    f"Episodios {n+1} – {min(n+9,self.count)}",
                    self.state("0504", "reset", offset=n, episode=n + 1),
                )
            if group:
                self.button(
                    "prev", 498, 757, 366, 72, "Anteriores", self.state("0503", "replace", offset=group - 45)
                )
            if group + 45 < self.count:
                self.button(
                    "next", 1038, 757, 384, 72, "Siguientes", self.state("0503", "replace", offset=group + 45)
                )
        elif p == "0504":
            self.focus = "ep0"
        elif p == "0901":
            self.modal("Continuar viendo")
            self.label(483, 453, 942, 66, f"{a['name']}   ·   {self.resume//60}:{self.resume%60:02}")
            self.button("restart", 483, 591, 447, 90, "Desde el inicio", self.play(ep), "rewind")
            self.button(
                "resume", 954, 591, 483, 90, "Continuar", self.play(self.last_episode, self.resume), "play"
            )
            self.focus = "resume"
        elif p == "0412":
            self.modal("Resolución")
            perfil = "HEVC directo · H.264" if self.s.hevc else "H.264"
            self.label(483, 450, 930, 84, f"Perfil disponible del servidor   ·   {perfil}")
            self.button("hd", 483, 579, 465, 90, "720p HD", BACK, selected=True)
        elif p == "0411":
            self.message("Audio y subtítulos", "Inicia el vídeo y abre Idioma para ver las pistas de este título.",
                         self.play(ep), "Reproducir")

    def episodes(self, y):
        for i, n in enumerate(range(self.s.offset, min(self.count, self.s.offset + 9))):
            self.button(
                "ep" + str(i),
                192 + i * 171,
                y,
                150,
                72,
                str(n + 1),
                self.play(n + 1),
                selected=n + 1 == self.s.episode,
                up="seasons",
            )

    def tracks(self):
        self.modal("Audio y subtítulos", 333, 108, 1254, 864)
        total = 0
        for column, (kind, title, tracks) in enumerate([
            ("audio", "Audio", self.s.audio), ("subtitles", "Subtítulos", self.s.subtitles)
        ]):
            x = 390 + column * 588
            self.label(x, 238, 543, 54, title, 29, WHITE, BOLD)
            choices = list(enumerate(tracks))
            if column == 1 and tracks:
                choices.insert(0, (-1, Track(name="Desactivados", selected=not any(t.selected for t in tracks))))
            total = max(total, len(choices))
            if not choices:
                self.label(x, 318, 543, 75, "Sin pistas disponibles", 26, MUTED)
            for row, (index, track) in enumerate(choices[self.s.offset:self.s.offset + 6]):
                self.button(kind + str(index), x, 309 + 84 * row, 543, 69, track.name,
                            {"op": "track", "kind": kind, "index": index}, selected=track.selected, size=26)
        self.button("done", 390, 852, 330, 72, "Listo", {"op": "resume"} if self.s.client >= 5 else BACK, "check")
        self.pagination(total, 6, 1062, 855)

    def options(self):
        x, y = 528, 267
        for r, n in enumerate([5, 0, 1, 2, 3, 4]):
            t, *items = PREFS[n]
            self.label(x, y + r * 100, 237, 76, t, 27, WHITE, BOLD)
            for i, val in enumerate(items):
                self.button(
                    f"opt{n}-{i}",
                    x + 252 + i * 294,
                    y + r * 100,
                    276,
                    76,
                    val,
                    change_action("pref", str(n) + str(i)) if self.user else LINK,
                    selected=int(self.prefs[n]) == i,
                    size=26,
                )
        self.button("done", x, 889, 270, 78, "Listo", BACK, "check")
        self.focus = "opt5-0"

    def player(self):
        p = self.page
        if p in ("0409", "0509"):
            return self.tracks()
        if p == "0508":
            self.rect(0, 636, 1920, 444, "09090BEF")
            self.title(192, 708, 876, "Elegir episodio")
            self.episodes(807)
            self.pagination(self.count, 9, 1227, 695)
            return
        if p in ("0403", "0404", "0407"):
            n = ["0403", "0404", "0407"].index(p)
            self.message(
                ["Maneja el reproductor", "Resolución de vídeo", "Audio y subtítulos"][n],
                [
                    "Usa el mando para pausar y buscar. Abre Idioma para cambiar las pistas.",
                    "El servidor transmite HLS en HD. La disponibilidad depende del título.",
                    "Idioma muestra las pistas que el reproductor reconoce en este vídeo.",
                ][n],
                self.state(["0404", "0407", "0408"][n], "replace"),
                "Entendido" if n == 2 else "Siguiente",
            )
            return
        self.rect(0, 634, 1920, 446, "09090BEF")
        self.title(192, 669, 1512, self.item.get("name", "Xstream"))
        for i, (t, icon, act) in enumerate(
            [
                ("Continuar", "play", BACK),
                ("Idioma", "subtitles", self.state("0509" if self.series else "0409", offset=0)),
                (
                    "Episodios" if self.series else "Calidad HD",
                    "film-strip" if self.series else "gear",
                    self.state("0508" if self.series else "0412"),
                ),
                ("Ayuda", "question", self.state("0403")),
            ]
        ):
            self.button("ctrl" + str(i), 192 + i * 387, 807, 366, 87, t, act, icon)

    def account(self):
        u, p = self.user, self.page
        base = next(
            (b for b, t in TABS.items() if 0 <= int(p) - int(b) < len(t)),
            {"0813": "0812", "0818": "0817"}.get(p, p),
        )
        self.rail(base, True)
        self.title(528, 100, 1200, next((t for t, _, a in ACCOUNT if a == base), "Mi cuenta"))
        if base in TABS:
            w = 291 if base == "0806" else 351
            for i, t in enumerate(TABS[base]):
                target = str(int(base) + i).zfill(4)
                self.button(
                    "tab" + str(i),
                    528 + i * w,
                    201,
                    w - 15,
                    75,
                    t,
                    go(target, "replace"),
                    selected=p == target,
                    size=26,
                )
                if p == target:
                    self.focus = "tab" + str(i)
        if p == "0801":
            self.rect(528, 210, 1200, 192, SURFACE)
            self.image(573, 252, 108, 108, "avatar")
            self.label(
                729, 243, 933, 60, u["username"] if u else "Inicia sesión en Xstream", 39, WHITE, DISPLAY
            )
            self.label(
                729,
                318,
                920,
                45,
                u["name"] if u else "Escanea el QR con tu celular para conectar este televisor.",
                27,
                MUTED,
            )
            for i, (t, ic, action) in enumerate(
                [
                    (
                        "Cerrar sesión" if u else "Vincular TV",
                        "sign-out" if u else "devices",
                        go("1101") if u else LINK,
                    ),
                    ("Membresía", "crown", go("0802")),
                    ("Historial", "clock-counter-clockwise", go("0806")),
                    ("Control parental", "lock", go("0812")),
                ]
            ):
                self.button("row" + str(i), 528, 450 + i * 120, 1200, 87, t, action, ic)
            self.focus = "row0"
        elif base == "0802" and p == "0802":
            from .tv_live import membership
            membership(self, PLANS)
        elif p in ("0803", "0804", "0805", "0808"):
            self.empty(
                {
                    "0803": "Sin cupones",
                    "0804": "Sin pedidos",
                    "0805": "Sin cambios",
                    "0808": "Sin suscripciones a series",
                }[p],
                "Aquí aparecerá la actividad de tu cuenta.",
            )
        elif p in ("0806", "0807"):
            if not u:
                return self.message(
                    "Mi lista", "Vincula el televisor para abrir tu colección.", LINK, "Vincular TV"
                )
            ids = (
                library.saved(self.app.store, u["user_id"])
                if p == "0807"
                else [row["content"] for row in library.history(self.app.store, u["user_id"])]
            )
            data = [self.lookup(i) for i in ids[self.s.offset : self.s.offset + 10]]
            if not data:
                self.empty("Tu lista está vacía", "Explora el catálogo para añadir títulos.")
            for i, a in enumerate(data):
                if not a:
                    continue
                x, y = 528 + i % 5 * 243, 322 + i // 5 * 336
                self.card("list" + str(i), x, y, 198, 273, a)
                self.label(x, y + 279, 198, 39, a["name"], 23, MUTED)
            self.pagination(len(ids), 10, 1239, 87)
        elif p in ("0810", "0811", "0815"):
            self.image(528, 426, 402, 402, "/api/v1/tv/share.png")
            self.label(
                1002,
                435,
                687,
                90,
                "Xstream en tu celular" if p == "0811" else "Abre Xstream",
                37,
                WHITE,
                DISPLAY,
            )
            self.label(
                1002,
                546,
                690,
                180,
                "Escanea con la cámara para abrir la web. Para conectar otro televisor, abre Mi cuenta en esa TV y elige Vincular TV.",
                29,
                MUTED,
            )
            if p == "0815":
                self.button("support", 1002, 762, 690, 81, "Reportar un problema", go("0705"), "chat-text")
                self.focus = "support"
        elif p == "0812":
            self.image(528, 240, 135, 135, "shield-check-active")
            self.label(528, 423, 1128, 96, "Acceso restringido", 39, WHITE, DISPLAY)
            self.label(
                528,
                531,
                1128,
                84,
                "Introduce el PIN vigente para quitarlo."
                if self.pin
                else "Configura cuatro dígitos para el área privada.",
            )
            self.button(
                "config",
                528,
                666,
                483,
                81,
                "Quitar PIN" if self.pin else "Crear PIN",
                go("0813") if u else LINK,
                "key",
            )
            if self.pin:
                self.button("private", 1050, 666, 558, 81, "Abrir área privada", go("0809"), "lock")
            self.focus = "private" if self.pin else "config"
        elif p in ("0813", "0809"):
            if p == "0809" and u and not self.pin:
                return self.message("Área privada", "Crea un PIN de cuatro dígitos en Control parental.",
                                    go("0812", "replace"), "Configurar PIN")
            if not u:
                return self.message(
                    "Control parental", "Vincula tu cuenta para continuar.", LINK, "Vincular TV"
                )
            self.modal(("Verificar PIN" if self.pin else "Crear PIN"), 423, 117, 1074, 843)
            self.label(528, 246, 864, 96, "@pin", 45, WHITE, BOLD, "center")
            for i, t in enumerate(["1", "2", "3", "4", "5", "6", "7", "8", "9", "Borrar", "0", "Listo"]):
                self.button(
                    "digit" + str(i),
                    588 + i % 3 * 255,
                    402 + i // 3 * 99,
                    234,
                    78,
                    t,
                    {"op": "pin", "value": t, "kind": "unlock" if p == "0809" and self.pin else "pin"},
                )
            self.button(
                "cancel", 588, 831, 744, 69, "Cancelar", go("0806", "replace") if p == "0809" else BACK
            )
        elif p == "0814":
            self.options()
        elif p == "0816":
            self.image(528, 276, 360, 92, "logo")
            self.label(528, 474, 1200, 84, "Xstream para TV", 54, WHITE, DISPLAY)
            self.label(
                528,
                609,
                1041,
                150,
                "Cine, series y televisión. Explora con las flechas y confirma con OK. Pulsa Atrás para volver.",
                30,
            )
            self.focus = "nav8"
        elif p in ("0817", "0818"):
            self.label(528, 242, 1200, 66, "Liberar espacio", 39, WHITE, DISPLAY)
            self.label(528, 360, 735, 96, "Historial de la cuenta")
            self.button("clear", 1362, 375, 366, 81, "Limpiar", go("1102") if u else LINK, "trash")
            self.label(528, 498, 735, 96, "Imágenes en memoria")
            self.button("images", 1362, 510, 366, 81, "Liberar", {"op": "cache"}, "trash")
            self.focus = "clear"
            if p == "0818":
                self.label(528, 726, 1200, 72, "Se liberó la memoria de imágenes.", 29, "51DDA7")

    def empty(self, t, desc):
        self.image(1080, 417, 108, 108, "bookmark-active")
        self.label(528, 555, 1200, 66, t, 39, WHITE, DISPLAY, "center")
        self.label(528, 660, 1200, 81, desc, 27, MUTED, "DMSans-Medium", "center")

    def draw(self):
        p = self.page
        if p in {v[2] for v in MENU[:7]} | {"0501"}:
            self.home()
        elif p in ("0601", "0602", "0603", "1002"):
            self.grid()
        elif p in ("0301", "0302", "0303"):
            self.guide()
        elif p in ("1201", "1202"):
            self.private()
        elif p in ("0701", "0702", "0704"):
            self.search()
        elif p == "0705":
            self.report()
        elif p.startswith("08"):
            self.account()
        elif p == "1001":
            self.image(132, 91, 240, 61, "logo")
            self.title(528, 100, 1200, "Notificaciones")
            data = self.app.store.notifications(self.user["user_id"]) if self.user else []
            if not data:
                self.empty("Todo al día", "Aquí verás los avisos de tu cuenta.")
            y = 222
            for a in data:
                # Una respuesta de soporte puede ocupar varias líneas de unas 78 letras.
                h = max(69, 36 * math.ceil(len(a["body"] or "") / 78))
                if y + 57 + h > 846:
                    break
                self.label(528, y, 1170, 57, a["title"], 32, WHITE, BOLD)
                self.label(528, y + 57, 1170, h, a["body"], 27, MUTED)
                y += 75 + h
            self.button(
                "read",
                528,
                858,
                534,
                81,
                "Marcar como leídas" if data else "Volver",
                change_action("read") if data else BACK,
            )
        elif p in ("1101", "1102"):
            self.modal("Cerrar sesión" if p == "1101" else "Borrar historial")
            self.label(
                483,
                447,
                906,
                96,
                "Esta acción afectará solo a este dispositivo."
                if p == "1101"
                else "Se borrará el historial de todos los dispositivos vinculados.",
            )
            self.button("cancel", 483, 594, 432, 84, "Cancelar", BACK)
            self.button(
                "ok",
                951,
                594,
                486,
                84,
                "Confirmar",
                {"op": "logout"} if p == "1101" else change_action("clear"),
            )
        elif p in (
            "0403",
            "0404",
            "0405",
            "0406",
            "0407",
            "0408",
            "0409",
            "0410",
            "0506",
            "0507",
            "0508",
            "0509",
        ):
            self.player()
        else:
            self.detail()
        if not self.controls:
            self.message("Sin contenido", "Vuelve al inicio.")
        self.connect()
        return {
            **getattr(self, "broadcast", {}),
            "nodes": self.nodes,
            "controls": self.controls,
            "focus": self.focus,
            "shift": self.shift,
            "prefs": self.prefs,
            "linked": bool(self.user),
            "page": p,
        }

    def connect(self):
        if self.focus not in {b["id"] for b in self.controls}:
            self.focus = self.controls[0]["id"]
        layout = tuple((b["id"], *b["box"], *(b["edges"].get(d, "") for d in ARROWS)) for b in self.controls)
        for b, found in zip(self.controls, jumps(layout, getattr(self, "active", ""))):
            b["edges"].update(found)


@router.post("/view")
async def tv_view(state: View, request: Request):
    app = request.app.state
    live = {}
    user = device(request)
    private = state.page == "1202"
    if state.page in ("0201", "0302", "0303") or (private and tv_media.check_private(app.store, user, state.access)):
        try:
            if state.client >= 6 and not private:
                live = await tv_media.guide(app, False, 0, 5000)
            else:
                live = await tv_media.guide(app, private, state.offset, {"0302": 21, "1202": 18}.get(state.page, 7))
        except HTTPException:
            pass

    def render():
        return Screen(app, state, user, live).draw()

    payload = await run_in_threadpool(render)
    if user and state.page in ("0401", "0502") and state.item:
        with app.store.db() as db:
            hidden = db.execute("SELECT 1 FROM catalog_overrides WHERE content_id=? AND hidden=1", (state.item,)).fetchone()
        if not hidden and (app.catalog is None or app.catalog.get_item(state.item) is not None):
            schedule_preload(app, kind="vod", key=state.item, episode=state.episode, hevc=state.hevc)
    elif user and state.page == "0201":
        preview = payload.get("preview")
        if isinstance(preview, dict) and preview.get("stream") == "live" and preview.get("item"):
            entry = (live.get("items") or [None])[0]
            by_key = {c.get("channelKey"): c for c in live.get("items", []) if isinstance(c, dict)}
            ch = by_key.get(preview["item"]) or entry
            if isinstance(ch, dict) and ch.get("channelCode") and not ch.get("restricted"):
                schedule_preload(app, kind="live", key=ch["channelCode"], hevc=state.hevc)
    return no_store(payload)
