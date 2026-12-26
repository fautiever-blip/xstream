import base64
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from xstream import access
from xstream.main import create_app

TEAM, AUD = "equipo.cloudflareaccess.com", "a" * 64
KEY = {"Authorization": "Bearer " + "k" * 40}
b64 = lambda data: base64.urlsafe_b64encode(data).rstrip(b"=")


def signer():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name, now = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "prueba")]), datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
            .sign(key, hashes.SHA256()))
    return key, cert.public_bytes(serialization.Encoding.PEM).decode()


class AccessPass(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (cls.key, cls.cert), (cls.other, _) = signer(), signer()

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"XSTREAM_ADMIN_TOKEN": "k" * 40, "XSTREAM_ACCESS_TEAM": TEAM,
                                           "XSTREAM_ACCESS_AUD": AUD})
        env.start()
        self.addCleanup(env.stop)
        self.downloads = []

        def download(gate):
            self.downloads.append(1)
            if self.offline:
                raise httpx.ConnectError("sin red")
            return {"actual": self.cert}
        self.offline = False
        patch = mock.patch.object(access.Access, "_download", download)
        patch.start()
        self.addCleanup(patch.stop)
        client = TestClient(create_app(Path(folder.name, "catalogo"), Path(folder.name, "state.sqlite")))
        self.client = client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)

    def token(self, key=None, kid="actual", alg="RS256", **changes):
        now = int(time.time())
        claims = {"aud": [AUD], "email": "ana@example.com", "iss": "https://" + TEAM, "iat": now, "nbf": now,
                  "exp": now + 600} | changes
        signed = b64(json.dumps({"alg": alg, "kid": kid}).encode()) + b"." + b64(json.dumps(claims).encode())
        return (signed + b"." + b64((key or self.key).sign(signed, padding.PKCS1v15(), hashes.SHA256()))).decode()

    def visit(self, token=None, headers=KEY, proxied=True):
        extra = {"X-Forwarded-For": "203.0.113.9"} if proxied else {}
        if token:
            extra["Cf-Access-Jwt-Assertion"] = token
        return self.client.get("/api/v1/admin/overview", headers=headers | extra).status_code

    def test_the_pass_and_the_key_are_both_needed_through_the_proxy(self):
        self.assertEqual(self.visit(self.token()), 200)
        self.assertEqual(self.visit(), 403)
        self.assertEqual(self.visit(self.token(), headers={}), 401)

    def test_the_ssh_tunnel_only_needs_the_key(self):
        self.assertEqual(self.visit(proxied=False), 200)
        self.assertEqual(self.visit(proxied=False, headers={}), 401)

    def test_the_signed_email_reaches_the_change_log(self):
        headers = KEY | {"X-Forwarded-For": "203.0.113.9", "Cf-Access-Jwt-Assertion": self.token()}
        self.assertEqual(self.client.post("/api/v1/admin/users", headers=headers, json={"name": "Casa"}).status_code, 201)
        entry = self.client.get("/api/v1/admin/changes", headers=headers).json()["items"][0]
        self.assertEqual((entry["actor"], entry["action"]), ("ana@example.com", "user.create"))

    def test_refuses_passes_that_are_forged_expired_or_for_something_else(self):
        now, good = int(time.time()), self.token()
        head, body, _ = good.split(".")
        nothing = b64(json.dumps({"alg": "none", "kid": "actual"}).encode()).decode()
        for name, token in {
            "otra firma": self.token(self.other), "caducado": self.token(exp=now - 60, iat=now - 900),
            "aún no vale": self.token(nbf=now + 600), "otra aplicación": self.token(aud=["b" * 64]),
            "otro equipo": self.token(iss="https://otro.cloudflareaccess.com"), "sin correo": self.token(email=""),
            "sin firma": f"{nothing}.{body}.", "firma quitada": f"{head}.{body}.", "algoritmo": self.token(alg="HS256"),
            "basura": "hola", "a trozos": "a.b.c", "clave desconocida": self.token(kid="nueva"),
        }.items():
            with self.subTest(name):
                self.assertEqual(self.visit(token), 403)

    def test_unknown_keys_do_not_flood_cloudflare(self):
        for _ in range(5):
            self.visit(self.token(kid="nueva"))
        self.assertEqual(len(self.downloads), 1)

    def test_stays_closed_while_cloudflare_keys_cannot_be_read(self):
        self.offline = True
        self.assertEqual(self.visit(self.token()), 503)

    def test_public_routes_do_not_ask_for_the_pass(self):
        self.assertNotIn(self.client.get("/api/v1/health", headers={"X-Forwarded-For": "203.0.113.9"}).status_code,
                         (401, 403))

    def test_half_a_configuration_does_not_start(self):
        for team, audience in ((TEAM, ""), ("", AUD), ("https://" + TEAM, AUD), (TEAM, "corto")):
            with mock.patch.dict(os.environ, {"XSTREAM_ACCESS_TEAM": team, "XSTREAM_ACCESS_AUD": audience}):
                self.assertRaises(RuntimeError, access.from_env)


if __name__ == "__main__":
    unittest.main()
