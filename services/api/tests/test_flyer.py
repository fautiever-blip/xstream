import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.mailbox import Mailbox
from xstream.main import create_app
from xstream.store import digest


class FlyerTrial(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.offer = "abcdefghijklmno"
        self.enterContext(patch.dict(os.environ, {"XSTREAM_FLYER_SHA256": digest(self.offer)}))
        self.client = self.enterContext(TestClient(
            create_app(root / "missing", root / "state"), base_url="https://testserver"))
        self.store = self.client.app.state.store
        self.mail = Mailbox(self)
        self.credentials = {"username": "test_month", "password": "tres palabras sueltas"}

    def register(self, **fields):
        return self.client.post("/api/v1/accounts/register", json={
            **self.credentials, "email": "mes@example.com", **fields})

    def verify(self, response):
        self.assertEqual(response.status_code, 202, response.text)
        return self.client.post("/api/v1/accounts/verify", json={
            "ticket": response.json()["ticket"], "code": self.mail.code()})

    def test_normal_invalid_disabled(self):
        self.assertEqual(self.register(campaign="x"*15).status_code, 410)
        with patch.dict(os.environ, {"XSTREAM_FLYER_SHA256": ""}):
            self.assertEqual(self.register(campaign=self.offer).status_code, 410)
        self.assertEqual(self.mail.sent, [])
        self.assertEqual(self.verify(self.register()).status_code, 201)
        self.assertEqual(self.client.get("/api/v1/accounts/me").json()["plan"], "Prueba gratis")
        self.assertEqual(self.register(campaign=self.offer).status_code, 409)

    def test_trial_is_exact_and_nonrenewable(self):
        response = self.verify(self.register(campaign=self.offer))
        self.assertEqual(response.status_code, 201)
        until = response.json()["trialUntil"]
        self.assertLessEqual(abs(until - int(time.time()) - 2592000), 2)
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("Secure", response.headers["set-cookie"])
        account = self.client.get("/api/v1/accounts/me").json()
        self.assertTrue(account["entitled"])
        self.assertEqual(account["plan"], "Individual")
        self.assertEqual(account["trialUntil"], until)
        with self.store.db() as db:
            uid = db.execute("SELECT user_id FROM flyer_trials").fetchone()[0]
        _, key = self.store.add_device(uid, "TV", "roku")
        self.assertTrue(self.store.device(key))
        self.assertEqual(self.register(campaign=self.offer).status_code, 409)
        self.client.post("/api/v1/accounts/logout")
        self.assertEqual(self.register(campaign=self.offer, username="TEST_MONTH").status_code, 409)
        self.client.post("/api/v1/accounts/login", json=self.credentials)
        self.assertEqual(self.client.get("/api/v1/accounts/me").json()["trialUntil"], until)
        with self.store.db() as db:
            db.execute("UPDATE flyer_trials SET started_at=unixepoch()-2592000, ends_at=unixepoch()")
        self.assertFalse(self.client.get("/api/v1/accounts/me").json()["entitled"])
        self.assertIsNone(self.store.device(key))
        with self.store.db() as db:
            db.execute("UPDATE subscriptions SET plan='Casa', expires_on=NULL WHERE user_id=?", (uid,))
        self.assertTrue(self.store.device(key))
        self.assertIsNone(self.client.get("/api/v1/accounts/me").json()["trialUntil"])
