"""Reportes y comentarios de los clientes, y las respuestas de soporte."""
import re
import time
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, Field, StringConstraints

from . import changes
from .store import add_notice

COLUMNS = {
    "reason": "TEXT", "platform": "TEXT", "device_id": "INTEGER", "content": "TEXT", "title": "TEXT",
    "episode": "INTEGER", "guessed": "INTEGER NOT NULL DEFAULT 0", "codec": "TEXT", "startup_ms": "INTEGER",
    "app": "TEXT", "reply": "TEXT", "agent": "TEXT", "closed": "INTEGER",
}
REASONS = "No carga", "Audio/Subtítulos desfasados", "Mala calidad", "Episodio incorrecto", "Otro problema"
SENT = "Reporte enviado. Te responderemos en Notificaciones."
REPEAT = 600


class Context(BaseModel):
    """Lo que sabe el reproductor. Todo es opcional: un reporte incompleto sirve más que ninguno."""
    content: str = Field(default="", pattern=r"^[A-Za-z0-9_-]{0,128}$")
    episode: int | None = Field(default=None, ge=1, le=10000)
    codec: str | None = Field(default=None, max_length=20)
    startup_ms: int | None = Field(default=None, ge=0, le=600000)
    app: str | None = Field(default=None, max_length=40)


class Reply(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class Closing(BaseModel):
    closed: bool


def setup(store):
    with store.db() as conn:
        known = {c[1] for c in conn.execute("PRAGMA table_info(tv_feedback)")}
        for name, kind in COLUMNS.items():
            if name not in known:
                conn.execute(f"ALTER TABLE tv_feedback ADD COLUMN {name} {kind}")


def browser(agent):
    """«Chrome · Windows». El orden importa: casi todos los navegadores dicen ser también Chrome o Safari."""
    def find(names):
        return next((shown for key, shown in names if key in agent), None)
    name = find((("Edg", "Edge"), ("OPR", "Opera"), ("SamsungBrowser", "Samsung"), ("Firefox", "Firefox"),
                 ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome", "Chrome"), ("Safari", "Safari")))
    system = find((("iPhone", "iPhone"), ("iPad", "iPad"), ("Tizen", "Tizen"), ("Web0S", "webOS"),
                   ("Android", "Android"), ("Windows", "Windows"), ("Mac OS", "Mac"), ("Linux", "Linux")))
    return " · ".join(filter(None, (name, system))) or None


def opened(app, ref):
    """Contenido y episodio de un permiso de reproducción."""
    if ref.startswith("live_"):
        return next((key for key, c in getattr(app, "guide", {}).items() if c["channelCode"].strip() == ref[5:]), ""), None
    content, episode = re.fullmatch(r"(.+?)(?:_e(\d+))?", ref).groups()
    return content, int(episode) if episode else None


def last_watched(app, device_id):
    """Contenido y episodio del último permiso de reproducción de una tele, sin contar el área privada."""
    with app.store.db() as conn:
        row = conn.execute("""SELECT g.legacy_id FROM playback_grants g LEFT JOIN tv_playback t ON t.grant_hash=g.token_hash
            WHERE g.device_id=? AND t.private_hash IS NULL ORDER BY g.expires DESC LIMIT 1""", (device_id,)).fetchone()
    return opened(app, row[0]) if row else ("", None)


def describe(app, content, episode):
    """Nombre y episodio según el catálogo o la guía. Lo privado y lo desconocido se quedan sin nombre."""
    item = app.catalog.get_item(content) if app.catalog and content else None
    if item:
        return item.get("name"), episode if item.get("programType") == "teleplay" else None
    channel = getattr(app, "guide", {}).get(content)
    return (channel["name"] if channel and not channel["restricted"] else None), None


def save(app, user_id, context, *, reason="", message="", device=None):
    reason, message = reason.strip(), message.strip()
    if not reason and not message:
        raise HTTPException(422, "Escribe un mensaje.")
    content, episode, startup, guessed, now = context.content, context.episode, context.startup_ms, 0, int(time.time())
    if device:
        seen, part = last_watched(app, device["id"])
        guessed = int(not content and bool(seen))
        content = content or seen
        episode = episode or (part if content == seen else None)
    title, episode = describe(app, content, episode)
    if title is None:  # Del área privada no se guarda ni el identificador.
        content, guessed = "", 0
    with app.store.db(revokes=False) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if device and startup is None:
            startup = conn.execute("""SELECT startup_ms FROM events WHERE device_id=? AND name='first_frame' AND ts>?
                ORDER BY id DESC LIMIT 1""", (device["id"], now - 4 * 3600)).fetchone()
            startup = startup and startup[0]
        # En la tele el botón sigue ahí tras enviar: pulsarlo otra vez no abre otro reporte.
        if conn.execute("""SELECT 1 FROM tv_feedback WHERE user_id=? AND device_id IS ? AND content IS ? AND reason IS ?
                AND message=? AND closed IS NULL AND created>?""", (
                user_id, device and device["id"], content or None, reason or None, message, now - REPEAT)).fetchone():
            return
        conn.execute("""INSERT INTO tv_feedback(user_id,message,created,reason,platform,device_id,content,title,episode,
                guessed,codec,startup_ms,app) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            user_id, message, now, reason or None, device["platform"] if device else "web", device and device["id"],
            content or None, title, episode, guessed, context.codec, startup, context.app))


def just_sent(conn, device_id):
    return conn.execute("SELECT 1 FROM tv_feedback WHERE device_id=? AND created>?",
                        (device_id, int(time.time()) - 60)).fetchone() is not None


def pending(conn):
    return conn.execute("SELECT COUNT(*) FROM tv_feedback WHERE closed IS NULL").fetchone()[0]


def tickets(conn, closed, before, limit):
    rows = [dict(r) for r in conn.execute("""
        SELECT f.*, u.name AS user, d.name AS device FROM tv_feedback f
        LEFT JOIN users u ON u.id=f.user_id LEFT JOIN devices d ON d.id=f.device_id
        WHERE (f.closed IS NOT NULL)=? AND f.id<coalesce(?,f.id+1) ORDER BY f.id DESC LIMIT ?
    """, (closed, before, limit + 1))]
    return {"items": rows[:limit], "more": len(rows) > limit, "pending": pending(conn)}


def _ticket(conn, key):
    conn.execute("BEGIN IMMEDIATE")
    row = conn.execute("""SELECT f.*, u.name AS user FROM tv_feedback f LEFT JOIN users u ON u.id=f.user_id
                          WHERE f.id=?""", (key,)).fetchone()
    if not row:
        raise HTTPException(404, "Reporte no encontrado")
    return row, " · ".join(filter(None, (row["user"], row["reason"] or "Comentario", row["title"])))


def answer(conn, actor, key, message):
    """La respuesta le llega al cliente como aviso, en la web y en sus teles, y resuelve el reporte."""
    row, label = _ticket(conn, key)
    add_notice(conn, row["user_id"], "Respuesta de soporte" + (" · " + row["title"] if row["title"] else ""),
               message, "support")
    conn.execute("UPDATE tv_feedback SET reply=?,agent=?,closed=? WHERE id=?", (message, actor, int(time.time()), key))
    changes.record(conn, actor, "ticket.reply", key, label, None, {"reply": message})


def close(conn, actor, key, closed):
    row, label = _ticket(conn, key)
    before = {"closed": row["closed"] is not None}
    if before["closed"] != closed:
        conn.execute("UPDATE tv_feedback SET closed=? WHERE id=?", (int(time.time()) if closed else None, key))
    changes.record(conn, actor, "ticket.update", key, label, before, {"closed": closed})
