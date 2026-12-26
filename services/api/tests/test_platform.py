import json
import sqlite3
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os

from fastapi.testclient import TestClient

from xstream.accounts import hash_password
from xstream.main import create_app


def fixture(path):
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE titles(
                contentId TEXT PRIMARY KEY, programType TEXT, name TEXT, name_norm TEXT,
                alias_norm TEXT, tags TEXT, score_num REAL, updated_num INTEGER, item_json TEXT
            );
            CREATE VIRTUAL TABLE titles_fts USING fts5(
                contentId UNINDEXED, programType UNINDEXED, name_norm, alias_norm,
                score_num UNINDEXED, updated_num UNINDEXED, tokenize='trigram'
            );
        """)
        for key, name, genre in [
            ("one", "Dune", "Drama"), ("two", "Dune Parte Dos", "Aventura"),
            ("three", "Arrival", "Drama"),
        ]:
            item = {"contentId": key, "name": name, "programType": "movie",
                    "tags": genre, "actorDisplay": "Actriz de prueba"}
            conn.execute("INSERT INTO titles VALUES(?,?,?,?,?,?,?,?,?)", (
                key, "movie", name, name.lower(), "", genre, 8, 1, json.dumps(item),
            ))
            conn.execute("INSERT INTO titles_fts VALUES(?,?,?,?,?,?)", (
                key, "movie", name.lower(), "", 8, 1,
            ))


class PlatformTest(TestCase):
    def test_panel_password_and_token_keep_local_access_separate(self):
        settings = {
            "XSTREAM_ADMIN_TOKEN": "t" * 40,
            "XSTREAM_ADMIN_PASSWORD_HASH": hash_password("test-panel-password"),
            "XSTREAM_LOCAL_ADMIN_HASH": hash_password("test-local-only"),
        }
        with TemporaryDirectory() as folder, patch.dict(os.environ, settings):
            root = Path(folder)
            with TestClient(create_app(root / "empty", root / "state.db")) as client:
                def overview(key):
                    return client.get("/api/v1/admin/overview", headers={
                        "Authorization": "Bearer " + key, "X-Forwarded-For": "192.0.2.1",
                    }).status_code

                self.assertEqual(overview("test-panel-password"), 200)
                self.assertEqual(overview("t" * 40), 200)
                self.assertEqual(overview("test-local-only"), 401)
                self.assertEqual(overview("test-wrong-password"), 401)
                del os.environ["XSTREAM_ADMIN_PASSWORD_HASH"]
                self.assertEqual(overview("test-panel-password"), 401)

    def test_catalog_search_and_editorial(self):
        with TemporaryDirectory() as folder:
            db = Path(folder) / "catalog.db"
            fixture(db)
            with patch.dict(os.environ, {"XSTREAM_ADMIN_TOKEN": "a" * 40}):
                with TestClient(create_app(db, Path(folder) / "state.db")) as client:
                    headers = {"Authorization": "Bearer " + "a" * 40}
                    page = client.get("/api/v1/catalog", params={"q": "Dune", "genre": "Drama"}).json()
                    assert page["total"] == 1
                    assert page["items"][0]["contentId"] == "one"
                    assert client.get("/api/v1/catalog", params={"q": "none", "genre": "Drama"}).json()["total"] == 0
                    assert client.get("/api/v1/catalog", params={"actor": "Actriz de prueba"}).json()["total"] == 3
                    assert client.get("/api/v1/catalog/one").json()["item"]["contentId"] == "one"
                    assert client.put("/api/v1/admin/catalog/one", headers=headers, json={"hidden": True}).status_code == 204
                    assert client.get("/api/v1/catalog/one").status_code == 404
                    assert client.get("/api/v1/catalog?limit=1&offset=1&sort=name").json()["items"][0]["contentId"] == "two"
                    assert client.get("/api/v1/admin/catalog-search?q=Dune", headers=headers).json()["total"] == 2
                    assert client.put("/api/v1/admin/catalog/two", headers=headers, json={"featured": True}).status_code == 204
                    assert client.get("/api/v1/catalog/featured").json()["items"][0]["contentId"] == "two"

    def test_device_entitlement_and_events(self):
        with TemporaryDirectory() as folder:
            with patch.dict(os.environ, {"XSTREAM_ADMIN_TOKEN": "b" * 40, "XSTREAM_GA4_PROPERTY_ID": ""}):
                with TestClient(create_app(Path(folder) / "missing", Path(folder) / "state.db")) as client:
                    admin = {"Authorization": "Bearer " + "b" * 40}
                    assert client.get("/api/v1/admin/overview").status_code == 401
                    assert client.get("/api/v1/admin/analytics", headers=admin).json()["state"] == "unconfigured"
                    assert client.get("/admin/").status_code == 200
                    assert client.get("/brand-assets/logo.svg").status_code == 200
                    assert client.post("/api/v1/admin/users", headers=admin, json={"name": "    "}).status_code == 422
                    user = client.post("/api/v1/admin/users", headers=admin, json={"name": "Casa"})
                    assert user.status_code == 201
                    uid = user.json()["id"]
                    result = client.post("/api/v1/admin/devices", headers=admin, json={
                        "user_id": uid, "name": "Sala", "platform": "roku"
                    })
                    assert result.status_code == 201
                    device = result.json()
                    auth = {"Authorization": "Bearer " + device["token"]}
                    event = {"name": "first_frame", "startup_ms": 340}
                    assert client.post("/api/v1/events", headers=auth, json=event).status_code == 401
                    path = f"/api/v1/admin/users/{uid}/subscription"
                    assert client.put(path, headers=admin, json={"plan": "Casa", "expires_on": "2000-01-01"}).status_code == 204
                    assert client.post("/api/v1/playback/one", headers=auth, json={}).status_code == 401
                    assert client.put(path, headers=admin, json={"plan": "Casa"}).status_code == 204
                    assert client.post("/api/v1/events", headers=auth, json=event).status_code == 204
                    stats = client.get("/api/v1/admin/overview", headers=admin).json()
                    assert stats["local"]["devicesActive2m"] == 1
                    assert stats["local"]["avgStartupMs30m"] == 340
                    assert device["token"] not in json.dumps(stats)
                    assert client.put(f"/api/v1/admin/devices/{device['id']}", headers=admin, json={"enabled": False}).status_code == 204
                    assert client.post("/api/v1/events", headers=auth, json=event).status_code == 401
                    assert client.get("/api/v1/admin/overview", headers=admin).json()["local"]["devicesActive2m"] == 0


class LibraryTest(TestCase):
    """Favoritos e historial piden todas sus fichas al catálogo en una sola consulta."""

    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        fixture(folder / "catalog.db")
        login = {"username": "viewer", "password": "test-fixture-only"}
        self.enterContext(patch.dict(os.environ, {"XSTREAM_BOOTSTRAP_USERNAME": login["username"],
                                                  "XSTREAM_BOOTSTRAP_PASSWORD": login["password"]}))
        self.client = self.enterContext(TestClient(
            create_app(folder / "catalog.db", folder / "state.db"), base_url="https://testserver"))
        self.app = self.client.app.state
        self.tv = {"Authorization": "Bearer " + self.app.store.add_device(1, "Sala", "roku")[1]}
        self.assertEqual(self.client.post("/api/v1/accounts/login", json=login).status_code, 200)
        self.now = int(time.time())

    def fill(self, saved, seen):
        """Sustituye la biblioteca, de lo más reciente a lo más antiguo. ``seen`` va con su posición, de 600 s."""
        with self.app.store.db() as conn:
            conn.execute("DELETE FROM account_saved")
            conn.execute("DELETE FROM account_progress")
            conn.executemany("INSERT INTO account_saved VALUES(1,?,?)", [(k, self.now - n) for n, k in enumerate(saved)])
            conn.executemany("INSERT INTO account_progress VALUES(1,?,2,?,600000,?)",
                             [(k, ms, self.now - n) for n, (k, ms) in enumerate(seen.items())])

    def read(self, path, headers=None):
        queries = []
        self.app.catalog._conn.set_trace_callback(queries.append)
        response = self.client.get("/api/v1/" + path, headers=headers)
        self.app.catalog._conn.set_trace_callback(None)
        self.assertEqual((response.status_code, response.headers["content-type"]), (200, "application/json"))
        self.assertEqual(len(queries), 1, queries)
        return response.json()

    def items(self, *keys):
        return [self.app.catalog.get_item(key) for key in keys]

    def test_tv(self):
        self.assertEqual(self.read("favorites", self.tv), {"ids": [], "items": []})
        self.assertEqual(self.read("history", self.tv), {"items": []})
        keys = ["three", "retired", "one"] + [f"old{n}" for n in range(127)]
        self.fill(keys[:3], dict.fromkeys(keys, 61000))
        self.assertEqual(self.read("favorites", self.tv), {"ids": keys[:3], "items": self.items("three", "one")})
        seen = self.read("history", self.tv)["items"]
        self.assertEqual([row["content_id"] for row in seen], keys[:100])
        common = {"position_ms": 61000, "duration_ms": 600000, "episode": 2}
        self.assertEqual(seen[:3], [
            {"content_id": "three", "title": "Arrival", "program_type": "movie", "updated": self.now} | common,
            {"content_id": "retired", "title": None, "program_type": None, "updated": self.now - 1} | common,
            {"content_id": "one", "title": "Dune", "program_type": "movie", "updated": self.now - 2} | common])
        # El tope es de esa ruta: la pantalla Historial de la TV sigue paginando entera.
        screen = self.client.post("/api/v1/tv/view", json={"page": "0806", "offset": 110}, headers=self.tv).json()
        self.assertIn("next", [control["id"] for control in screen["controls"]])

    def test_web(self):
        self.assertEqual(self.read("accounts/library"), {"list": [], "history": [], "unread": 0})
        old = [f"old{n}" for n in range(130)]
        # Entran 120 guardados y 24 vistos: "one" es el último de cada lista y "two" ya queda fuera.
        self.fill([*old[:119], "one", "two"], dict.fromkeys([*old[:23], "one", "two"], 61000))
        body = self.read("accounts/library")
        self.assertEqual(body["list"], self.items("one"))
        self.assertEqual([row["item"] for row in body["history"]], self.items("one"))
        # Lo oculto y lo retirado no aparece, y lo terminado tampoco sigue en el historial.
        with self.app.store.db() as conn:
            conn.execute("INSERT INTO catalog_overrides VALUES('two',0,1)")
        self.fill(["three", "retired", "two", "one"], {"two": 61000, "retired": 61000, "three": 595000, "one": 61000})
        self.assertEqual(self.read("accounts/library"), {
            "list": self.items("three", "one"),
            "history": [{"item": self.items("one")[0], "time": 61, "duration": 600, "episode": 2,
                         "updated": (self.now - 3) * 1000}],
            "unread": 0})
