"""client_api.py — endpoints de cliente para las apps (Android TV / Roku).

Cuenta del dispositivo vinculado, home, favoritos (Mi lista), historial/reanudar y
notificaciones. Todos los endpoints de lectura/escritura de usuario exigen Bearer
(token de dispositivo). El catálogo y el home son públicos.

Se registra en main.py (import + include_router). Las tablas las crea store.py.
"""

import re
from . import library

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1")
_bearer = HTTPBearer(auto_error=False)

_NO_STORE = {"Cache-Control": "no-store"}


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
def home(request: Request):
    cat = _catalog(request)
    store = request.app.state.store
    with store.db() as conn:
        flags = {r["content_id"]: dict(r) for r in conn.execute("SELECT * FROM catalog_overrides")}
    hero = [cat.get_item(k) for k, f in flags.items() if f["featured"] and not f["hidden"]]
    hero = [i for i in hero if i]
    hidden = frozenset(k for k, v in flags.items() if v["hidden"])
    page = request.app.state.catalog_page

    def row(title, typ, sort):
        items, _ = page("", typ, sort, 20, 0, None, None, hidden)
        return {"title": title, "items": items}

    rows = [
        row("Películas", "movie", "recent"),
        row("Series", "teleplay", "recent"),
        row("Recientes", "all", "recent"),
    ]
    return {"hero": hero, "rows": rows}


@router.get("/favorites")
def favorites_list(request: Request, credentials=Depends(_bearer)):
    account = _device(request, credentials)
    cat = _catalog(request)
    ids = library.saved(request.app.state.store, account["user_id"])
    items = [cat.get_item(c) for c in ids]
    return {"ids": ids, "items": [i for i in items if i]}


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
    items = []
    cat = _catalog(request)
    for row in library.history(request.app.state.store, account["user_id"]):
        item = cat.get_item(row["content"]) or {}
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
