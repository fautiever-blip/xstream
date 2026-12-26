"""El panel ve quién está viendo algo ahora y puede cerrar una sesión de la web."""
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from tests.test_platform import fixture
from xstream import accounts
from xstream.main import create_app
from xstream.store import digest

LOGIN = {"username": "viewer", "password": "test-fixture-only"}
KEY = {"Authorization": "Bearer " + "k" * 40}
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/143.0 Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) Version/19.0 Mobile Safari/604.1"


def origin(request):
    path = request.url.path
    if path == "/api/live":
        return httpx.Response(200, json={"items": [
            {"name": "Noticias", "channelCode": "N1", "restricted": "0"},
            {"name": "Deportes", "channelCode": "D1", "restricted": "0"},
            {"name": "Canal privado", "channelCode": "P1", "restricted": "1"}]})
    ref = path.rsplit("/", 1)[1].removesuffix(".m3u8")
    if path.startswith("/api/live/play/"):
        return httpx.Response(200, json={"sessionId": "live_" + ref, "hls": f"/live_proxy/live_{ref}.m3u8"})
    if path.startswith("/api/play/"):
        return httpx.Response(200, json={"sessionId": ref, "hlsH264": f"/hls_h264/{ref}.m3u8", "encodeFormat": "h265"})
    if path.startswith("/live_proxy/"):
        return httpx.Response(200, text=f"#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:1\n#EXTINF:4,\n/live_proxy/{ref}/x.ts\n")
    return httpx.Response(200, content=b"transport")


