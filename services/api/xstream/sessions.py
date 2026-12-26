"""Quién está viendo algo ahora y qué sesiones de la web siguen abiertas."""
import json
import time

from fastapi import HTTPException

from . import changes
from .accounts import SESSION_TTL
from .protected_media import GRANT_TTL
from .store import digest
from .support import describe, opened

# Mientras se ve, el reproductor pide un trozo cada pocos segundos. En pausa deja de pedir.
WATCHING = 60


def public(token_hash):
    """Lo que ve el panel para señalar una sesión, sin enseñar su huella."""
    return digest(token_hash)[:20]


def watching(app, conn):
    now = time.time()
    recent = {key: at for key, at in app.watching.items() if at > now - WATCHING}
    rows = conn.execute("""
        SELECT g.*, t.live, d.platform, d.name AS device, u.name AS user, s.agent FROM playback_grants g
        LEFT JOIN tv_playback t ON t.grant_hash=g.token_hash
        LEFT JOIN devices d ON d.id=g.device_id
        LEFT JOIN account_sessions a ON a.token_hash=g.web_session_hash
        LEFT JOIN session_use s ON s.token_hash=a.token_hash
        JOIN users u ON u.id=COALESCE(d.user_id,a.user_id)
        WHERE g.token_hash IN (SELECT value FROM json_each(?)) AND COALESCE(d.enabled,1)=1
    """, (json.dumps(list(recent)),)).fetchall()
    found = {}
    for row in sorted(rows, key=lambda r: -recent[r["token_hash"]]):
        title, episode = describe(app, *opened(app, row["legacy_id"]))
        # Una tele tiene un solo reproductor: lo que abrió antes tarda un minuto en caducar.
        # La web puede tener varias pestañas, y dos permisos del mismo título si cambia de códec.
        who = row["device_id"] or (row["web_session_hash"], row["legacy_id"])
        found.setdefault(who, {
            "platform": row["platform"] or "web", "device": row["device"] or row["agent"], "user": row["user"],
            "title": title, "episode": episode, "live": bool(row["live"]), "codec": row["codec"],
            "since": row["expires"] - GRANT_TTL,
            "session": row["web_session_hash"] and public(row["web_session_hash"])})
    return list(found.values())


def listed(conn, user_id=None):
    return conn.execute("""
        SELECT a.token_hash, a.expires, u.name AS user, s.agent, s.seen FROM account_sessions a
        JOIN users u ON u.id=a.user_id LEFT JOIN session_use s ON s.token_hash=a.token_hash
        WHERE a.expires>? AND a.user_id=COALESCE(?,a.user_id) ORDER BY COALESCE(s.seen,a.expires-?) DESC
    """, (int(time.time()), user_id, SESSION_TTL)).fetchall()


def web(conn, user_id=None):
    return [{"id": public(r["token_hash"]), "user": r["user"], "agent": r["agent"], "seen": r["seen"],
             "since": r["expires"] - SESSION_TTL} for r in listed(conn, user_id)]


def close(conn, actor, key):
    """Cierra una sesión de la web. Sus permisos se borran con ella, así que corta también lo que esté viendo."""
    conn.execute("BEGIN IMMEDIATE")
    row = next((r for r in listed(conn) if public(r["token_hash"]) == key), None)
    if not row:
        raise HTTPException(404, "Esa sesión ya estaba cerrada")
    conn.execute("DELETE FROM account_sessions WHERE token_hash=?", (row["token_hash"],))
    changes.record(conn, actor, "session.close", key, " · ".join(filter(None, (row["user"], row["agent"]))),
                   {"closed": False}, {"closed": True})
