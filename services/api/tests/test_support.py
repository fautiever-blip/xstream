import os
import sqlite3
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main, mock

from fastapi.testclient import TestClient

from tests.test_platform import fixture
from xstream import access, support
from xstream.main import create_app
from xstream.store import digest

LOGIN = {"username": "viewer", "password": "test-fixture-only"}
OLD = """CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1);
         CREATE TABLE tv_feedback (id INTEGER PRIMARY KEY, user_id INTEGER REFERENCES users(id), message TEXT, created INTEGER);
         INSERT INTO users(name) VALUES('Antigua'); INSERT INTO tv_feedback VALUES(7,1,'De antes',5);"""


class Support(TestCase):
    def setUp(self):
        folder = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for patch in (mock.patch.dict(os.environ, {
                "XSTREAM_ADMIN_TOKEN": "k" * 40, "XSTREAM_ACCESS_TEAM": "equipo.cloudflareaccess.com",
                "XSTREAM_ACCESS_AUD": "a" * 64, "XSTREAM_BOOTSTRAP_USERNAME": LOGIN["username"],
                "XSTREAM_BOOTSTRAP_PASSWORD": LOGIN["password"]}),
                mock.patch.object(access.Access, "email", lambda _, request: "ana@example.com")):
            patch.start()
            self.addCleanup(patch.stop)
        fixture(self.folder / "catalog.db")
        client = TestClient(create_app(self.folder / "catalog.db", self.folder / "state.db"), base_url="https://testserver")
        self.client = client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        self.app = self.client.app.state
        self.device, token = self.app.store.add_device(1, "Sala", "roku")
        self.tv = {"Authorization": "Bearer " + token}

    def web(self, body, expect=200):
        if not self.client.cookies:
            self.assertEqual(self.client.post("/api/v1/accounts/login", json=LOGIN).status_code, 200)
        response = self.client.post("/api/v1/accounts/feedback", json=body, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/143.0 Safari/537.36"})
        self.assertEqual(response.status_code, expect, response.text)

    def send(self, value="No carga", **more):
        response = self.client.post("/api/v1/tv/change", json={"kind": "feedback", "value": value} | more, headers=self.tv)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["message"]

    def admin(self, method, path, body=None, expect=200):
        response = self.client.request(method, "/api/v1/admin/" + path, json=body, headers={
            "Authorization": "Bearer " + "k" * 40, "X-Forwarded-For": "203.0.113.9"})
        self.assertEqual(response.status_code, expect, response.text)
        return response.json() if response.content else None

    def screen(self, page):
        return self.client.post("/api/v1/tv/view", json={"page": page}, headers=self.tv).json()

    def texts(self, page):
        return [node[5] for node in self.screen(page)["nodes"] if node[0] == "label"]

    def watch(self, ref, private=False):
        with self.app.store.db() as conn:
            code = digest(ref)
            conn.execute("INSERT INTO playback_grants(token_hash,legacy_id,device_id,expires,codec) VALUES(?,?,?,?,'h264')",
                         (code, ref, self.device, int(time.time()) + 14000 + conn.execute("SELECT COUNT(*) FROM playback_grants").fetchone()[0]))
            if private:
                conn.execute("INSERT INTO tv_private VALUES(?,?,?)", (self.device, "p", int(time.time()) + 900))
                conn.execute("INSERT INTO tv_playback VALUES(?,0,'p')", (code,))

    def only(self, *fields):
        items = self.admin("GET", "tickets")["items"]
        self.assertEqual(len(items), 1)
        return tuple(items[0][f] for f in fields)

    def test_a_web_report_reaches_the_panel_with_its_context(self):
        self.web({"reason": "Mala calidad", "message": " Se ve borroso ", "content": "one", "episode": 3,
                  "codec": "HEVC", "startup_ms": 2300, "app": "lo que diga el navegador"})
        self.assertEqual(
            self.only("user", "platform", "reason", "message", "content", "title", "episode", "codec", "startup_ms", "app", "device"),
            ("viewer", "web", "Mala calidad", "Se ve borroso", "one", "Dune", None, "HEVC", 2300, "Chrome · Windows", None))
        self.assertEqual(self.admin("GET", "overview")["tickets"], 1)

    def test_a_plain_comment_still_works_and_an_empty_one_does_not(self):
        self.web({"message": "Me gusta"})
        self.assertEqual(self.only("reason", "message", "title"), (None, "Me gusta", None))
        self.web({"message": "  ", "reason": " "}, 422)

    def test_needs_a_session(self):
        self.assertEqual(self.client.post("/api/v1/accounts/feedback", json={"message": "Hola"}).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/tv/change", json={"kind": "feedback", "value": "x"}).status_code, 401)

    def test_the_tv_report_says_what_was_last_opened(self):
        self.watch("one_e2")
        self.assertEqual(self.send(), support.SENT)
        self.assertEqual(self.only("platform", "device", "reason", "content", "title", "guessed"),
                         ("roku", "Sala", "No carga", "one", "Dune", 1))

    def test_what_the_tv_sends_wins_over_the_guess(self):
        self.watch("one")
        self.send(item="two", episode=4, codec="HEVC", startup_ms=900, app="0.7.4")
        self.assertEqual(self.only("content", "title", "guessed", "codec", "startup_ms", "app"),
                         ("two", "Dune Parte Dos", 0, "HEVC", 900, "0.7.4"))

    def test_never_mentions_the_private_area(self):
        self.watch("one")
        self.watch("secreto", private=True)
        self.assertNotIn("secreto", str(self.texts("0705")))
        self.send()
        self.assertEqual(self.only("content", "title"), ("one", "Dune"))
        self.send(value="Mala calidad", item="secreto")
        self.assertEqual([self.admin("GET", "tickets")["items"][0][f] for f in ("content", "title", "guessed")], [None, None, 0])
        self.app.guide = {"k1": {"name": "Canal privado", "channelCode": "x", "restricted": True},
                          "k2": {"name": "Noticias", "channelCode": "Not 1 ", "restricted": False}}
        self.assertEqual(support.describe(self.app, "k1", None), (None, None))
        self.watch("live_Not 1")
        self.assertEqual(support.last_watched(self.app, self.device), ("k2", None))
        self.assertEqual(support.describe(self.app, "k2", None), ("Noticias", None))

    def test_only_series_keep_the_episode(self):
        with mock.patch.object(self.app.catalog, "get_item", return_value={"name": "Serie", "programType": "teleplay"}):
            self.watch("serie_e12")
            self.send()
        self.assertEqual(self.only("title", "episode"), ("Serie", 12))

    def test_pressing_twice_does_not_open_two(self):
        for _ in range(3):
            self.send()
        self.only("id")
        self.assertIn("Reporte enviado", self.texts("0705"))

    def test_the_answer_reaches_the_client_on_web_and_tv(self):
        dot = lambda: "●" in self.texts("0202")
        self.assertFalse(dot())
        self.send(item="one")
        key = self.only("id")[0]
        answer = "Ya está arreglado. " * 12
        self.admin("POST", f"tickets/{key}/reply", {"message": answer}, 204)
        self.assertEqual(self.admin("GET", "tickets"), {"items": [], "more": False, "pending": 0})
        done = self.admin("GET", "tickets?closed=true")["items"][0]
        self.assertEqual((done["reply"], done["agent"]), (answer.strip(), "ana@example.com"))
        self.web({"message": "abre sesión"})
        self.assertEqual(self.client.get("/api/v1/accounts/library").json()["unread"], 1)
        notice = self.client.get("/api/v1/accounts/settings").json()["notifications"][0]
        self.assertEqual((notice["title"], notice["body"], notice["read"]), ("Respuesta de soporte · Dune", answer.strip(), 0))
        self.assertTrue(dot())
        body = next(n for n in self.screen("1001")["nodes"] if n[5] == answer.strip())
        self.assertEqual(body[4], 36 * 3)
        self.assertEqual(self.client.post("/api/v1/tv/change", json={"kind": "read"}, headers=self.tv).status_code, 200)
        self.assertFalse(dot())
        log = self.admin("GET", "changes")["items"][0]
        self.assertEqual((log["actor"], log["action"], log["label"], log["after"]),
                         ("ana@example.com", "ticket.reply", "viewer · No carga · Dune", {"reply": answer.strip()}))

    def test_close_and_open_again(self):
        self.send()
        key = self.only("id")[0]
        self.admin("PUT", f"tickets/{key}", {"closed": True}, 204)
        self.admin("PUT", f"tickets/{key}", {"closed": True}, 204)
        self.assertEqual(self.admin("GET", "tickets?closed=true")["items"][0]["id"], key)
        self.admin("PUT", f"tickets/{key}", {"closed": False}, 204)
        self.only("id")
        self.assertEqual([c["after"] for c in self.admin("GET", "changes")["items"]], [{"closed": False}, {"closed": True}])
        self.assertEqual(self.app.store.unread(1), 0)
        for method, path, body in (("PUT", "tickets/99", {"closed": True}), ("POST", "tickets/99/reply", {"message": "Hola"})):
            self.admin(method, path, body, 404)
        self.admin("POST", f"tickets/{key}/reply", {"message": "  "}, 422)

    def test_the_inbox_is_private(self):
        for method, path in (("GET", "tickets"), ("PUT", "tickets/1"), ("POST", "tickets/1/reply")):
            self.assertEqual(self.client.request(method, "/api/v1/admin/" + path, json={"closed": True, "message": "x"}).status_code, 401)

    def test_an_older_database_keeps_its_comments(self):
        with sqlite3.connect(self.folder / "old.db") as conn:
            conn.executescript(OLD)
        conn.close()
        for _ in range(2):
            with TestClient(create_app(self.folder / "none", self.folder / "old.db")) as client:
                with client.app.state.store.db() as conn:
                    item = support.tickets(conn, False, None, 5)["items"][0]
                self.assertEqual((item["id"], item["message"], item["user"], item["guessed"]), (7, "De antes", "Antigua", 0))

    def test_browser_names(self):
        for agent, name in {
            "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) AppleWebKit Version/19.0 Mobile Safari/604.1": "Safari · iPhone",
            "Mozilla/5.0 (Linux; Android 15) AppleWebKit Chrome/143.0 Mobile Safari/537.36": "Chrome · Android",
            "Mozilla/5.0 (Windows NT 10.0) Chrome/143.0 Safari/537.36 Edg/143.0": "Edge · Windows", "curl/8": None}.items():
            self.assertEqual(support.browser(agent), name)


if __name__ == "__main__":
    main()
