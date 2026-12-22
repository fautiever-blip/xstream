from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os

from fastapi.testclient import TestClient
from xstream.accounts import qrcode
from xstream.main import create_app


class AccountsTest(TestCase):
    def test_qr_requires_login_and_is_redeemed_once(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {
            "XSTREAM_BOOTSTRAP_USERNAME": "user",
            "XSTREAM_BOOTSTRAP_PASSWORD": "test-only-720",
            "XSTREAM_ADMIN_TOKEN": "a" * 40,
        }):
            base = Path(folder)
            with TestClient(create_app(base / "missing", base / "state"), base_url="https://testserver") as client:
                root = "/api/v1/"
                def post(path, body=None, key=None):
                    headers = {"Authorization": "Bearer " + key} if key else {}
                    return client.post(root + path, json=body, headers=headers)
                denied = post("accounts/login", {"username": "user", "password": "incorrecta"})
                assert denied.status_code == 401
                assert post("accounts/register", {"username": "pendiente", "password": "separate-test-123"}).status_code == 201
                assert post("accounts/login", {"username": "pendiente", "password": "separate-test-123"}).status_code == 403
                assert post("accounts/login", {"username": "user", "password": "test-only-720"}).status_code == 200
                pair = post("roku-links").json()
                path = "roku-links/" + pair["code"]
                with patch("xstream.accounts.qrcode.make", wraps=qrcode.make) as render:
                    qr = client.get(root + path + "/qr.png")
                    render.assert_called_once_with("https://ogcorps.com/vincular/" + pair["code"])
                assert qr.headers["content-type"] == "image/png"
                post("accounts/logout")
                assert post(path + "/approve").status_code == 401
                assert post("accounts/login", {"username":"user","password":"test-only-720"}).status_code==200
                assert post(path + "/poll", {"claim": pair["claim"]}).json()["state"] == "waiting"
                assert post(path + "/approve", key=None).status_code == 200
                linked = post(path + "/poll", {"claim": pair["claim"]}).json()
                assert linked["state"] == "linked"
                assert post(path + "/poll", {"claim": pair["claim"]}).status_code == 410
                assert post("events", {"name": "heartbeat"}, linked["token"]).status_code == 204
