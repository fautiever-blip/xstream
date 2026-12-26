"""Alta, acceso, recuperación y seguridad de las cuentas de los clientes.

Un código de correo solo vale junto al resguardo que recibió el navegador que lo pidió: ni quien
lee la base ni quien adivina seis cifras desde otro sitio puede usarlo."""
import base64
import hmac
import io
import json
import os
import re
import secrets
import time
from typing import Annotated, Literal
from urllib.parse import quote

import qrcode
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field

from . import accounts, mailer, sessions, support
from .store import add_notice, digest

SCHEMA = """
CREATE TABLE IF NOT EXISTS account_emails(
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 email TEXT NOT NULL, inbox TEXT NOT NULL UNIQUE, verified INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS account_codes(
 ticket_hash TEXT PRIMARY KEY, purpose TEXT NOT NULL, user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
 email TEXT, code_hash TEXT, data TEXT, sent INTEGER NOT NULL, sends INTEGER NOT NULL DEFAULT 1,
 attempts INTEGER NOT NULL DEFAULT 0, expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS account_totp(
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 secret TEXT NOT NULL, confirmed INTEGER NOT NULL DEFAULT 0, last_step INTEGER NOT NULL DEFAULT 0,
 spare TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS known_browsers(
 token_hash TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 seen INTEGER NOT NULL, PRIMARY KEY(token_hash,user_id)
);
""" + mailer.SCHEMA + ";"

KNOWN = "__Host-xstream-known"
CODE_SECONDS = 15 * 60
LINK_SECONDS = 24 * 3600
ATTEMPTS, SENDS, RESEND_AFTER = 5, 4, 45
PASSWORD_MIN = 12
COMMON = ("contraseña", "contrasena", "password", "xstream", "qwertyuiop", "qwerty", "asdfgh", "abcdef", "iloveyou", "teamo")
router = APIRouter(prefix="/api/v1")

Secret = Annotated[str, Field(min_length=1, max_length=128)]
Ticket = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]
Email = Annotated[str, Field(max_length=254, pattern=r"^\s*[^\s@<>\"',;:()\[\]\\]{1,64}@([A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,63}\s*$")]
Code = Annotated[str, Field(min_length=6, max_length=14)]


class Login(BaseModel):
    username: Annotated[str, Field(min_length=3, max_length=254)]
    password: Secret


class Registration(BaseModel):
    username: Annotated[str, Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_.-]+$")]
    email: Email
    password: Secret
    campaign: Annotated[str, Field(min_length=15, max_length=15, pattern=r"^[a-zA-Z0-9_-]+$")] | None = None


class PasswordUpdate(BaseModel):
    current: Secret
    new: Secret


class Address(BaseModel):
    email: Email


class NewAddress(Address):
    password: Secret


class Held(BaseModel):
    ticket: Ticket


class Proof(Held):
    code: Code


class Reset(Held):
    code: Annotated[str, Field(max_length=14)] = ""
    password: Secret


class Confirmation(BaseModel):
    password: Secret


class Digits(BaseModel):
    code: Code


def inbox(email):
    """El buzón al que llega: ana+tele@ y an.a@gmail.com son la misma persona pidiendo otra prueba."""
    name, _, domain = email.strip().lower().rpartition("@")
    name, domain = name.partition("+")[0] or name, "gmail.com" if domain == "googlemail.com" else domain
    return (name.replace(".", "") if domain == "gmail.com" else name) + "@" + domain


def check_password(password, *personal):
    if len(password) < PASSWORD_MIN:
        raise HTTPException(422, f"Usa al menos {PASSWORD_MIN} caracteres. Tres palabras seguidas sirven.")
    rest = password.casefold()
    for word in (*personal, *COMMON):
        if len(word) > 2:
            rest = rest.replace(word.casefold(), "")
    # Las cifras solas son fechas, teléfonos o series: no cuentan.
    if len(set(re.sub(r"[\d\W_]", "", rest))) < 4:
        raise HTTPException(422, "Esa contraseña es fácil de adivinar. Prueba con tres palabras que no tengan que ver contigo.")


