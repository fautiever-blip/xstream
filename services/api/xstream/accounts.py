import hashlib
import io
import os
import re
import secrets
import time
from typing import Annotated

import qrcode
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from .store import digest

SCHEMA = """
CREATE TABLE IF NOT EXISTS account_logins(
 username TEXT PRIMARY KEY COLLATE NOCASE,
 user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
 password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS account_sessions(
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS roku_links(
 code TEXT PRIMARY KEY, poll_hash TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL,
 user_id INTEGER REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS auth_limits(
 scope TEXT PRIMARY KEY, window INTEGER NOT NULL, attempts INTEGER NOT NULL
);
"""
router = APIRouter(prefix="/api/v1")


class Login(BaseModel):
    username: Annotated[str, Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_.-]+$")]
    password: Annotated[str, Field(min_length=8, max_length=128)]


class PairPoll(BaseModel):
    claim: Annotated[str, Field(min_length=40, max_length=64)]


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    output = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + ":" + output.hex()


def no_store(data, status=200):
    return JSONResponse(data, status_code=status, headers={"Cache-Control": "no-store"})


def setup_accounts(store):
    user = os.getenv("XSTREAM_BOOTSTRAP_USERNAME", "")
    password = os.getenv("XSTREAM_BOOTSTRAP_PASSWORD", "")
    with store.db() as conn:
        conn.executescript(SCHEMA)
        if re.fullmatch(r"[a-zA-Z0-9_.-]{3,32}", user) and len(password) >= 8:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM account_logins WHERE username=?", (user,)).fetchone():
                uid = conn.execute("INSERT INTO users(name) VALUES(?)", (user,)).lastrowid
                conn.execute("INSERT INTO account_logins VALUES(?,?,?)", (user, uid, hash_password(password)))
                conn.execute("INSERT INTO subscriptions(user_id,plan) VALUES(?,?)", (uid, "Casa"))


def limit(request, group, maximum):
    now = int(time.time())
    window = now // 300
    key = group + ":" + (request.client.host if request.client else "unknown")
    # Separate requests from the same credential target as well as from one source.
    store = request.app.state.store
    with store.db() as conn:
        conn.execute("DELETE FROM auth_limits WHERE window < ?", (window - 2,))
        row = conn.execute(
            """INSERT INTO auth_limits VALUES(?,?,1)
               ON CONFLICT(scope) DO UPDATE SET
                   attempts=CASE WHEN auth_limits.window=excluded.window THEN attempts+1 ELSE 1 END,
                   window=excluded.window
               RETURNING attempts""", (key, window),
        ).fetchone()
    if row[0] > maximum:
        raise HTTPException(429, "Demasiados intentos. Espera unos minutos.")


@router.post("/accounts/register")
def register(data: Login, request: Request):
    limit(request, "register", 5)
    if len(data.password) < 10:
        raise HTTPException(422, "Usa al menos 10 caracteres")
    with request.app.state.store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM account_logins WHERE username=?", (data.username,)).fetchone():
            raise HTTPException(409, "Ese nombre ya está registrado")
        uid = conn.execute("INSERT INTO users(name,enabled) VALUES(?,0)", (data.username,)).lastrowid
        conn.execute("INSERT INTO account_logins VALUES(?,?,?)", (data.username, uid, hash_password(data.password)))
    return no_store({"state": "pending_approval"}, 201)


@router.post("/accounts/login")
def login(data: Login, request: Request):
    limit(request, "account", 12)
    store = request.app.state.store
    now = int(time.time())
    with store.db() as conn:
        row = conn.execute(
            """SELECT u.id,u.enabled,a.password_hash FROM account_logins a
               JOIN users u ON u.id=a.user_id WHERE a.username=?""", (data.username,),
        ).fetchone()
        salt = bytes.fromhex(row["password_hash"].split(":")[0]) if row else bytes(16)
        candidate = hash_password(data.password, salt)
        if not row or not secrets.compare_digest(candidate, row["password_hash"]):
            raise HTTPException(401, "Usuario o clave incorrectos")
        if not row["enabled"]:
            raise HTTPException(403, "La cuenta está pendiente de activación")
        value = secrets.token_urlsafe(32)
        conn.execute("DELETE FROM account_sessions WHERE expires<?", (now,))
        conn.execute("INSERT INTO account_sessions VALUES(?,?,?)", (digest(value), row["id"], now + 43200))
    return no_store({"session": value, "username": data.username})


@router.post("/roku-links")
def create_link(request: Request):
    limit(request, "roku-link", 16)
    now = int(time.time())
    code = secrets.token_urlsafe(18)
    claim = secrets.token_urlsafe(36)
    with request.app.state.store.db() as conn:
        conn.execute("DELETE FROM roku_links WHERE expires<?", (now,))
        conn.execute("INSERT INTO roku_links(code,poll_hash,expires) VALUES(?,?,?)", (code, digest(claim), now + 300))
    return no_store({"code": code, "claim": claim, "expiresIn": 300}, 201)


@router.get("/roku-links/{code}/qr.png")
def qr(code: str, request: Request):
    if not re.fullmatch(r"[A-Za-z0-9_-]{24}", code):
        raise HTTPException(404)
    with request.app.state.store.db() as conn:
        if not conn.execute("SELECT 1 FROM roku_links WHERE code=? AND expires>?", (code, int(time.time()))).fetchone():
            raise HTTPException(404)
    location = os.getenv("XSTREAM_PWA_ORIGIN", "https://ogcorps.com").rstrip("/")
    image = qrcode.make(location + "/#/vincular/" + code)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/roku-links/{code}/approve")
def approve(code: str, request: Request):
    limit(request, "approve", 30)
    authorization = request.headers.get("authorization", "")
    if not authorization.startswith("Bearer ") or len(authorization) > 128:
        raise HTTPException(401, "Inicia sesión en la PWA")
    now = int(time.time())
    with request.app.state.store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        account = conn.execute(
            """SELECT a.user_id FROM account_sessions a JOIN users u ON u.id=a.user_id
               JOIN subscriptions s ON s.user_id=u.id
               WHERE a.token_hash=? AND a.expires>? AND u.enabled=1 AND s.enabled=1
               AND (s.expires_on IS NULL OR s.expires_on>=date('now'))""",
            (digest(authorization[7:]), now),
        ).fetchone()
        if not account:
            raise HTTPException(403, "La cuenta necesita una suscripción activa")
        if not conn.execute(
            "UPDATE roku_links SET user_id=? WHERE code=? AND user_id IS NULL AND expires>?",
            (account["user_id"], code, now),
        ).rowcount:
            raise HTTPException(410, "El QR venció o ya fue utilizado")
    return no_store({"state": "approved"})


@router.post("/roku-links/{code}/poll")
def poll(code: str, data: PairPoll, request: Request):
    now = int(time.time())
    with request.app.state.store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT user_id FROM roku_links WHERE code=? AND poll_hash=? AND expires>?",
            (code, digest(data.claim), now),
        ).fetchone()
        if row is None:
            raise HTTPException(410, "El QR venció o ya fue utilizado")
        if row["user_id"] is None:
            return no_store({"state": "waiting"})
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO devices(user_id,name,platform,token_hash) VALUES(?,?,'roku',?)",
            (row["user_id"], "Roku vinculado por QR", digest(token)),
        )
        conn.execute("DELETE FROM roku_links WHERE code=?", (code,))
    return no_store({"state": "linked", "token": token})
