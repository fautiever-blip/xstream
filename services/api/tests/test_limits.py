import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient
from xstream.main import create_app
from xstream.store import Store, digest


class Limits(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.client = self.enterContext(TestClient(create_app(self.folder / "none", self.folder / "test")))

    def test_ip_comes_from_transport(self):
        for i in range(17):
            headers = {"X-Forwarded-For": f"192.0.2.{i}", "CF-Connecting-IP": f"192.0.2.{i}"}
            response = self.client.post("/api/v1/roku-links", headers=headers)
            self.assertEqual(response.status_code, 429 if i == 16 else 201)

    def test_json_size(self):
        data = b" " * (1024 * 1024 - 2) + b"{}"
        def send(body):
            return self.client.post("/api/v1/events", content=body, headers={"Content-Type": "application/json"})
        self.assertEqual(send(data).status_code, 401)
        self.assertEqual(send(data + b" ").status_code, 413)
        self.assertEqual(send(iter([data, b" "])).status_code, 413)

    def test_upgrade_does_not_renew_old_tokens(self):
        path = self.folder / "old"
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TABLE devices(id INTEGER PRIMARY KEY, user_id, name, platform,
                       token_hash, enabled, last_seen)""")
            db.execute("INSERT INTO devices VALUES(1,1,'TV','roku',?,1,NULL)", (digest("test"),))
        db.close()
        store = Store(path)
        self.addCleanup(store.close)
        with store.db() as db:
            self.assertGreater(db.execute("SELECT token_expires FROM devices").fetchone()[0], 0)
            db.execute("UPDATE devices SET token_expires=1")
        reopened = Store(path)
        self.addCleanup(reopened.close)
        with reopened.db() as db:
            self.assertEqual(db.execute("SELECT token_expires FROM devices").fetchone()[0], 1)