# -- códigos ---------------------------------------------------------------- #

GONE = "El código venció. Vuelve a empezar para recibir otro."


def new_code(ticket):
    code = f"{secrets.randbelow(10**6):06d}"
    return code, digest(ticket + code)


def issue(conn, purpose, user_id=None, email=None, data=None, seconds=CODE_SECONDS):
    now, ticket = int(time.time()), secrets.token_urlsafe(32)
    conn.execute("DELETE FROM account_codes WHERE expires<?", (now,))
    code, code_hash = new_code(ticket)
    conn.execute("""INSERT INTO account_codes(ticket_hash,purpose,user_id,email,code_hash,data,sent,expires)
                    VALUES(?,?,?,?,?,?,?,?)""",
                 (digest(ticket), purpose, user_id, email, code_hash, data and json.dumps(data), now, now + seconds))
    return ticket, code


def held(conn, ticket):
    return conn.execute("SELECT * FROM account_codes WHERE ticket_hash=? AND expires>?",
                        (digest(ticket), int(time.time()))).fetchone()


def redeem(conn, ticket, purposes, right):
    """Canjea un resguardo una sola vez. Tras varios códigos equivocados deja de valer."""
    conn.execute("BEGIN IMMEDIATE")
    row = held(conn, ticket)
    if not row or row["purpose"] not in purposes:
        raise HTTPException(410, GONE)
    if right(row):
        conn.execute("DELETE FROM account_codes WHERE ticket_hash=?", (row["ticket_hash"],))
        return row
    if row["attempts"] + 1 >= ATTEMPTS:
        conn.execute("DELETE FROM account_codes WHERE ticket_hash=?", (row["ticket_hash"],))
    else:
        conn.execute("UPDATE account_codes SET attempts=attempts+1 WHERE ticket_hash=?", (row["ticket_hash"],))
    conn.commit()  # El intento cuenta aunque la petición falle.
    raise HTTPException(422, "El código no es correcto." if row["attempts"] + 1 < ATTEMPTS else GONE)


def by_code(ticket, code):
    # A quien ya tenía cuenta o no la tiene se le responde igual, pero ningún código le sirve.
    return lambda row: row["purpose"] not in ("taken", "nobody") and hmac.compare_digest(
        row["code_hash"], digest(ticket + code.strip()))


def post_code(tasks, purpose, email, code):
    minutes = f"Vale {CODE_SECONDS // 60} minutos. No lo compartas con nadie: Xstream nunca te lo pedirá."
    if purpose in ("signup", "email"):
        tasks.add_task(mailer.send, email, "Confirma tu correo", "Escribe este código para confirmar tu correo.\n" + minutes, code)
    elif purpose == "reset":
        tasks.add_task(mailer.send, email, "Recupera tu contraseña",
                       "Escribe este código para elegir una contraseña nueva.\n" + minutes +
                       "\nSi no lo has pedido tú, no hagas nada: tu contraseña sigue siendo la misma.", code)
    elif purpose == "taken":
        tasks.add_task(mailer.send, email, "Ya tienes una cuenta",
                       "Alguien ha intentado usar este correo en Xstream, pero ya pertenece a una cuenta.\n"
                       "Si has sido tú, entra con ella o recupera la contraseña desde la pantalla de acceso. Si no, no hagas nada.")


# -- segundo paso ------------------------------------------------------------ #

def totp(secret, step):
    """RFC 6238, como lo calculan Google Authenticator, Authy y los demás."""
    mac = hmac.digest(base64.b32decode(secret), step.to_bytes(8, "big"), "sha1")
    at = mac[-1] & 15
    return f"{(int.from_bytes(mac[at:at + 4], 'big') & 0x7FFFFFFF) % 10**6:06d}"


