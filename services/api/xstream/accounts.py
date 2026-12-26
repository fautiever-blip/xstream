import hashlib
import io
import os
import re
import secrets
import sqlite3
import threading
import time
from typing import Annotated, Literal

import qrcode
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from . import support
from .store import digest, issue_device

SCHEMA = """
CREATE TABLE IF NOT EXISTS account_logins(
 username TEXT PRIMARY KEY COLLATE NOCASE,
 user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
 password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS account_sessions(
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS session_use(
 token_hash TEXT PRIMARY KEY REFERENCES account_sessions(token_hash) ON DELETE CASCADE,
 agent TEXT, seen INTEGER NOT NULL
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


class Registration(Login):
    campaign: Annotated[str, Field(min_length=15, max_length=15, pattern=r"^[a-zA-Z0-9_-]+$")] | None = None


class PasswordUpdate(BaseModel):
    current: Annotated[str, Field(min_length=8, max_length=128)]
    new: Annotated[str, Field(min_length=12, max_length=128)]


class PairPoll(BaseModel):
    claim: Annotated[str, Field(min_length=40, max_length=64)]


def hash_password(password, salt=None):
    """Tarda unos 50 ms a propósito: nunca dentro de una transacción, que retendría la base para todos."""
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
        if "platform" not in {c[1] for c in conn.execute("PRAGMA table_info(roku_links)")}:
            conn.execute("ALTER TABLE roku_links ADD COLUMN platform TEXT DEFAULT 'roku' NOT NULL")
        if re.fullmatch(r"[a-zA-Z0-9_.-]{3,32}", user) and len(password) >= 8:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM account_logins WHERE username=?", (user,)).fetchone():
                uid = conn.execute("INSERT INTO users(name) VALUES(?)", (user,)).lastrowid
                conn.execute("INSERT INTO account_logins VALUES(?,?,?)", (user, uid, hash_password(password)))
                conn.execute("INSERT INTO subscriptions(user_id,plan) VALUES(?,?)", (uid, "Casa"))


def client_ip(request):
    # Uvicorn accepts forwarding only from the local edge.
    return request.client.host if request.client else "unknown"


WINDOW = 300


class Attempts:
    """Peticiones de cada dirección en la ventana de cinco minutos en curso. La usan varios hilos."""

    def __init__(self):
        self._lock, self._window, self._counts = threading.Lock(), 0, {}

    def add(self, key):
        window = int(time.time()) // WINDOW
        with self._lock:
            if self._window != window:
                self._window, self._counts = window, {}
            self._counts[key] = self._counts.get(key, 0) + 1
            return self._counts[key]

    def forget(self, key):
        with self._lock:
            self._counts.pop(key, None)


def limit_in_memory(request, group, maximum):
    """Límite sin escribir en disco, para lo que se pide a menudo y no protege cuentas ni claves.
    Reiniciar la API pone la cuenta a cero."""
    if request.app.state.attempts.add(group + ":" + client_ip(request)) > maximum:
        raise HTTPException(429, "Demasiados intentos. Espera unos minutos.")


def limit(request, group, maximum):
    """Límite de accesos, claves y altas. Cuenta también en la base: reiniciar no regala intentos.

    Quien ya agotó el cupo no pasa de la primera línea, así que insistir no escribe nada."""
    limit_in_memory(request, group, maximum)
    window = int(time.time()) // WINDOW
    key = group + ":" + client_ip(request)
    with request.app.state.store.db(revokes=False) as conn:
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


def forgive(request, group):
    """Olvida los intentos de esta dirección: ha demostrado quién es."""
    key = group + ":" + client_ip(request)
    request.app.state.attempts.forget(key)
    with request.app.state.store.db(revokes=False) as conn:
        conn.execute("DELETE FROM auth_limits WHERE scope=?", (key,))


@router.post("/accounts/register")
def register(data: Registration, request: Request):
    limit(request, "register", 5)
    if len(data.password) < 10:
        raise HTTPException(422, "Usa al menos 10 caracteres")
    trial = data.campaign is not None
    if trial:
        expected = os.getenv("XSTREAM_FLYER_SHA256", "")
        if not expected or not secrets.compare_digest(digest(data.campaign), expected):
            raise HTTPException(410, "La promoción no está disponible. Vuelve a escanear el QR.")
        if account_context(request):
            raise HTTPException(409, "La prueba está disponible solo al crear una cuenta nueva.")
    hashed = hash_password(data.password)
    with request.app.state.store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM account_logins WHERE username=?", (data.username,)).fetchone():
            raise HTTPException(409, "Ese nombre ya está registrado")
        uid = conn.execute("INSERT INTO users(name,enabled) VALUES(?,?)", (data.username, trial)).lastrowid
        conn.execute("INSERT INTO account_logins VALUES(?,?,?)", (data.username, uid, hashed))
        if trial:
            now = int(time.time())
            end = now + 30 * 86400
            conn.execute("INSERT INTO flyer_trials(user_id,started_at,ends_at) VALUES(?,?,?)", (uid, now, end))
            conn.execute("""INSERT INTO subscriptions(user_id,plan,expires_on)
                            VALUES(?, 'Individual', date(?, 'unixepoch'))""", (uid, end))
            return signed_in_response(conn, uid, data.username, now, end)
    return no_store({"state": "pending_approval"}, 201)


COOKIE = "__Host-xstream"
SESSION_TTL = 30 * 24 * 3600
SEEN_EVERY = 300


def note_use(store, session, agent, now):
    """Anota el último uso. Si la base está ocupada se deja para otra petición: nadie espera por esto."""
    try:
        with store.db(revokes=False) as conn:
            conn.execute("PRAGMA busy_timeout=0")
            # Desde la propia sesión: si se acaba de cerrar, no hay nada que anotar.
            conn.execute("""INSERT INTO session_use SELECT token_hash,?,? FROM account_sessions WHERE token_hash=?
                            ON CONFLICT(token_hash) DO UPDATE SET agent=excluded.agent, seen=excluded.seen""",
                         (agent, now, session))
            conn.execute("PRAGMA busy_timeout=5000")
    except sqlite3.OperationalError:
        pass  # Esa conexión no se vuelve a usar.


def account_context(request, require_plan=False):
    value = request.cookies.get(COOKIE, "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", value):
        return None
    store, now = request.app.state.store, int(time.time())
    with store.db() as conn:
        row = conn.execute("""
            SELECT a.token_hash,a.user_id,l.username,s.plan,s.expires_on,s.trial_until,c.seen,
                COALESCE(s.enabled=1 AND (s.expires_on IS NULL OR s.expires_on>=date('now')),0) AS entitled
            FROM account_sessions a
            LEFT JOIN session_use c ON c.token_hash=a.token_hash
            JOIN users u ON u.id=a.user_id
            JOIN account_logins l ON l.user_id=u.id
            LEFT JOIN effective_subscriptions s ON s.user_id=u.id
            WHERE a.token_hash=? AND a.expires>? AND u.enabled=1
        """, (digest(value), now)).fetchone()
    if row is None:
        return None
    if (row["seen"] or 0) < now - SEEN_EVERY:
        note_use(store, row["token_hash"], support.browser(request.headers.get("user-agent", "")), now)
    if require_plan and not row["entitled"]:
        return None
    return dict(row)


@router.get("/accounts/me")
def current_account(request: Request):
    account = account_context(request)
    if account is None:
        raise HTTPException(401, "Inicia sesión en Xstream")
    return no_store({"username": account["username"], "entitled": bool(account["entitled"]),
                     "plan": account["plan"], "expires": account["expires_on"], "trialUntil": account["trial_until"]})


@router.get("/accounts/settings")
def settings(request: Request):
    user = signed_in(request)
    store, uid = request.app.state.store, user["user_id"]
    with store.db() as db:
        row = db.execute("SELECT pin IS NOT NULL, prefs FROM tv_options WHERE user_id=?", (uid,)).fetchone()
    return no_store({"parental": bool(row and row[0]), "prefs": row[1] if row else "000000",
                     "notifications": store.notifications(uid)})


@router.post("/accounts/logout")
def logout(request: Request):
    token = request.cookies.get(COOKIE, "")
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        with request.app.state.store.db() as conn:
            conn.execute("DELETE FROM account_sessions WHERE token_hash=?", (digest(token),))
    response = no_store({"state": "signed_out"})
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


@router.post("/accounts/password")
def change_password(data: PasswordUpdate, request: Request):
    account = account_context(request)
    if not account:
        raise HTTPException(401, "Inicia sesión en Xstream")
    if data.current == data.new:
        raise HTTPException(422, "Elige una clave nueva")
    limit(request, "password", 8)
    with request.app.state.store.db() as conn:
        saved = conn.execute("SELECT password_hash FROM account_logins WHERE user_id=?", (account["user_id"],)).fetchone()[0]
    wrong = HTTPException(401, "La contraseña actual no coincide")
    if not secrets.compare_digest(hash_password(data.current, bytes.fromhex(saved.split(":")[0])), saved):
        raise wrong
    hashed = hash_password(data.new)
    with request.app.state.store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        # Si otra petición la cambió mientras tanto, la que se ha comprobado ya no es la actual.
        if not conn.execute("UPDATE account_logins SET password_hash=? WHERE user_id=? AND password_hash=?",
                            (hashed, account["user_id"], saved)).rowcount:
            raise wrong
        conn.execute("DELETE FROM account_sessions WHERE user_id=?", (account["user_id"],))
        conn.execute("DELETE FROM roku_links WHERE user_id=?", (account["user_id"],))
        conn.execute("UPDATE devices SET enabled=0, token_expires=0 WHERE user_id=?", (account["user_id"],))
    response = no_store({"state": "password_changed"})
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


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
        return signed_in_response(conn, row["id"], data.username, now)


def signed_in_response(conn, uid, username, now, trial_until=None):
    value = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM account_sessions WHERE expires<?", (now,))
    conn.execute("INSERT INTO account_sessions VALUES(?,?,?)", (digest(value), uid, now + SESSION_TTL))
    response = no_store({"username": username, "state": "trial", "trialUntil": trial_until}, 201) if trial_until else no_store({"username": username})
    response.set_cookie(COOKIE, value, max_age=SESSION_TTL, path="/",
                        secure=True, httponly=True, samesite="lax")
    return response


@router.post("/roku-links")
def create_link(request: Request, platform: Literal["android-tv", "roku"] = "roku"):
    limit(request, "roku-link", 16)
    now = int(time.time())
    code = secrets.token_urlsafe(18)
    claim = secrets.token_urlsafe(36)
    with request.app.state.store.db() as conn:
        conn.execute("DELETE FROM roku_links WHERE expires<?", (now,))
        conn.execute("INSERT INTO roku_links(code,poll_hash,expires,platform) VALUES(?,?,?,?)", (code, digest(claim), now + 300, platform))
    return no_store({"code": code, "claim": claim, "expiresIn": 300}, 201)


@router.get("/roku-links/{code}/qr.png")
def qr(code: str, request: Request):
    if not re.fullmatch(r"[A-Za-z0-9_-]{24}", code):
        raise HTTPException(404)
    with request.app.state.store.db() as conn:
        if not conn.execute("SELECT 1 FROM roku_links WHERE code=? AND expires>?", (code, int(time.time()))).fetchone():
            raise HTTPException(404)
    location = os.getenv("XSTREAM_PWA_ORIGIN", "https://ogcorps.com").rstrip("/")
    image = qrcode.make(location + "/vincular/" + code)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/roku-links/{code}/approve")
def approve(code: str, request: Request):
    limit(request, "approve", 30)
    account = account_context(request, require_plan=True)
    if not account:
        raise HTTPException(401, "Inicia sesión con una cuenta que tenga una suscripción activa")
    now = int(time.time())
    with request.app.state.store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute(
            "UPDATE roku_links SET user_id=? WHERE code=? AND user_id IS NULL AND expires>?",
            (account["user_id"], code, now),
        ).rowcount:
            raise HTTPException(410, "El QR venció o ya fue utilizado")
    return no_store({"state": "approved"})


@router.post("/roku-links/{code}/poll")
def poll(code: str, data: PairPoll, request: Request):
    limit_in_memory(request, "poll", 1200)
    link = code, digest(data.claim), int(time.time())
    with request.app.state.store.db() as conn:
        def read():
            return conn.execute(
                "SELECT user_id,platform FROM roku_links WHERE code=? AND poll_hash=? AND expires>?", link,
            ).fetchone()
        row = read()
        if row and row["user_id"] is not None:
            # Aprobado: a partir de aquí se escribe. Se vuelve a leer por si otro sondeo lo ha canjeado.
            conn.execute("BEGIN IMMEDIATE")
            row = read()
        if row is None:
            raise HTTPException(410, "El QR venció o ya fue utilizado")
        if row["user_id"] is None:
            return no_store({"state": "waiting"})
        eligible = conn.execute("""SELECT u.id FROM users u JOIN effective_subscriptions s ON s.user_id=u.id
             WHERE u.id=? AND u.enabled=1 AND s.enabled=1 AND
             (s.expires_on IS NULL OR s.expires_on>=date('now'))""", (row["user_id"],)).fetchone()
        if not eligible:
            raise HTTPException(403, "La suscripción ya no está activa")
        platform = row["platform"]
        label = "Android TV" if platform == "android-tv" else "Roku"
        _, token, expiry = issue_device(conn, row["user_id"], label + " vinculado por QR", platform)
        conn.execute("DELETE FROM roku_links WHERE code=?", (code,))
    request.app.state.store.notify(row["user_id"], "Bienvenido a Xstream", "Dispositivo vinculado correctamente", "welcome")
    return no_store({"state": "linked", "token": token, "expiresAt": expiry})


def signed_in(request):
    account = account_context(request)
    if not account:
        raise HTTPException(401, "Inicia sesión en Xstream")
    return account


@router.get("/roku-links/{code}")
def link_info(code: str, request: Request):
    limit_in_memory(request, "link-info", 60)
    with request.app.state.store.db() as conn:
        row = conn.execute("""SELECT platform,expires FROM roku_links
            WHERE code=? AND expires>? AND user_id IS NULL""", (code, int(time.time()))).fetchone()
    if not row:
        raise HTTPException(410, "El QR venció o ya fue utilizado. Solicita otro en la TV.")
    return no_store(dict(row))


@router.get("/accounts/devices")
def devices(request: Request):
    uid = signed_in(request)["user_id"]
    with request.app.state.store.db() as conn:
        items = [dict(r) for r in conn.execute(
            """SELECT id,name,platform,last_seen,token_expires FROM devices WHERE user_id=? AND enabled=1
            AND (token_expires IS NULL OR token_expires>unixepoch()) ORDER BY id DESC""", (uid,))]
    return no_store({"items": items})


@router.post("/accounts/devices/{device_id}/revoke")
def revoke(device_id: int, request: Request):
    uid = signed_in(request)["user_id"]
    with request.app.state.store.db() as conn:
        if not conn.execute("UPDATE devices SET enabled=0, token_expires=0 WHERE id=? AND user_id=?", (device_id, uid)).rowcount:
            raise HTTPException(404, "Dispositivo no encontrado")
    return no_store({"state": "revoked"})


@router.post("/devices/logout")
def forget_tv(request: Request):
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Vuelve a vincular el dispositivo")
    with request.app.state.store.db() as conn:
        conn.execute("UPDATE devices SET enabled=0, token_expires=0 WHERE token_hash=?", (digest(auth[7:]),))
    return no_store({"state": "revoked"})


class Feedback(support.Context):
    message: str = Field(default="", max_length=400)
    reason: str = Field(default="", max_length=60)


@router.post("/accounts/feedback")
def feedback(data: Feedback, request: Request):
    account=signed_in(request)
    limit(request,"feedback",6)
    data.app = support.browser(request.headers.get("user-agent", ""))
    support.save(request.app.state, account["user_id"], data, reason=data.reason, message=data.message)
    return no_store({"state":"received"})
