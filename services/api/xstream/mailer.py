"""Correos de las cuentas, enviados con Resend. Se mandan después de responder, así que
quien pregunta no puede medir por el tiempo si un correo tiene cuenta."""
import html
import os
import time

import httpx
from fastapi import HTTPException

from .store import digest

URL = "https://api.resend.com/emails"
PER_INBOX = 5     # por hora
PER_ADDRESS = 20  # por día, desde la misma conexión
SCHEMA = "CREATE TABLE IF NOT EXISTS mail_log(ts INTEGER NOT NULL, inbox TEXT NOT NULL, source TEXT NOT NULL, sent INTEGER NOT NULL)"


def need():
    if not os.getenv("XSTREAM_RESEND_KEY"):
        raise HTTPException(503, "Ahora mismo no podemos enviar correos. Inténtalo más tarde.")


def allow(conn, inbox, source, sent=True):
    """Cuenta un envío y frena el abuso. ``sent=False`` gasta el mismo cupo sin mandar nada:
    así un correo sin cuenta responde igual que uno que la tiene."""
    now = int(time.time())
    conn.execute("DELETE FROM mail_log WHERE ts<?", (now - 86400,))
    # Se guardan solo sus huellas: esta tabla no necesita saber a quién se escribió.
    inbox, source = digest(inbox), digest(source)
    recent, day, total = conn.execute(
        "SELECT COALESCE(SUM(inbox=? AND ts>?),0), COALESCE(SUM(source=?),0), COALESCE(SUM(sent),0) FROM mail_log",
        (inbox, now - 3600, source)).fetchone()
    if recent >= PER_INBOX or day >= PER_ADDRESS:
        raise HTTPException(429, "Ya te hemos enviado varios correos. Espera un rato y vuelve a intentarlo.")
    if total >= int(os.getenv("XSTREAM_MAIL_DAILY", "95")):
        print("[mail] cupo diario agotado", flush=True)
        raise HTTPException(503, "Ahora mismo no podemos enviar correos. Inténtalo más tarde.")
    conn.execute("INSERT INTO mail_log VALUES(?,?,?,?)", (now, inbox, source, sent))


def send(to, subject, text, code=""):
    """Manda un correo. Un fallo se anota sin la dirección: el cliente puede pedir otro."""
    key = os.getenv("XSTREAM_RESEND_KEY")
    if not key:
        return
    shown = f'<p style="font:700 34px/1 monospace;letter-spacing:8px;margin:28px 0">{code}</p>' if code else ""
    body = "".join(f"<p>{html.escape(part)}</p>" for part in text.split("\n"))
    page = ('<div style="background:#09090b;color:#fafafc;padding:36px;font:16px/1.6 Arial,sans-serif">'
            f'<h1 style="color:#ff365d;font-size:24px;margin:0 0 20px">Xstream</h1>{shown}{body}</div>')
    try:
        response = httpx.post(URL, timeout=10, trust_env=False, headers={"Authorization": "Bearer " + key}, json={
            "from": os.getenv("XSTREAM_MAIL_FROM", "Xstream <cuentas@ogcorps.com>"), "to": [to], "subject": subject,
            "text": (code + "\n\n" if code else "") + text, "html": page})
        if response.status_code >= 300:
            print("[mail] Resend respondió", response.status_code, flush=True)
    except httpx.HTTPError as error:
        print("[mail] no se pudo enviar:", type(error).__name__, flush=True)