def second_step(conn, uid, code):
    """Comprueba el código de la aplicación, o uno de reserva. Ninguno vale dos veces."""
    row = conn.execute("SELECT * FROM account_totp WHERE user_id=?", (uid,)).fetchone()
    if not row:
        return False
    code = re.sub(r"[\s-]", "", code).upper()
    now = int(time.time()) // 30
    for step in (now - 1, now, now + 1):
        if step > row["last_step"] and hmac.compare_digest(totp(row["secret"], step), code):
            conn.execute("UPDATE account_totp SET last_step=? WHERE user_id=?", (step, uid))
            return True
    spare, used = json.loads(row["spare"]), digest(f"{uid}:{code}")
    if used not in spare:
        return False
    spare.remove(used)
    conn.execute("UPDATE account_totp SET spare=? WHERE user_id=?", (json.dumps(spare), uid))
    return True


def has_second_step(conn, uid):
    return conn.execute("SELECT 1 FROM account_totp WHERE user_id=? AND confirmed=1", (uid,)).fetchone() is not None


# -- sesión ------------------------------------------------------------------ #

def known(request):
    value = request.cookies.get(KNOWN, "")
    return value if re.fullmatch(r"[A-Za-z0-9_-]{43}", value) else ""


def warn(conn, tasks, uid, title, text):
    """Aviso de seguridad: en la campana y, si hay correo, también por ahí."""
    add_notice(conn, uid, title, text, "security")
    row = conn.execute("SELECT email FROM account_emails WHERE user_id=?", (uid,)).fetchone()
    if row:
        tasks.add_task(mailer.send, row["email"], title, text)


def sign_in(conn, request, tasks, uid, username, trial=None):
    now, value = int(time.time()), secrets.token_urlsafe(32)
    conn.execute("DELETE FROM account_sessions WHERE expires<?", (now,))
    conn.execute("INSERT INTO account_sessions VALUES(?,?,?)", (digest(value), uid, now + accounts.SESSION_TTL))
    browser = known(request) or secrets.token_urlsafe(32)
    others, seen = conn.execute("SELECT COUNT(*), COALESCE(MAX(token_hash=?),0) FROM known_browsers WHERE user_id=?",
                                (digest(browser), uid)).fetchone()
    conn.execute("""INSERT INTO known_browsers VALUES(?,?,?)
                    ON CONFLICT(token_hash,user_id) DO UPDATE SET seen=excluded.seen""", (digest(browser), uid, now))
    if others and not seen:
        agent = support.browser(request.headers.get("user-agent", "")) or "un navegador sin identificar"
        warn(conn, tasks, uid, "Nuevo acceso a tu cuenta",
             f"Se ha entrado en tu cuenta desde {agent}.\nSi no has sido tú, cambia la contraseña y cierra las demás sesiones.")
    body = {"username": username} | ({"state": "trial", "trialUntil": trial} if trial else {})
    response = accounts.no_store(body, 201 if trial else 200)
    for name, content, age in ((accounts.COOKIE, value, accounts.SESSION_TTL), (KNOWN, browser, 400 * 86400)):
        response.set_cookie(name, content, max_age=age, path="/", secure=True, httponly=True, samesite="lax")
    return response


def confirm(request, uid, password):
    """Pide la contraseña actual antes de un cambio delicado. Devuelve la huella que se comprobó."""
    accounts.limit(request, "password", 8)
    with request.app.state.store.db() as conn:
        saved = conn.execute("SELECT password_hash FROM account_logins WHERE user_id=?", (uid,)).fetchone()[0]
    if not hmac.compare_digest(accounts.hash_password(password, bytes.fromhex(saved.split(":")[0])), saved):
        raise HTTPException(401, "La contraseña actual no coincide")
    return saved


def replace_password(conn, uid, hashed, saved=None):
    """Cambia la contraseña y cierra todo lo que estaba abierto con la anterior."""
    # Si otra petición la cambió mientras tanto, la que se ha comprobado ya no es la actual.
    if not conn.execute("UPDATE account_logins SET password_hash=? WHERE user_id=? AND password_hash=COALESCE(?,password_hash)",
                        (hashed, uid, saved)).rowcount:
        raise HTTPException(401, "La contraseña actual no coincide")
    for table in "account_sessions", "roku_links", "known_browsers", "account_codes":
        conn.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))
    conn.execute("UPDATE devices SET enabled=0, token_expires=0 WHERE user_id=?", (uid,))


