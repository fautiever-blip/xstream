"""Comprueba el pase que Cloudflare Access añade a cada petición del panel.

El cortafuegos solo deja entrar a Cloudflare, pero sus direcciones las comparten todos sus clientes.
La firma demuestra que la petición pasó por la regla de acceso de esta cuenta.
https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/
"""
import os
import re
import threading
import time

import httpx
from fastapi import HTTPException
from google.auth import exceptions, jwt

HEADER = "cf-access-jwt-assertion"
KEEP = 3600  # Access cambia de clave cada seis semanas y la anterior vale siete días más.
RETRY = 60


class Access:
    def __init__(self, team, audience):
        self.issuer, self.audience = "https://" + team, audience
        self._lock, self._certs, self._asked = threading.Lock(), {}, float("-inf")

    def _download(self):
        response = httpx.get(self.issuer + "/cdn-cgi/access/certs", timeout=5, trust_env=False)
        response.raise_for_status()
        return {c["kid"]: c["cert"] for c in response.json()["public_certs"]}

    def certs(self, kid):
        """Las claves públicas. Una desconocida se vuelve a pedir, pero no más de una vez por minuto."""
        with self._lock:
            age = time.monotonic() - self._asked
            if age > KEEP or (kid not in self._certs and age > RETRY):
                self._asked = time.monotonic()
                try:
                    self._certs = self._download()
                except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
                    print("[access] no se pudieron pedir las claves:", type(error).__name__, flush=True)
            if not self._certs:
                self._asked = min(self._asked, time.monotonic() - RETRY + 5)
                raise HTTPException(503, "No se pudo comprobar el acceso con Cloudflare. Reintenta en unos segundos.")
            return self._certs

    def email(self, request):
        """El correo de quien entra, o 403 si el pase falta, caducó o es de otra aplicación."""
        token = request.headers.get(HEADER, "")
        try:
            header = jwt.decode_header(token)
            if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
                raise ValueError("cabecera")
            claims = jwt.decode(token, certs=self.certs(header["kid"]), clock_skew_in_seconds=10)
            audience = claims.get("aud")
            if claims.get("iss") != self.issuer or self.audience not in (
                    audience if isinstance(audience, list) else [audience]):
                raise ValueError("aplicación")
            if claims.get("nbf", 0) > time.time() + 10 or not claims.get("email"):
                raise ValueError("identidad")
            return claims["email"]
        except (exceptions.GoogleAuthError, ValueError, TypeError, AttributeError, KeyError) as error:
            raise HTTPException(403, "Entra al panel desde su dirección con tu correo autorizado.") from error


def from_env():
    """Sin configurar no exige nada. A medias o mal escrito no arranca: quedaría abierto sin avisar."""
    team, audience = os.getenv("XSTREAM_ACCESS_TEAM", ""), os.getenv("XSTREAM_ACCESS_AUD", "")
    if not team and not audience:
        return None
    if not re.fullmatch(r"[a-z0-9-]+\.cloudflareaccess\.com", team) or not re.fullmatch(r"[0-9a-f]{64}", audience):
        raise RuntimeError("Invalid Cloudflare Access configuration")
    return Access(team, audience)
