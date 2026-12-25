"""client_api.py — endpoints de cliente para las apps (Android TV / Roku).

Cuenta del dispositivo vinculado, home, favoritos (Mi lista), historial/reanudar y
notificaciones. Todos los endpoints de lectura/escritura de usuario exigen Bearer
(token de dispositivo). El catálogo y el home son públicos.

Se registra en main.py (import + include_router). Las tablas las crea store.py.
"""

import json
import re
from . import library
from .packed import build, pack, packed_json

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1")
_bearer = HTTPBearer(auto_error=False)

_NO_STORE = {"Cache-Control": "no-store"}
_HISTORY_LIMIT = 100  # Los más recientes, como en notificaciones.


def _device(request: Request, credentials: HTTPAuthorizationCredentials | None):
    account = request.app.state.store.device(credentials.credentials) if credentials else None
    if not account:
        raise HTTPException(401, "Dispositivo o suscripción inactivos")
    return account


def _catalog(request: Request):
    if request.app.state.catalog is None:
        raise HTTPException(503, "Catálogo pendiente de configurar")
    return request.app.state.catalog


def _content_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise HTTPException(404, "Título no disponible")
    return value


class Progress(BaseModel):
    positionMs: int = Field(ge=0, le=86_400_000)
    durationMs: int = Field(ge=0, le=86_400_000)
    title: str | None = Field(default=None, max_length=200)
    poster: str | None = Field(default=None, max_length=500)
    programType: str | None = Field(default=None, max_length=20)


@router.get("/me")
def me(request: Request, credentials=Depends(_bearer)):
    account = _device(request, credentials)
    return JSONResponse(
        {
            "username": account.get("username"),
            "plan": account.get("plan"),
            "entitled": bool(account.get("entitled")),
            "expiresOn": account.get("expires_on"),
            "device": {"name": account.get("name"), "platform": account.get("platform")},
        },
        headers=_NO_STORE,
    )


@router.get("/home")
async def home(request: Request):
    cat = _catalog(request)
    with request.app.state.store.db() as conn:
        flags = conn.execute("SELECT content_id, featured, hidden FROM catalog_overrides").fetchall()
    hero = tuple(r["content_id"] for r in flags if r["featured"] and not r["hidden"])
    hidden = frozenset(r["content_id"] for r in flags if r["hidden"])
    made = getattr(request.app.state, "home_body", None)
    if made is None or made[0] != (hero, hidden):
        made = request.app.state.home_body = (hero, hidden), await build(cat, _home_body, cat, hero, hidden)
    return packed_json(request, made[1])


def _home_body(cat, hero, hidden):
    items = [i for i in map(cat.get_item_raw, hero) if i]
    rows = []
    for title, typ in (("Películas", "movie"), ("Series", "teleplay"), ("Recientes", "all")):
        found, _ = cat.search_raw("", typ, "recent", 20, 0, None, None, hidden)
        rows.append(b'{"title":%b,"items":[%b]}' % (json.dumps(title, ensure_ascii=False).encode(), b",".join(found)))
    return pack(b'{"hero":[%b],"rows":[%b]}' % (b",".join(items), b",".join(rows)))


@router.get("/favorites")
def favorites_list(request: Request, credentials=Depends(_bearer)):
    account = _device(request, credentials)
    cat = _catalog(request)
    ids = library.saved(request.app.state.store, account["user_id"])
    found = cat.get_items_raw(ids)
    items = b",".join(found[i] for i in ids if i in found)
    return Response(b'{"ids":%b,"items":[%b]}' % (json.dumps(ids).encode(), items), media_type="application/json")


@router.post("/favorites/{key}")
def favorite_toggle(key: str, request: Request, credentials=Depends(_bearer)):
    account = _device(request, credentials)
    cat = _catalog(request)
    if cat.get_item(_content_id(key)) is None:
        raise HTTPException(404, "Título no disponible")
    added = library.save(request.app.state.store, account["user_id"], key)
    return JSONResponse({"contentId": key, "inList": added}, headers=_NO_STORE)


@router.get("/history")
def history_list(request: Request, credentials=Depends(_bearer)):
    account = _device(request, credentials)
    cat = _catalog(request)
    rows = library.history(request.app.state.store, account["user_id"], _HISTORY_LIMIT)
    found = cat.get_items_raw([row["content"] for row in rows])
    items = []
    for row in rows:
        item = json.loads(found.get(row["content"], b"{}"))
        items.append(
            dict(
                content_id=row["content"],
                title=item.get("name"),
                program_type=item.get("programType"),
                position_ms=row["position_ms"],
                duration_ms=row["duration_ms"],
                updated=row["updated"],
                episode=row["episode"],
            )
        )
    return {"items": items}


@router.post("/history/clear")
def history_clear(request: Request, credentials=Depends(_bearer)):
    account = _device(request, credentials)
    library.clear(request.app.state.store, account["user_id"])
    return JSONResponse({"ok": True}, headers=_NO_STORE)


@router.post("/history/{key}")
def history_upsert(key: str, data: Progress, request: Request, credentials=Depends(_bearer)):
    account = _device(request, credentials)
    _content_id(key)
    if not _catalog(request).get_item(key):
        raise HTTPException(404, "Título no disponible")
    library.progress(request.app.state.store, account["user_id"], key, 1, data.positionMs, data.durationMs)
    return JSONResponse({"contentId": key}, headers=_NO_STORE)


@router.get("/notifications")
def notifications(request: Request, credentials=Depends(_bearer)):
    account = _device(request, credentials)
    return {"items": request.app.state.store.notifications(account["user_id"])}


@router.post("/notifications/read")
def notifications_read(request: Request, credentials=Depends(_bearer)):
    account = _device(request, credentials)
    request.app.state.store.notifications_read(account["user_id"])
    return JSONResponse({"ok": True}, headers=_NO_STORE)
