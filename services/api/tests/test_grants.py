"""El permiso de cada segmento se recuerda unos segundos sin retrasar ninguna revocación."""
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from xstream.main import create_app
from xstream.protected_media import GRANT_SECONDS

LOGIN = {"username": "viewer", "password": "test-fixture-only"}
ADMIN = {"Authorization": "Bearer " + "test-admin-" * 4}


def origin(req):
    if req.url.path.startswith("/api/play/"):
        return httpx.Response(200, json={"sessionId": "demo", "hlsH264": "/hls_h264/demo.m3u8"})
    if req.url.path.endswith(".ts"):
        return httpx.Response(200, content=b"transport")
    return httpx.Response(200, text="#EXTM3U\n#EXTINF:4,\n/seg_h264/demo/0.ts\n")


class Grants(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "state"
        self.enterContext(patch.dict(os.environ, {
            "XSTREAM_BOOTSTRAP_USERNAME": LOGIN["username"], "XSTREAM_BOOTSTRAP_PASSWORD": LOGIN["password"],
            "XSTREAM_ADMIN_TOKEN": ADMIN["Authorization"].removeprefix("Bearer ")}))
        self.client = self.enterContext(TestClient(
            create_app(self.path.with_name("empty"), self.path), base_url="https://testserver"))
        app = self.client.app.state
        app.upstream._transport = httpx.MockTransport(origin)
        app.catalog = SimpleNamespace(get_item=lambda key: {"programType": "movie"}, close=lambda: None)
        self.store = app.store
        (self.tv_id, tv), (_, other) = [self.store.add_device(1, name, "android-tv") for name in ("sala", "cuarto")]
        self.tv, self.other = {"Authorization": "Bearer " + tv}, {"Authorization": "Bearer " + other}
        self.post("accounts/login", LOGIN, None)
        self.web = {"Cookie": "__Host-xstream=" + self.client.cookies["__Host-xstream"]}
        self.client.cookies.clear()  # Cada petición lleva solo la credencial que se indique.

    def post(self, path, body, headers):
        response = self.client.post("/api/v1/" + path, json=body, headers=headers)
        self.assertTrue(response.is_success, response.text)
        return response

    def watch(self, headers):
        """Abre un vídeo, pide su primer segmento y devuelve la ruta ya autorizada."""
        master = self.post("playback/demo", {}, headers).json()["hlsH264"]
        url = f"/api/v1/media/{Path(master).stem}/0.ts"
        self.assertEqual(self.status(url, headers), 200)
        return url

    def status(self, url, headers):
        return self.client.get(url, headers=headers).status_code

    def test_next_segments_skip_the_database(self):
        for headers in (self.tv, self.web):
            url = self.watch(headers)
            with patch.object(self.store, "db", wraps=self.store.db) as db:
                for number in range(1, 5):
                    self.assertEqual(self.status(url.replace("0.ts", f"{number}.ts"), headers), 200)
            db.assert_not_called()

    def test_url_alone_is_not_enough(self):
        for owner, strangers in ((self.tv, ({}, self.other, self.web)), (self.web, ({}, self.tv, self.other))):
            url = self.watch(owner)
            for headers in strangers:
                self.assertEqual(self.status(url, headers), 401)
            self.assertEqual(self.status(url, owner), 200)

    def test_admin_switches_apply_at_once(self):
        url = self.watch(self.tv)
        for path, body in (("users/1", {"name": "viewer"}), ("users/1/subscription", {"plan": "Casa"}),
                           (f"devices/{self.tv_id}", {})):
            for enabled, expected in ((False, 401), (True, 200)):
                with self.subTest(path, enabled=enabled):
                    self.client.put("/api/v1/admin/" + path, json=body | {"enabled": enabled}, headers=ADMIN)
                    self.assertEqual(self.status(url, self.tv), expected)

    def test_account_revocations_apply_at_once(self):
        tv, web = self.watch(self.tv), self.watch(self.web)
        self.post("devices/logout", {}, self.tv)
        self.assertEqual(self.status(tv, self.tv), 401)
        self.assertEqual(self.status(web, self.web), 200)
        other = self.watch(self.other)
        self.post("accounts/password", {"current": LOGIN["password"], "new": "another-test-fixture"}, self.web)
        self.assertEqual(self.status(other, self.other), 401)
        self.assertEqual(self.status(web, self.web), 401)

    def test_change_during_the_check_is_not_remembered(self):
        url = self.watch(self.tv)
        check = self.store.device

        def revoked_meanwhile(token):
            found = check(token)
            with self.store.db() as db:
                db.execute("UPDATE devices SET enabled=0")
            return found

        with self.store.db() as db:
            db.execute("UPDATE users SET name=name")  # Descarta lo recordado al abrir el vídeo.
        with patch.object(self.store, "device", revoked_meanwhile):
            self.assertEqual(self.status(url, self.tv), 200)
        self.assertEqual(self.status(url, self.tv), 401)

    def test_everyday_writes_keep_the_cache(self):
        self.watch(self.tv)
        epoch = self.store.access_epoch
        self.post("events", {"name": "heartbeat"}, self.tv)
        self.post("tv/change", {"kind": "progress", "item": "demo", "position": 40, "duration": 5400}, self.tv)
        self.post("preload", {"key": "demo"}, self.other)
        self.watch(self.other)
        self.assertIs(self.store.access_epoch, epoch)

    def test_other_processes_wait_at_most_the_limit(self):
        url = self.watch(self.tv)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE subscriptions SET enabled=0")
        with patch("xstream.protected_media.time", wraps=time) as clock:
            # El segundo caso comprueba también que un acierto no alarga el plazo.
            for passed, expected in ((GRANT_SECONDS - 1, 200), (GRANT_SECONDS + 1, 401)):
                clock.monotonic.side_effect = lambda: time.monotonic() + passed
                self.assertEqual(self.status(url, self.tv), expected)