def signed_out(state):
    response = accounts.no_store({"state": state})
    response.delete_cookie(accounts.COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


CHANGED = "Se ha cambiado la contraseña de tu cuenta y se han cerrado las sesiones y las teles.\nSi no has sido tú, recupera la cuenta desde la pantalla de acceso."


# -- alta y acceso ----------------------------------------------------------- #

@router.post("/accounts/register")
def register(data: Registration, request: Request, tasks: BackgroundTasks):
    accounts.limit(request, "register", 5)
    if data.campaign is not None:
        expected = os.getenv("XSTREAM_FLYER_SHA256", "")
        if not expected or not secrets.compare_digest(digest(data.campaign), expected):
            raise HTTPException(410, "La promoción no está disponible. Vuelve a escanear el QR.")
        if accounts.account_context(request):
            raise HTTPException(409, "La prueba está disponible solo al crear una cuenta nueva.")
    email = data.email.strip()
    check_password(data.password, data.username, email.split("@")[0])
    mailer.need()
    hashed = accounts.hash_password(data.password)
    with request.app.state.store.db(revokes=False) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM account_logins WHERE username=?", (data.username,)).fetchone():
            raise HTTPException(409, "Ese nombre ya está registrado")
        mailer.allow(conn, inbox(email), accounts.client_ip(request))
        taken = conn.execute("SELECT 1 FROM account_emails WHERE inbox=?", (inbox(email),)).fetchone()
        purpose = "taken" if taken else "signup"
        # La cuenta no existe hasta confirmar el correo: nadie ocupa nombres ni llena el panel.
        ticket, code = issue(conn, purpose, email=email, data=None if taken else {
            "username": data.username, "password": hashed, "campaign": data.campaign is not None})
    post_code(tasks, purpose, email, code)
    return accounts.no_store({"state": "verify", "ticket": ticket}, 202)


@router.post("/accounts/code")
def resend(data: Held, request: Request, tasks: BackgroundTasks):
    accounts.limit(request, "code", 30)
    now = int(time.time())
    with request.app.state.store.db(revokes=False) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = held(conn, data.ticket)
        if not row or row["purpose"] not in ("signup", "taken", "email", "reset", "nobody"):
            raise HTTPException(410, GONE)
        if row["sends"] >= SENDS or now - row["sent"] < RESEND_AFTER:
            raise HTTPException(429, "Espera un momento antes de pedir otro código." if row["sends"] < SENDS else
                                "Ya te hemos enviado varios códigos. Vuelve a empezar en un rato.")
        mailer.allow(conn, inbox(row["email"]), accounts.client_ip(request), row["purpose"] != "nobody")
        code, code_hash = new_code(data.ticket)
        conn.execute("UPDATE account_codes SET code_hash=?,sent=?,sends=sends+1,expires=? WHERE ticket_hash=?",
                     (code_hash, now, now + CODE_SECONDS, row["ticket_hash"]))
    post_code(tasks, row["purpose"], row["email"], code)
    return accounts.no_store({"state": "sent"}, 202)


@router.post("/accounts/verify")
def verify(data: Proof, request: Request, tasks: BackgroundTasks):
    """Confirma el correo: crea la cuenta con su prueba, o cambia el correo de una que ya existe."""
    accounts.limit(request, "code", 30)
    with request.app.state.store.db() as conn:
        row = redeem(conn, data.ticket, ("signup", "taken", "email"), by_code(data.ticket, data.code))
        now, box = int(time.time()), inbox(row["email"])
        owner = conn.execute("SELECT user_id FROM account_emails WHERE inbox=?", (box,)).fetchone()
        if owner and owner["user_id"] != row["user_id"]:
            raise HTTPException(409, "Ese correo ya pertenece a otra cuenta.")
        if row["purpose"] == "email":
            uid = row["user_id"]
            warn(conn, tasks, uid, "Correo de tu cuenta", "Se ha cambiado el correo de recuperación de tu cuenta.\nSi no has sido tú, cambia la contraseña.")
            conn.execute("""INSERT INTO account_emails VALUES(?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                            email=excluded.email, inbox=excluded.inbox, verified=excluded.verified""", (uid, row["email"], box, now))
            return accounts.no_store({"state": "email_changed"})
        new = json.loads(row["data"])
        if conn.execute("SELECT 1 FROM account_logins WHERE username=?", (new["username"],)).fetchone():
            raise HTTPException(409, "Ese nombre se acaba de registrar. Elige otro.")
        uid = conn.execute("INSERT INTO users(name,enabled) VALUES(?,1)", (new["username"],)).lastrowid
        conn.execute("INSERT INTO account_logins VALUES(?,?,?)", (new["username"], uid, new["password"]))
        conn.execute("INSERT INTO account_emails VALUES(?,?,?,?)", (uid, row["email"], box, now))
        days = 30 if new["campaign"] else int(os.getenv("XSTREAM_TRIAL_DAYS", "7"))
        end = now + days * 86400
        if new["campaign"]:
            conn.execute("INSERT INTO flyer_trials(user_id,started_at,ends_at) VALUES(?,?,?)", (uid, now, end))
        conn.execute("INSERT INTO subscriptions(user_id,plan,expires_on) VALUES(?,?,date(?,'unixepoch'))",
                     (uid, "Individual" if new["campaign"] else "Prueba gratis", end))
        return sign_in(conn, request, tasks, uid, new["username"], end)


@router.post("/accounts/login")
def login(data: Login, request: Request, tasks: BackgroundTasks):
    accounts.limit(request, "account", 12)
    store, name = request.app.state.store, data.username.strip()
    with store.db() as conn:
        # Un usuario no puede llevar «@»: lo que lo lleva es un correo.
        row = conn.execute("""SELECT u.id,u.enabled,l.username,l.password_hash FROM account_logins l
                              JOIN users u ON u.id=l.user_id LEFT JOIN account_emails e ON e.user_id=u.id
                              WHERE l.username=? OR e.inbox=?""", (name, inbox(name) if "@" in name else None)).fetchone()
        familiar = row and known(request) and conn.execute(
            "SELECT 1 FROM known_browsers WHERE token_hash=? AND user_id=?", (digest(known(request)), row["id"])).fetchone()
    # Frena a quien prueba contraseñas desde muchas direcciones, sin cerrarle la puerta al dueño en su navegador.
    who = f"u{row['id']}" if row else digest(name.lower())
    if not familiar:
        accounts.limit(request, "login", 20, who)
    salt = bytes.fromhex(row["password_hash"].split(":")[0]) if row else bytes(16)
    candidate = accounts.hash_password(data.password, salt)
    if not row or not hmac.compare_digest(candidate, row["password_hash"]):
        raise HTTPException(401, "Usuario o clave incorrectos")
    if not row["enabled"]:
        raise HTTPException(403, "La cuenta está pendiente de activación")
    accounts.forgive(request, "login", who)
    with store.db() as conn:
        if has_second_step(conn, row["id"]):
            ticket, _ = issue(conn, "second", row["id"], seconds=300)
            return accounts.no_store({"state": "second_step", "ticket": ticket})
        return sign_in(conn, request, tasks, row["id"], row["username"])


@router.post("/accounts/second-step")
def finish_login(data: Proof, request: Request, tasks: BackgroundTasks):
    accounts.limit(request, "code", 30)
    store = request.app.state.store
    with store.db() as conn:
        row = held(conn, data.ticket)
    if row and row["user_id"]:  # Quien ya sabe la contraseña no puede probar códigos desde muchas direcciones.
        accounts.limit(request, "second", 10, f"u{row['user_id']}")
    with store.db() as conn:
        row = redeem(conn, data.ticket, ("second",), lambda row: second_step(conn, row["user_id"], data.code))
        user = conn.execute("""SELECT l.username FROM account_logins l JOIN users u ON u.id=l.user_id
                               WHERE u.id=? AND u.enabled=1""", (row["user_id"],)).fetchone()
        if not user:
            raise HTTPException(403, "La cuenta está pendiente de activación")
        return sign_in(conn, request, tasks, row["user_id"], user["username"])


# -- recuperación ------------------------------------------------------------ #

@router.post("/accounts/recover")
def recover(data: Address, request: Request, tasks: BackgroundTasks):
    """Responde siempre igual, tenga cuenta o no: así nadie averigua quién es cliente."""
    accounts.limit(request, "recover", 8)
    mailer.need()
    email = data.email.strip()
    with request.app.state.store.db(revokes=False) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("""SELECT e.user_id,e.email FROM account_emails e JOIN users u ON u.id=e.user_id
                              WHERE e.inbox=? AND u.enabled=1""", (inbox(email),)).fetchone()
        purpose = "reset" if row else "nobody"
        mailer.allow(conn, inbox(email), accounts.client_ip(request), bool(row))
        ticket, code = issue(conn, purpose, row and row["user_id"], row["email"] if row else email)
    post_code(tasks, purpose, row and row["email"], code)
    return accounts.no_store({"state": "verify", "ticket": ticket}, 202)


@router.post("/accounts/reset")
def reset(data: Reset, request: Request, tasks: BackgroundTasks):
    accounts.limit(request, "code", 30)
    store = request.app.state.store
    with store.db() as conn:
        row = held(conn, data.ticket)
    check_password(data.password, (row and row["email"] or "").split("@")[0])
    hashed = accounts.hash_password(data.password)
    code = by_code(data.ticket, data.code)
    with store.db() as conn:
        # El enlace que da el administrador ya es secreto y no lleva código.
        row = redeem(conn, data.ticket, ("reset", "nobody", "link"), lambda row: row["purpose"] == "link" or code(row))
        # Después del código: antes, la respuesta diría qué usuario tiene ese correo.
        check_password(data.password, conn.execute(
            "SELECT username FROM account_logins WHERE user_id=?", (row["user_id"],)).fetchone()[0])
        replace_password(conn, row["user_id"], hashed)
        if row["purpose"] == "link":
            conn.execute("DELETE FROM account_totp WHERE user_id=?", (row["user_id"],))
        warn(conn, tasks, row["user_id"], "Contraseña cambiada", CHANGED)
    return signed_out("password_changed")


def recovery_link(conn, uid):
    """Enlace de un solo uso para quien no puede recuperar la cuenta por correo."""
    if not conn.execute("SELECT 1 FROM account_logins WHERE user_id=?", (uid,)).fetchone():
        raise HTTPException(409, "Ese usuario no tiene acceso a la web.")
    conn.execute("DELETE FROM account_codes WHERE user_id=? AND purpose='link'", (uid,))
    ticket, _ = issue(conn, "link", uid, seconds=LINK_SECONDS)
    return os.getenv("XSTREAM_PWA_ORIGIN", "https://ogcorps.com").rstrip("/") + "/#/recuperar/" + ticket


# -- seguridad de la cuenta -------------------------------------------------- #

@router.post("/accounts/password")
def change_password(data: PasswordUpdate, request: Request, tasks: BackgroundTasks):
    account = accounts.signed_in(request)
    if data.current == data.new:
        raise HTTPException(422, "Elige una clave nueva")
    check_password(data.new, account["username"])
    saved = confirm(request, account["user_id"], data.current)
    hashed = accounts.hash_password(data.new)
    with request.app.state.store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        replace_password(conn, account["user_id"], hashed, saved)
        warn(conn, tasks, account["user_id"], "Contraseña cambiada", CHANGED)
    return signed_out("password_changed")


@router.get("/accounts/security")
def security(request: Request):
    account = accounts.signed_in(request)
    uid = account["user_id"]
    with request.app.state.store.db() as conn:
        email = conn.execute("SELECT email FROM account_emails WHERE user_id=?", (uid,)).fetchone()
        step = conn.execute("SELECT spare FROM account_totp WHERE user_id=? AND confirmed=1", (uid,)).fetchone()
        current = sessions.public(account["token_hash"])
        return accounts.no_store({
            "email": email and email["email"], "secondStep": step is not None,
            "spare": len(json.loads(step["spare"])) if step else 0,
            "sessions": [s | {"current": s["id"] == current} for s in sessions.web(conn, uid)]})


@router.post("/accounts/email")
def change_email(data: NewAddress, request: Request, tasks: BackgroundTasks):
    uid = accounts.signed_in(request)["user_id"]
    mailer.need()
    confirm(request, uid, data.password)
    email = data.email.strip()
    with request.app.state.store.db(revokes=False) as conn:
        conn.execute("BEGIN IMMEDIATE")
        mailer.allow(conn, inbox(email), accounts.client_ip(request))
        owner = conn.execute("SELECT user_id FROM account_emails WHERE inbox=?", (inbox(email),)).fetchone()
        purpose = "taken" if owner and owner["user_id"] != uid else "email"
        ticket, code = issue(conn, purpose, uid, email)
    post_code(tasks, purpose, email, code)
    return accounts.no_store({"state": "verify", "ticket": ticket}, 202)


@router.post("/accounts/sessions/{key}/close")
def close_session(key: str, request: Request):
    """Cierra una sesión propia, o todas menos esta con ``others``."""
    account = accounts.signed_in(request)
    with request.app.state.store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        mine = [r["token_hash"] for r in sessions.listed(conn, account["user_id"])]
        chosen = [h for h in mine if (h != account["token_hash"] if key == "others" else sessions.public(h) == key)]
        if key != "others" and not chosen:
            raise HTTPException(404, "Esa sesión ya estaba cerrada")
        conn.executemany("DELETE FROM account_sessions WHERE token_hash=?", [(h,) for h in chosen])
    return accounts.no_store({"closed": len(chosen)})


@router.post("/accounts/second-step/{action}")
def set_second_step(action: Literal["start", "stop"], data: Confirmation, request: Request, tasks: BackgroundTasks):
    account = accounts.signed_in(request)
    uid = account["user_id"]
    confirm(request, uid, data.password)
    with request.app.state.store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if action == "stop":
            if conn.execute("DELETE FROM account_totp WHERE user_id=? AND confirmed=1", (uid,)).rowcount:
                warn(conn, tasks, uid, "Verificación en dos pasos quitada", "Ahora basta la contraseña para entrar en tu cuenta.\nSi no has sido tú, cambia la contraseña.")
            return accounts.no_store({"state": "off"})
        if has_second_step(conn, uid):
            raise HTTPException(409, "La verificación en dos pasos ya está activa.")
        secret = base64.b32encode(secrets.token_bytes(20)).decode()
        conn.execute("""INSERT INTO account_totp(user_id,secret) VALUES(?,?)
                        ON CONFLICT(user_id) DO UPDATE SET secret=excluded.secret, last_step=0, spare='[]'""", (uid, secret))
    output = io.BytesIO()
    qrcode.make(f"otpauth://totp/Xstream:{quote(account['username'])}?secret={secret}&issuer=Xstream").save(output, format="PNG")
    return accounts.no_store({"secret": secret, "qr": "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()})


@router.post("/accounts/second-step-confirm")
def confirm_second_step(data: Digits, request: Request, tasks: BackgroundTasks):
    """La activa solo si la aplicación ya da códigos buenos. Entrega los de reserva una única vez."""
    accounts.limit(request, "code", 30)
    uid = accounts.signed_in(request)["user_id"]
    spare = ["-".join(re.findall(".{5}", base64.b32encode(secrets.token_bytes(7)).decode()[:10])) for _ in range(8)]
    with request.app.state.store.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if has_second_step(conn, uid) or not second_step(conn, uid, data.code):
            raise HTTPException(422, "El código no es correcto. Comprueba la hora de tu celular y prueba con el siguiente.")
        conn.execute("UPDATE account_totp SET confirmed=1, spare=? WHERE user_id=?",
                     (json.dumps([digest(f"{uid}:{code.replace('-', '')}") for code in spare]), uid))
        warn(conn, tasks, uid, "Verificación en dos pasos activada", "Desde ahora, al entrar se pedirá también un código de tu aplicación.")
    return accounts.no_store({"state": "on", "spare": spare})
