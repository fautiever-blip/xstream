import json
import sqlite3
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
