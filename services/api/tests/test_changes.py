import json
import os
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main, mock

from fastapi.testclient import TestClient

from tests.test_platform import fixture
from xstream import access, changes
from xstream.main import create_app

ACCESS = {"XSTREAM_ADMIN_TOKEN": "k" * 40, "XSTREAM_ACCESS_TEAM": "equipo.cloudflareaccess.com",
          "XSTREAM_ACCESS_AUD": "a" * 64}


class ChangeLog(TestCase):
    def setUp(self):
        folder = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        for patch in (mock.patch.dict(os.environ, ACCESS),
                      mock.patch.object(access.Access, "email", lambda _, request: request.headers["x-correo"])):
            patch.start()
            self.addCleanup(patch.stop)
        fixture(Path(folder.name, "catalog.db"))
        self.app = create_app(Path(folder.name, "catalog.db"), Path(folder.name, "state.sqlite"))
        client = TestClient(self.app, raise_server_exceptions=False)
        self.client = client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)

    def call(self, method, path, body=None, who="ana@example.com", expect=204):
        headers = {"Authorization": "Bearer " + "k" * 40}
        if who:
            headers |= {"X-Forwarded-For": "203.0.113.9", "X-Correo": who}
        response = self.client.request(method, "/api/v1/admin/" + path, headers=headers, json=body)
        self.assertEqual(response.status_code, expect, response.text)
        return response.json() if response.content and expect < 500 else None

    def log(self, query=""):
        return self.call("GET", "changes" + query, expect=200)

    def test_every_change_keeps_who_what_and_the_values_before_and_after(self):
        user = self.call("POST", "users", {"name": "Casa"}, expect=201)["id"]
        self.call("PUT", f"users/{user}", {"name": "Casa Norte", "enabled": True}, who="luis@example.com")
        self.call("PUT", f"users/{user}/subscription", {"plan": "Casa", "expires_on": "2027-01-31"})
        self.call("PUT", f"users/{user}/subscription", {"plan": "Premium", "expires_on": None})
        device = self.call("POST", "devices", {"name": "Sala", "user_id": user, "platform": "roku"}, expect=201)
        self.call("PUT", f"devices/{device['id']}", {"enabled": False})
        self.call("PUT", "catalog/one", {"featured": True})
        self.call("PUT", "catalog/one", {"featured": True, "hidden": True})
        items = self.log()["items"][::-1]
        uid, did = str(user), str(device["id"])
        self.assertEqual([(i["actor"], i["action"], i["target"], i["label"], i["before"], i["after"]) for i in items], [
            ("ana@example.com", "user.create", uid, "Casa", None, {"name": "Casa", "enabled": True}),
            ("luis@example.com", "user.update", uid, "Casa", {"name": "Casa"}, {"name": "Casa Norte"}),
            ("ana@example.com", "subscription.update", uid, "Casa Norte", None,
             {"plan": "Casa", "expires_on": "2027-01-31", "enabled": True}),
            ("ana@example.com", "subscription.update", uid, "Casa Norte",
             {"plan": "Casa", "expires_on": "2027-01-31"}, {"plan": "Premium", "expires_on": None}),
            ("ana@example.com", "device.create", did, "Sala", None, {"user": "Casa Norte", "platform": "roku"}),
            ("ana@example.com", "device.update", did, "Sala · Casa Norte", {"enabled": True}, {"enabled": False}),
            ("ana@example.com", "title.update", "one", "Dune", {"featured": False}, {"featured": True}),
            ("ana@example.com", "title.update", "one", "Dune", {"hidden": False}, {"hidden": True}),
        ])
        self.assertNotIn(device["token"], json.dumps(items))

    def test_saving_without_changes_or_failing_leaves_no_trace(self):
        user = self.call("POST", "users", {"name": "Casa"}, expect=201)["id"]
        self.call("PUT", f"users/{user}/subscription", {"plan": "Casa"})
        known = self.log()
        self.call("PUT", f"users/{user}", {"name": "Casa", "enabled": True})
        self.call("PUT", f"users/{user}/subscription", {"plan": "Casa"})
        self.call("PUT", "catalog/one", {})
        self.call("PUT", "users/99", {"name": "Nadie"}, expect=404)
        self.call("PUT", "users/99/subscription", {"plan": "Casa"}, expect=404)
        self.call("POST", "devices", {"name": "Sala", "user_id": 99, "platform": "roku"}, expect=404)
        self.call("PUT", "devices/99", {"enabled": False}, expect=404)
        self.call("PUT", "catalog/nada", {"hidden": True}, expect=404)
        self.assertEqual(self.log(), known)

    def test_a_change_that_cannot_be_recorded_is_not_made(self):
        user = self.call("POST", "users", {"name": "Casa"}, expect=201)["id"]
        with mock.patch.object(changes, "pack", side_effect=RuntimeError):
            self.call("PUT", f"users/{user}", {"name": "Otra", "enabled": False}, expect=500)
            self.call("POST", "users", {"name": "Fantasma"}, expect=500)
        self.assertEqual([(u["name"], u["enabled"]) for u in self.call("GET", "overview", expect=200)["users"]],
                         [("Casa", 1)])

    def test_the_ssh_tunnel_has_no_email(self):
        self.call("POST", "users", {"name": "Casa"}, who=None, expect=201)
        self.assertIsNone(self.log()["items"][0]["actor"])

    def test_entries_cannot_be_edited_or_deleted(self):
        self.call("POST", "users", {"name": "Casa"}, expect=201)
        for sql in ("UPDATE admin_changes SET actor='otra@example.com'", "DELETE FROM admin_changes"):
            with self.assertRaises(sqlite3.IntegrityError), self.app.state.store.db() as conn:
                conn.execute(sql)
        self.assertEqual(self.log()["items"][0]["actor"], "ana@example.com")

    def test_pages_from_newest_to_oldest(self):
        for n in range(5):
            self.call("POST", "users", {"name": f"Casa {n}"}, expect=201)
        first = self.log("?limit=3")
        rest = self.log(f"?limit=3&before={first['items'][-1]['id']}")
        self.assertEqual([i["label"] for i in first["items"] + rest["items"]], [f"Casa {n}" for n in range(4, -1, -1)])
        self.assertEqual((first["more"], rest["more"]), (True, False))

    def test_the_panel_saves_from_its_own_address_and_nobody_else_does(self):
        panel, web, proxied = "https://admin.example.com", "https://ogcorps.com", {"X-Forwarded-For": "203.0.113.9"}
        key = {"Authorization": "Bearer " + "k" * 40, "X-Correo": "ana@example.com"}

        def save(origin, extra, path="admin/users"):
            return self.client.post("/api/v1/" + path, headers=key | extra | {"Origin": origin},
                                    json={"name": "Casa"}).status_code
        with mock.patch.dict(os.environ, {"XSTREAM_ADMIN_ORIGIN": panel}):
            self.assertEqual(save(panel, proxied), 201)
            tunnel = {"Host": "127.0.0.1:18094"}
            self.assertEqual(save("http://127.0.0.1:18094", tunnel), 201)
            for origin, extra in ((web, proxied), ("https://otra.example", proxied), ("null", proxied),
                                  ("http://127.0.0.1:18094", proxied | tunnel), ("http://127.0.0.1:9", tunnel),
                                  ("http://otra.example", {"Host": "otra.example"})):
                with self.subTest(origin):
                    self.assertEqual(save(origin, extra), 403)
            self.assertEqual(save(panel, proxied, "accounts/login"), 403)
            self.assertNotEqual(save(web, proxied, "accounts/login"), 403)
        self.assertEqual(save(web, proxied), 201)

    def test_the_log_is_private(self):
        self.assertEqual(self.client.get("/api/v1/admin/changes").status_code, 401)


if __name__ == "__main__":
    main()
