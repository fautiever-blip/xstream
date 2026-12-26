"""Account library shared by browsers and linked TVs. Legacy rows are imported once."""
import json
import time
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from .accounts import signed_in, no_store

router = APIRouter(prefix="/api/v1/accounts/library")


def setup_library(store):
    with store.db() as db:
        db.executescript(
            """
          CREATE TABLE IF NOT EXISTS account_saved(
            user_id INTEGER REFERENCES users(id), content TEXT, created INTEGER, PRIMARY KEY(user_id,content));
          CREATE TABLE IF NOT EXISTS account_progress(
            user_id INTEGER REFERENCES users(id), content TEXT, episode INTEGER, position_ms INTEGER,
            duration_ms INTEGER, updated INTEGER, PRIMARY KEY(user_id,content));
          CREATE TABLE IF NOT EXISTS library_migrations(version INTEGER PRIMARY KEY);
        """
        )
        db.execute("BEGIN IMMEDIATE")
        if db.execute("INSERT OR IGNORE INTO library_migrations VALUES(1)").rowcount:
            db.execute(
                """INSERT OR IGNORE INTO account_saved SELECT d.user_id,f.content_id,f.created
                FROM favorites f JOIN devices d ON f.device_id=d.id ORDER BY f.created DESC"""
            )
            db.execute(
                """INSERT OR IGNORE INTO account_progress SELECT d.user_id,h.content_id,
                COALESCE(t.episode,1),h.position_ms,h.duration_ms,h.updated FROM history h
                JOIN devices d ON h.device_id=d.id LEFT JOIN tv_resume t
                ON h.device_id=t.device AND h.content_id=t.content ORDER BY h.updated DESC"""
            )


def saved(store, uid, limit=-1):
    """Lo guardado, de lo más reciente a lo más antiguo. -1 lo devuelve entero."""
    with store.db() as db:
        return [
            r[0]
            for r in db.execute(
                "SELECT content FROM account_saved WHERE user_id=? ORDER BY created DESC LIMIT ?", (uid, limit)
            )
        ]


def save(store, uid, key, present=None):
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        if present is None:
            present = not db.execute(
                "SELECT 1 FROM account_saved WHERE user_id=? AND content=?", (uid, key)
            ).fetchone()
        if present:
            db.execute("INSERT OR IGNORE INTO account_saved VALUES(?,?,?)", (uid, key, int(time.time())))
        else:
            db.execute("DELETE FROM account_saved WHERE user_id=? AND content=?", (uid, key))
    return present


def history(store, uid, limit=-1):
    """Lo visto en 90 días, de lo más reciente a lo más antiguo. -1 lo devuelve entero."""
    with store.db() as db:
        return [
            dict(r)
            for r in db.execute(
                """SELECT * FROM account_progress WHERE user_id=?
          AND updated>=? ORDER BY updated DESC LIMIT ?""",
                (uid, int(time.time()) - 90 * 86400, limit),
            )
        ]


def progress(store, uid, key, episode, pos, duration):
    with store.db(revokes=False) as db:
        db.execute(
            "INSERT OR REPLACE INTO account_progress VALUES(?,?,?,?,?,?)",
            (uid, key, episode, pos, duration, int(time.time())),
        )
        db.execute(
            "DELETE FROM account_progress WHERE user_id=? AND updated<?", (uid, int(time.time()) - 90 * 86400)
        )


def clear(store, uid):
    with store.db() as db:
        db.execute("DELETE FROM account_progress WHERE user_id=?", (uid,))


class Mark(BaseModel):
    content: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    favorite: bool | None = None
    position: int = Field(default=0, ge=0, le=86400000)
    duration: int = Field(default=0, ge=0, le=86400000)
    episode: int = Field(default=1, ge=1, le=10000)


@router.get("")
def read_library(request: Request):
    uid = signed_in(request)["user_id"]
    store = request.app.state.store
    catalog = request.app.state.catalog
    unread = store.unread(uid)
    if not catalog:
        return no_store({"list": [], "history": [], "unread": unread})
    with store.db() as db:
        hidden = {r[0] for r in db.execute("SELECT content_id FROM catalog_overrides WHERE hidden=1")}
    keys = [k for k in saved(store, uid, 120) if k not in hidden]
    rows = [r for r in history(store, uid, 24) if r["content"] not in hidden]
    found = catalog.get_items_raw(keys + [r["content"] for r in rows])
    watched = []
    for row in rows:
        if row["content"] in found and row["position_ms"] + 5000 < row["duration_ms"]:
            watched.append(
                dict(
                    item=json.loads(found[row["content"]]),
                    time=row["position_ms"] / 1000,
                    duration=row["duration_ms"] / 1000,
                    episode=row["episode"],
                    updated=row["updated"] * 1000,
                )
            )
    # La lista sale con el JSON ya guardado: rehacer 120 fichas cuesta más que leerlas.
    body = b'{"list":[%b],"history":%b,"unread":%d}' % (
        b",".join(found[k] for k in keys if k in found),
        json.dumps(watched, ensure_ascii=False, separators=(",", ":")).encode(),
        unread,
    )
    return Response(body, media_type="application/json", headers={"Cache-Control": "no-store"})


@router.post("")
def mark(data: Mark, request: Request):
    user = signed_in(request)
    cat = request.app.state.catalog
    if not cat or not cat.get_item(data.content):
        raise HTTPException(404, "Título no disponible")
    store = request.app.state.store
    if data.favorite is not None:
        save(store, user["user_id"], data.content, data.favorite)
    elif user["entitled"]:
        progress(store, user["user_id"], data.content, data.episode, data.position, data.duration)
    else:
        raise HTTPException(403, "Suscripción inactiva")
    return no_store({"ok": True})


@router.post("/clear")
def reset(request: Request):
    clear(request.app.state.store, signed_in(request)["user_id"])
    return no_store({"ok": True})
