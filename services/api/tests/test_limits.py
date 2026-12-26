import os
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from tests.mailbox import Mailbox
from xstream import accounts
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


class Contention(TestCase):
    """SQLite admite un solo escritor. Lo que se pide a menudo no escribe, y nadie retiene la base."""
    password = "test-fixture-only"

    @classmethod
    def setUpClass(cls):
        cls.admin = accounts.hash_password("short-admin-key")

    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "XSTREAM_BOOTSTRAP_USERNAME": "viewer", "XSTREAM_BOOTSTRAP_PASSWORD": self.password,
            "XSTREAM_ADMIN_TOKEN": "t" * 40, "XSTREAM_ADMIN_PASSWORD_HASH": self.admin}))
        # Reloj parado: si la ventana cambiara a mitad de una prueba, la cuenta empezaría de cero.
        self.now = time.time()
        self.enterContext(patch("xstream.accounts.time.time", lambda: self.now))
        self.client = self.start()
        self.app = self.client.app.state
        self.tv = {"Authorization": "Bearer " + self.app.store.add_device(1, "Sala", "roku")[1]}

    def start(self):
        return self.enterContext(TestClient(
            create_app(self.folder / "none", self.folder / "state"), base_url="https://testserver"))

    def post(self, path, json=None, client=None, **kw):
        return (client or self.client).post("/api/v1/" + path, json=json or {}, **kw)

    def login(self, password="wrong-password", client=None):
        return self.post("accounts/login", {"username": "viewer", "password": password}, client).status_code

    def other(self, **kw):
        return closing(sqlite3.connect(self.folder / "state", isolation_level=None, **kw))

    @contextmanager
    def busy(self):
        """Otra petición está escribiendo: quien necesite escribir espera cinco segundos y falla."""
        with self.other() as conn:
            conn.execute("BEGIN IMMEDIATE")
            yield
            conn.execute("ROLLBACK")

    def used(self, group, times):
        for _ in range(times):
            self.app.attempts.add(group + ":testclient")

    def test_frequent_requests_do_not_wait_for_a_writer(self):
        link = self.post("roku-links").json()
        self.assertEqual(self.login(self.password), 200)
        cookie = dict(self.client.cookies)
        self.client.cookies.clear()
        self.app.guide, self.app.guide_until = {}, time.monotonic() + 60
        with self.busy():
            for _ in range(3):
                self.assertEqual(self.post(f"roku-links/{link['code']}/poll", {"claim": link["claim"]}).json(),
                                 {"state": "waiting"})
            self.assertEqual(self.client.get("/api/v1/roku-links/" + link["code"]).status_code, 200)
            for path, body in (("preload", {"key": "a"}), ("playback/a", {})):
                self.assertEqual(self.post(path, body).status_code, 401, path)
            for path, body in (("tv/preload", {"kind": "live", "item": "a"}), ("tv/playback/live/a", {})):
                self.assertEqual(self.post(path, body, headers=self.tv).status_code, 404, path)
            self.assertEqual(self.post("tv/favorites", {"code": "A", "present": True}, cookies=cookie).status_code, 404)

    def test_frequent_requests_keep_their_limit(self):
        code = "c" * 24
        for group, maximum, path, body, answer in (
                ("poll", 1200, f"roku-links/{code}/poll", {"claim": "x" * 48}, 410),
                ("playback", 60, "playback/a", {}, 401), ("preload", 120, "preload", {"key": "a"}, 401)):
            self.used(group, maximum - 1)
            self.assertEqual([self.post(path, body).status_code for _ in range(2)], [answer, 429], group)
        # La web y la TV comparten cupo.
        for path, body in (("tv/preload", {"item": "a"}), ("tv/playback/live/a", {})):
            self.assertEqual(self.post(path, body, headers=self.tv).status_code, 429, path)
        self.used("link-info", 59)
        self.assertEqual([self.client.get("/api/v1/roku-links/" + code).status_code for _ in range(2)], [410, 429])
        self.app.attempts.add("catalog:192.0.2.1")  # Otra dirección tiene su propia cuenta.
        self.assertEqual(self.app.attempts.add("catalog:192.0.2.2"), 1)

    def test_a_new_window_starts_from_zero(self):
        self.used("playback", 60)
        self.assertEqual(self.post("playback/a").status_code, 429)
        for _ in range(12):
            self.login()
        self.assertEqual(self.login(), 429)
        self.now += accounts.WINDOW
        self.assertEqual(self.post("playback/a").status_code, 401)
        self.assertEqual(self.login(), 401)

    def test_account_limits_survive_a_restart(self):
        self.assertEqual({self.login() for _ in range(12)}, {401})
        self.assertEqual(self.login(self.password), 429)
        self.assertEqual(self.login(self.password, self.start()), 429)

    def test_a_blocked_address_stops_writing(self):
        for _ in range(13):
            self.login()
        with self.busy():
            self.assertEqual({self.login() for _ in range(20)}, {429})

    def test_right_admin_key_clears_the_count(self):
        def read(key):
            return self.client.get("/api/v1/admin/overview", headers={"Authorization": "Bearer " + key}).status_code
        self.assertEqual({read("short-admin-key") for _ in range(14)}, {200})
        self.assertEqual({read("wrong-admin-key") for _ in range(12)}, {401})
        self.assertEqual(read("short-admin-key"), 429)
        self.assertEqual(read("t" * 40), 200)

    def test_threads_do_not_lose_attempts(self):
        attempts = accounts.Attempts()
        self.addCleanup(sys.setswitchinterval, sys.getswitchinterval())
        sys.setswitchinterval(1e-6)
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda _: [attempts.add("a") for _ in range(500)], range(4)))
            self.assertEqual(attempts.add("a"), 2001)

    def change(self, kind, value):
        return self.post("tv/change", {"kind": kind, "value": value}, headers=self.tv)

    def hooked(self, action):
        """Ejecuta ``action`` cada vez que se calcula un hash de clave o de PIN. Devuelve las llamadas."""
        real, calls = accounts.hash_password, []

        def slow(*args):
            calls.append(args)
            action()
            return real(*args)
        self.enterContext(patch("xstream.accounts.hash_password", slow))
        self.enterContext(patch("xstream.tv.hash_password", slow))
        return calls

    def test_hashes_are_never_computed_inside_a_write(self):
        self.assertEqual(self.login(self.password), 200)

        def free():
            with self.other(timeout=0) as conn:  # Falla al momento si alguien tiene el candado.
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("ROLLBACK")
        calls = self.hooked(free)
        Mailbox(self)
        self.assertEqual(self.post("accounts/register", {
            "username": "new", "email": "new@example.com", "password": "tres palabras sueltas"}).status_code, 202)
        self.assertEqual(len(calls), 1)
        for kind in ("pin", "unlock", "pin"):  # Crearlo, usarlo y quitarlo.
            self.assertEqual(self.change(kind, "1234").status_code, 200)
        self.assertEqual(len(calls), 4)
        body = {"current": self.password, "new": "otras palabras sueltas"}
        self.assertEqual(self.post("accounts/password", body).status_code, 200)
        self.assertEqual(len(calls), 6)
        self.assertEqual(self.login("otras palabras sueltas"), 200)

    def test_a_password_changed_meanwhile_is_not_overwritten(self):
        self.assertEqual(self.login(self.password), 200)

        def change():
            with self.other() as conn:
                conn.execute("UPDATE account_logins SET password_hash='00:11'")
        self.hooked(change)
        body = {"current": self.password, "new": "otras palabras sueltas"}
        self.assertEqual(self.post("accounts/password", body).status_code, 401)
        with self.other() as conn:
            self.assertEqual(conn.execute("SELECT password_hash FROM account_logins").fetchone()[0], "00:11")
            self.assertEqual(conn.execute("SELECT count(*) FROM account_sessions").fetchone()[0], 1)

    def test_a_pin_changed_meanwhile_is_not_used(self):
        self.assertEqual(self.change("pin", "1234").status_code, 200)

        def change():
            with self.other() as conn:
                conn.execute("UPDATE tv_options SET pin='00:11'")
        self.hooked(change)
        for kind in ("unlock", "pin"):
            with self.other() as conn:
                conn.execute("UPDATE tv_options SET pin=?", (accounts.hash_password("1234"),))
            self.assertEqual(self.change(kind, "1234").status_code, 409, kind)
        with self.other() as conn:
            self.assertEqual(conn.execute("SELECT pin FROM tv_options").fetchone()[0], "00:11")
            self.assertEqual(conn.execute("SELECT count(*) FROM tv_private").fetchone()[0], 0)

    def test_a_link_is_redeemed_once(self):
        link = self.post("roku-links").json()
        path, claim = f"roku-links/{link['code']}/", {"claim": link["claim"]}
        self.assertEqual(self.login(self.password), 200)
        self.assertEqual(self.post(path + "approve").status_code, 200)
        test, real = self, self.app.store.db

        class Late:
            """Otro sondeo canjea el enlace justo antes de que este tome el candado."""
            def __init__(self, conn):
                self.conn = conn

            def execute(self, sql, *args):
                if sql == "BEGIN IMMEDIATE":
                    with test.other() as conn:
                        conn.execute("DELETE FROM roku_links")
                return self.conn.execute(sql, *args)

        @contextmanager
        def db(*args, **kw):
            with real(*args, **kw) as conn:
                yield Late(conn)
        with patch.object(self.app.store, "db", db):
            self.assertEqual(self.post(path + "poll", claim).status_code, 410)
        with self.other() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM devices").fetchone()[0], 1)