class Sessions(TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory(ignore_cleanup_errors=True)))
        self.enterContext(patch.dict(os.environ, {
            "XSTREAM_ADMIN_TOKEN": "k" * 40, "XSTREAM_BOOTSTRAP_USERNAME": LOGIN["username"],
            "XSTREAM_BOOTSTRAP_PASSWORD": LOGIN["password"]}))
        fixture(folder / "catalog.db")
        self.client = self.enterContext(TestClient(
            create_app(folder / "catalog.db", folder / "state.db"), base_url="https://testserver"))
        self.app = self.client.app.state
        self.app.direct_live = True
        self.app.upstream._transport = httpx.MockTransport(origin)
        self.device, token = self.app.store.add_device(1, "Sala", "roku")
        self.tv = {"Authorization": "Bearer " + token}
        self.pc, self.phone = self.sign_in(CHROME), self.sign_in(IPHONE)

    def sign_in(self, agent):
        self.assertEqual(self.client.post("/api/v1/accounts/login", json=LOGIN).status_code, 200)
        headers = {"Cookie": "__Host-xstream=" + self.client.cookies["__Host-xstream"], "User-Agent": agent}
        self.client.cookies.clear()  # Cada petición lleva solo la credencial que se indique.
        self.assertEqual(self.client.get("/api/v1/accounts/me", headers=headers).status_code, 200)
        return headers

    def open(self, path, headers, body=None):
        """Abre algo, pide su primer trozo y devuelve la dirección."""
        response = self.client.post("/api/v1/" + path, json=body or {}, headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        grant = Path(response.json()["hlsH264"]).stem
        url = f"/api/v1/media/{grant}/" + ("index.m3u8" if "live" in path else "0.ts")
        self.assertEqual(self.client.get(url, headers=headers).status_code, 200)
        return url

    def panel(self):
        response = self.client.get("/api/v1/admin/sessions", headers=KEY)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def watching(self, *fields):
        return [tuple(w[f] for f in fields) for w in self.panel()["watching"]]

    def close(self, key, expect=204):
        self.assertEqual(self.client.delete("/api/v1/admin/sessions/" + key, headers=KEY).status_code, expect)

    def test_shows_who_is_watching_what_and_where(self):
        self.assertEqual(self.panel()["watching"], [])
        self.open("playback/two", self.pc)
        self.open("tv/playback/live/" + digest("N1"), self.tv)
        self.assertEqual(self.watching("title", "live", "platform", "device", "user"), [
            ("Noticias", True, "roku", "Sala", "viewer"),
            ("Dune Parte Dos", False, "web", "Chrome · Windows", "viewer")])
        tv, web = self.panel()["watching"]
        self.assertIsNone(tv["session"])
        self.assertIn(web["session"], [s["id"] for s in self.panel()["web"]])
        self.assertAlmostEqual(tv["since"], time.time(), delta=3)

    def test_someone_who_stops_asking_for_video_disappears(self):
        self.open("playback/one", self.tv)
        for key in self.app.watching:
            self.app.watching[key] -= 61
        self.assertEqual(self.panel()["watching"], [])

    def test_a_tv_shows_only_the_last_thing_it_opened(self):
        for code in ("N1", "D1"):
            self.open("tv/playback/live/" + digest(code), self.tv)
        self.assertEqual(self.watching("title"), [("Deportes",)])

    def test_the_web_can_have_two_tabs_but_a_codec_change_is_not_another(self):
        self.open("playback/one", self.pc)
        self.open("playback/one", self.pc)
        self.open("playback/two", self.pc)
        self.assertEqual(self.watching("title"), [("Dune Parte Dos",), ("Dune",)])

    def test_the_private_area_is_not_named(self):
        with self.app.store.db() as conn:
            conn.execute("INSERT INTO tv_private VALUES(?,?,unixepoch()+900)", (self.device, digest("pase")))
        self.open("tv/playback/live/" + digest("P1"), self.tv, {"access": "pase"})
        self.assertEqual(self.watching("title", "device"), [(None, "Sala")])
        self.assertNotIn("privado", str(self.panel()))

    def test_closing_a_web_session_cuts_it_at_once_and_only_it(self):
        pc, phone, tv = (self.open("playback/one", who) for who in (self.pc, self.phone, self.tv))
        key = next(s["id"] for s in self.panel()["web"] if s["agent"] == "Chrome · Windows")
        self.close(key)
        self.assertEqual([self.client.get(url, headers=who).status_code for url, who in
                          ((pc, self.pc), (phone, self.phone), (tv, self.tv))], [401, 200, 200])
        self.assertEqual(self.client.get("/api/v1/accounts/me", headers=self.pc).status_code, 401)
        self.assertEqual([s["agent"] for s in self.panel()["web"]], ["Safari · iPhone"])
        self.assertEqual(sorted(self.watching("platform")), [("roku",), ("web",)])
        change = self.client.get("/api/v1/admin/changes", headers=KEY).json()["items"][0]
        self.assertEqual([change[k] for k in ("action", "label", "after")],
                         ["session.close", "viewer · Chrome · Windows", {"closed": True}])
        self.close(key, 404)

    def test_a_session_that_has_not_been_used_since_is_listed_too(self):
        with self.app.store.db() as conn:
            conn.execute("DELETE FROM session_use")
        found = self.panel()["web"]
        self.assertEqual([(s["agent"], s["seen"], s["user"]) for s in found], [(None, None, "viewer")] * 2)
        self.assertAlmostEqual(found[0]["since"], time.time(), delta=5)
        self.close(found[0]["id"])

    def test_the_last_use_is_written_only_now_and_then(self):
        def writes():
            epoch, before = self.app.store.access_epoch, self.panel()["web"][0]["seen"]
            self.assertEqual(self.client.get("/api/v1/accounts/me", headers=self.phone).status_code, 200)
            self.assertIs(self.app.store.access_epoch, epoch)  # No descarta los permisos recordados.
            return self.panel()["web"][0]["seen"] != before
        with self.app.store.db() as conn:
            conn.execute("UPDATE session_use SET seen=seen-100")
        self.assertFalse(writes())
        with self.app.store.db() as conn:
            conn.execute("UPDATE session_use SET seen=seen-?", (accounts.SEEN_EVERY,))
        self.assertTrue(writes())

    def test_nobody_waits_to_write_the_last_use(self):
        with self.app.store.db() as conn:
            conn.execute("DELETE FROM session_use")
        with closing(sqlite3.connect(self.app.store.path, isolation_level=None)) as other:
            other.execute("BEGIN IMMEDIATE")
            start = time.monotonic()
            self.assertEqual(self.client.get("/api/v1/accounts/me", headers=self.pc).status_code, 200)
            self.assertLess(time.monotonic() - start, 2)
            other.execute("ROLLBACK")
        self.assertEqual(self.client.get("/api/v1/accounts/me", headers=self.pc).status_code, 200)
        self.assertEqual([s["agent"] for s in self.panel()["web"]], ["Chrome · Windows", None])
        for conn in self.app.store._idle:
            self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], 5000)

    def test_signing_out_forgets_the_browser(self):
        self.assertEqual(self.client.post("/api/v1/accounts/logout", headers=self.pc).status_code, 200)
        with self.app.store.db() as conn:
            self.assertEqual([tuple(r) for r in conn.execute("SELECT agent FROM session_use")], [("Safari · iPhone",)])

    def test_only_the_panel_can_see_or_close_and_never_the_real_identifier(self):
        key = self.panel()["web"][0]["id"]
        self.assertEqual(self.client.get("/api/v1/admin/sessions", headers=self.pc).status_code, 401)
        self.assertEqual(self.client.delete("/api/v1/admin/sessions/" + key, headers=self.pc).status_code, 401)
        with self.app.store.db() as conn:
            for (token_hash,) in conn.execute("SELECT token_hash FROM account_sessions").fetchall():
                self.assertNotIn(token_hash[:20], str(self.panel()))
        self.assertEqual(self.client.delete("/api/v1/admin/sessions/" + key, headers=KEY | {
            "Origin": "https://otra.example"}).status_code, 403)
