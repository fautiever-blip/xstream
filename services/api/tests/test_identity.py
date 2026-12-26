"""Alta con correo confirmado, acceso, recuperación, verificación en dos pasos y sesiones propias."""
import os
import re
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from tests.mailbox import Mailbox
from xstream import accounts, identity
from xstream.main import create_app
from xstream.store import digest

KEY = {"Authorization": "Bearer " + "k" * 40}
GOOD, OTHER = "tres palabras sueltas", "mesa verde bosque"
ANA = {"username": "ana.perez", "email": "Ana@Example.com", "password": GOOD}


class Identity(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory(ignore_cleanup_errors=True)))
        self.enterContext(patch.dict(os.environ, {
            "XSTREAM_ADMIN_TOKEN": "k" * 40, "XSTREAM_BOOTSTRAP_USERNAME": "viejo",
            "XSTREAM_BOOTSTRAP_PASSWORD": "test-fixture-only"}))
        self.now = time.time()
        for module in ("identity", "accounts", "mailer"):
            self.enterContext(patch(f"xstream.{module}.time.time", lambda: self.now))
        self.mail = Mailbox(self)
        self.app = create_app(self.folder / "none", self.folder / "state")
        self.client = self.enterContext(TestClient(self.app, base_url="https://testserver"))
        self.store = self.app.state.store

    def browser(self):
        """Otro navegador, sin cookies."""
        return TestClient(self.app, base_url="https://testserver")

    def post(self, path, body=None, expect=200, client=None, **kw):
        # Cada prueba mira una regla: el cupo por dirección se comprueba aparte.
        with patch.object(accounts, "client_ip", lambda request: "ip" + str(id(body)) + str(time.perf_counter_ns())):
            response = (client or self.client).post("/api/v1/accounts/" + path, json=body or {}, **kw)
        self.assertEqual(response.status_code, expect, response.text)
        return response.json()

    def me(self, client=None):
        response = (client or self.client).get("/api/v1/accounts/me")
        return response.json() if response.status_code == 200 else response.status_code

    def create(self, client=None, **fields):
        held = self.post("register", ANA | fields, 202, client)
        return self.post("verify", {"ticket": held["ticket"], "code": self.mail.code()}, 201, client)

    def rows(self, sql, *args):
        with self.store.db() as conn:
            return [tuple(r) for r in conn.execute(sql, args)]

    # -- alta

    def test_an_account_exists_only_after_confirming_the_email(self):
        held = self.post("register", ANA, 202)
        self.assertEqual(self.mail.sent[-1]["to"], ["Ana@Example.com"])
        self.assertEqual(self.rows("SELECT name FROM users"), [("viejo",)])
        self.post("login", {"username": "ana.perez", "password": GOOD}, 401)
        self.assertEqual(self.me(), 401)
        done = self.post("verify", {"ticket": held["ticket"], "code": self.mail.code()}, 201)
        self.assertEqual((done["username"], done["state"]), ("ana.perez", "trial"))
        account = self.me()
        self.assertEqual((account["plan"], account["entitled"], account["email"]), ("Prueba gratis", True, True))
        self.assertEqual(account["expires"], time.strftime("%Y-%m-%d", time.gmtime(self.now + 7 * 86400)))
        self.post("verify", {"ticket": held["ticket"], "code": self.mail.code()}, 410)

    def test_the_code_alone_or_guessed_is_useless(self):
        held = self.post("register", ANA, 202)
        code = self.mail.code()
        self.post("verify", {"ticket": "x" * 43, "code": code}, 410)
        wrong = f"{(int(code) + 1) % 10**6:06d}"
        for expected in (422,) * identity.ATTEMPTS:
            self.post("verify", {"ticket": held["ticket"], "code": wrong}, expected)
        self.post("verify", {"ticket": held["ticket"], "code": code}, 410)
        self.assertEqual(self.rows("SELECT count(*) FROM users"), [(1,)])

    def test_a_code_expires_and_can_be_sent_again(self):
        held = self.post("register", ANA, 202)
        first = self.mail.code()
        self.post("code", held, 429)  # Demasiado pronto.
        self.now += identity.RESEND_AFTER
        with patch("xstream.identity.secrets.randbelow", lambda n: (int(first) + 7) % n):
            self.post("code", held, 202)
        self.post("verify", {"ticket": held["ticket"], "code": first}, 422)
        self.now += identity.CODE_SECONDS + 1
        self.post("verify", {"ticket": held["ticket"], "code": self.mail.code()}, 410)
        self.post("code", held, 410)

    def test_an_email_with_an_account_gets_the_same_answer_and_no_second_trial(self):
        self.create()
        for email in ("ana@example.com", "ANA+otra@example.com"):
            held = self.post("register", {"username": "ana2", "email": email, "password": GOOD}, 202, self.browser())
            self.assertEqual(sorted(held), ["state", "ticket"])
            self.assertEqual(self.mail.sent[-1]["subject"], "Ya tienes una cuenta")
            self.assertIsNone(re.search(r"\d{6}", self.mail.sent[-1]["text"]))
            self.post("verify", {"ticket": held["ticket"], "code": "123456"}, 422)
        self.assertEqual(identity.inbox("A.na+x@GoogleMail.com"), identity.inbox("ana@gmail.com"))

    def test_two_people_after_the_same_name_or_email(self):
        first, second = self.post("register", ANA, 202), None
        code = self.mail.code()
        second = self.post("register", ANA | {"email": "luis@example.com"}, 202)
        self.post("verify", {"ticket": first["ticket"], "code": code}, 201)
        self.post("verify", {"ticket": second["ticket"], "code": self.mail.code()}, 409)
        self.post("register", ANA | {"username": "ANA.PEREZ", "email": "otra@example.com"}, 409)

    def test_weak_passwords_and_bad_emails(self):
        for password in ("corta", "contraseña2026!!", "1234567890ab", "aaaaaaaaaaaaaa", "ana.perez2026", "19900412-0412"):
            self.post("register", ANA | {"password": password}, 422)
        for email in ("ana", "ana@", "ana@example", "a b@example.com", "ana@example.com, otra@example.com", "ana@example.com\nBcc: x@y.zz"):
            self.post("register", ANA | {"email": email}, 422)
        self.assertEqual(self.mail.sent, [])

    def test_without_a_mail_key_nothing_is_half_done(self):
        with patch.dict(os.environ, {"XSTREAM_RESEND_KEY": ""}):
            self.post("register", ANA, 503)
            self.post("recover", {"email": "ana@example.com"}, 503)
        self.assertEqual(self.rows("SELECT count(*) FROM account_codes"), [(0,)])

    def test_mail_quota(self):
        for _ in range(5):
            self.post("recover", {"email": "nadie@example.com"}, 202)
        self.post("recover", {"email": "nadie@example.com"}, 429)
        self.now += 3601
        self.post("recover", {"email": "nadie@example.com"}, 202)
        with patch.dict(os.environ, {"XSTREAM_MAIL_DAILY": "0"}):
            self.post("register", ANA, 503)
        self.assertNotIn("example.com", str(self.rows("SELECT * FROM mail_log")))

    # -- acceso

    def test_sign_in_with_name_or_email(self):
        self.create()
        for name in ("ana.perez", "ANA.PEREZ", " ana@example.com ", "Ana@Example.com"):
            client = self.browser()
            self.assertEqual(self.post("login", {"username": name, "password": GOOD}, 200, client), {"username": "ana.perez"})
            self.assertEqual(self.me(client)["username"], "ana.perez")
        for name in ("ana.perez", "ana@example.com", "nadie", "nadie@example.com"):
            self.assertEqual(self.post("login", {"username": name, "password": "otra cosa"}, 401),
                             {"detail": "Usuario o clave incorrectos"})

    def test_guessing_from_many_addresses_is_stopped_but_not_the_owner(self):
        self.create()
        stranger = self.browser()
        for i in range(20):
            self.post("login", {"username": ("ana.perez", "ana@example.com")[i % 2], "password": "no es"}, 401, stranger)
        self.post("login", {"username": "ana.perez", "password": GOOD}, 429, stranger)
        for _ in range(20):
            self.post("login", {"username": "nadie", "password": "no es"}, 401, stranger)
        self.post("login", {"username": "nadie", "password": "no es"}, 429, stranger)
        self.client.cookies.delete("__Host-xstream")
        self.post("login", {"username": "ana.perez", "password": GOOD})

    def test_a_new_browser_is_announced_and_a_known_one_is_not(self):
        self.create()
        self.post("logout")
        self.post("login", {"username": "ana.perez", "password": GOOD})
        self.assertEqual(self.mail.subjects("Ana@Example.com"), ["Confirma tu correo"])
        self.post("login", {"username": "ana.perez", "password": GOOD}, 200, self.browser(), headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/143.0"})
        self.assertEqual(self.mail.subjects("Ana@Example.com")[1:], ["Nuevo acceso a tu cuenta"])
        self.assertIn("Chrome · Windows", self.mail.sent[-1]["text"])
        notes = self.client.get("/api/v1/accounts/settings").json()["notifications"]
        self.assertEqual([n["title"] for n in notes], ["Nuevo acceso a tu cuenta"])

    # -- recuperación

    def test_recovering_closes_everything_that_was_open(self):
        self.create()
        _, tv = self.store.add_device(2, "Sala", "roku")
        other = self.browser()
        held = self.post("recover", {"email": "ana@example.com"}, 202, other)
        body = held | {"code": self.mail.code(), "password": OTHER}
        self.post("reset", {"ticket": held["ticket"], "code": "000000" if self.mail.code() != "000000" else "000001", "password": OTHER}, 422, other)
        self.assertEqual(self.me()["username"], "ana.perez")
        body.pop("state")
        self.assertEqual(self.post("reset", body, 200, other), {"state": "password_changed"})
        self.assertEqual(self.me(), 401)
        self.assertIsNone(self.store.device(tv))
        self.assertEqual(self.mail.sent[-1]["subject"], "Contraseña cambiada")
        self.post("reset", body, 410, other)
        self.post("login", {"username": "ana.perez", "password": GOOD}, 401)
        self.post("login", {"username": "ana.perez", "password": OTHER})

    def test_recovery_never_tells_who_has_an_account(self):
        self.create()
        sent, answers = len(self.mail.sent), []
        for email in ("ana@example.com", "nadie@example.com"):
            held = self.post("recover", {"email": email}, 202)
            wrong = self.post("reset", {"ticket": held["ticket"], "code": "1111111", "password": OTHER}, 422)
            named = self.post("reset", {"ticket": held["ticket"], "code": "1111111", "password": "ana.perez2026"}, 422)
            answers.append((held["state"], wrong, named))
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(len(self.mail.sent), sent + 1)

    def test_a_weak_new_password_does_not_spend_the_code(self):
        self.create()
        held = self.post("recover", {"email": "ana@example.com"}, 202)
        for password in ("corta", "ana.perez2026"):
            self.post("reset", {"ticket": held["ticket"], "code": self.mail.code(), "password": password}, 422)
        self.post("reset", {"ticket": held["ticket"], "code": self.mail.code(), "password": OTHER})

    def test_a_code_only_serves_for_what_it_was_asked(self):
        signup = self.post("register", ANA, 202)
        code = self.mail.code()
        self.post("reset", {"ticket": signup["ticket"], "code": code, "password": OTHER}, 410)
        self.post("second-step", {"ticket": signup["ticket"], "code": code}, 410)
        self.post("verify", {"ticket": signup["ticket"], "code": code}, 201)
        held = self.post("recover", {"email": "ana@example.com"}, 202)
        self.post("verify", {"ticket": held["ticket"], "code": self.mail.code()}, 410)

    def test_the_panel_gives_a_link_that_works_once(self):
        def link(user, expect=200):
            response = self.client.post(f"/api/v1/admin/users/{user}/recovery", headers=KEY)
            self.assertEqual(response.status_code, expect, response.text)
            return response.json().get("url", "")
        first, second = link(1), link(1)
        self.assertRegex(second, r"^https://ogcorps\.com/#/recuperar/[A-Za-z0-9_-]{43}$")
        body = {"password": OTHER}
        self.post("reset", body | {"ticket": first[-43:]}, 410)  # Solo vale el último.
        self.post("reset", body | {"ticket": second[-43:]})
        self.post("reset", body | {"ticket": second[-43:]}, 410)
        self.post("login", {"username": "viejo", "password": OTHER})
        expired = link(1)
        self.now += identity.LINK_SECONDS + 1
        self.post("reset", body | {"ticket": expired[-43:]}, 410)
        link(9, 404)
        with self.store.db() as conn:
            conn.execute("INSERT INTO users(name) VALUES('Solo tele')")
        link(2, 409)
        entry = self.client.get("/api/v1/admin/changes", headers=KEY).json()["items"][0]
        self.assertEqual((entry["action"], entry["label"]), ("user.recovery", "viejo"))
        self.assertNotIn(second[-43:], str(self.rows("SELECT * FROM admin_changes")) + str(self.rows("SELECT * FROM account_codes")))

    # -- seguridad

    def turn_on(self):
        secret = self.post("second-step/start", {"password": GOOD})
        self.assertTrue(secret["qr"].startswith("data:image/png;base64,"))
        code = identity.totp(secret["secret"], int(self.now) // 30)
        return secret["secret"], self.post("second-step-confirm", {"code": code})["spare"]

    def test_totp_matches_the_standard(self):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # RFC 6238, apéndice B.
        self.assertEqual([identity.totp(secret, at // 30) for at in (59, 1111111109, 20000000000)], ["287082", "081804", "353130"])

    def test_the_second_step_is_asked_and_no_code_serves_twice(self):
        self.create()
        self.post("second-step/start", {"password": "no es"}, 401)
        secret, spare = self.turn_on()
        self.assertEqual(len(set(spare)), 8)
        client = self.browser()
        held = self.post("login", {"username": "ana.perez", "password": GOOD}, 200, client)
        self.assertEqual(held["state"], "second_step")
        self.assertEqual(self.me(client), 401)
        ticket = {"ticket": held["ticket"]}
        self.post("second-step", ticket | {"code": identity.totp(secret, int(self.now) // 30)}, 422, client)  # Ya usado.
        self.now += 30
        code = identity.totp(secret, int(self.now) // 30)
        self.post("second-step", ticket | {"code": code}, 200, client)
        self.assertEqual(self.me(client)["username"], "ana.perez")
        for proof, expect in ((spare[0].lower(), 200), (spare[0], 422), (spare[1].replace("-", " "), 200)):
            held = self.post("login", {"username": "ana.perez", "password": GOOD}, 200, client)
            self.post("second-step", {"ticket": held["ticket"], "code": proof}, expect, client)
        found = self.client.get("/api/v1/accounts/security").json()
        self.assertEqual((found["secondStep"], found["spare"]), (True, 6))
        self.post("second-step/start", {"password": GOOD}, 409)
        self.post("second-step/stop", {"password": GOOD})
        self.assertEqual(self.post("login", {"username": "ana.perez", "password": GOOD}, 200, client), {"username": "ana.perez"})

    def test_second_step_codes_cannot_be_guessed_from_many_addresses(self):
        self.create()
        self.turn_on()
        client, answers = self.browser(), []
        for _ in range(3):
            held = self.post("login", {"username": "ana.perez", "password": GOOD}, 200, client)
            for _ in range(4):
                with patch.object(accounts, "client_ip", lambda request: str(time.perf_counter_ns())):
                    answers.append(client.post("/api/v1/accounts/second-step", json={"ticket": held["ticket"], "code": "zzzzzz"}).status_code)
        self.assertEqual(answers, [422] * 10 + [429] * 2)

    def test_an_unconfirmed_second_step_locks_nobody_out(self):
        self.create()
        self.post("second-step/start", {"password": GOOD})
        self.post("second-step-confirm", {"code": "000000"}, 422)
        self.assertEqual(self.post("login", {"username": "ana.perez", "password": GOOD}, 200, self.browser()), {"username": "ana.perez"})

    def test_a_reset_by_email_keeps_the_second_step_and_the_panel_link_removes_it(self):
        self.create()
        self.turn_on()
        held = self.post("recover", {"email": "ana@example.com"}, 202)
        self.post("reset", {"ticket": held["ticket"], "code": self.mail.code(), "password": OTHER})
        self.assertEqual(self.post("login", {"username": "ana.perez", "password": OTHER})["state"], "second_step")
        url = self.client.post("/api/v1/admin/users/2/recovery", headers=KEY).json()["url"]
        self.post("reset", {"ticket": url[-43:], "password": GOOD})
        self.assertEqual(self.post("login", {"username": "ana.perez", "password": GOOD}), {"username": "ana.perez"})

    def test_adding_and_changing_the_email(self):
        self.post("login", {"username": "viejo", "password": "test-fixture-only"})
        self.assertFalse(self.me()["email"])
        self.post("email", {"email": "viejo@example.com", "password": "no es"}, 401)
        for email in ("viejo@example.com", "nuevo@example.com"):
            held = self.post("email", {"email": email, "password": "test-fixture-only"}, 202)
            self.assertEqual(self.post("verify", {"ticket": held["ticket"], "code": self.mail.code()}), {"state": "email_changed"})
            self.assertEqual(self.client.get("/api/v1/accounts/security").json()["email"], email)
        # El aviso llega al correo anterior, que es donde sirve.
        self.assertEqual(self.mail.subjects("viejo@example.com"), ["Confirma tu correo", "Correo de tu cuenta"])
        self.create(self.browser())
        held = self.post("email", {"email": "ana@example.com", "password": "test-fixture-only"}, 202)
        self.assertEqual(self.mail.sent[-1]["subject"], "Ya tienes una cuenta")
        self.post("verify", {"ticket": held["ticket"], "code": "123456"}, 422)

    def test_a_user_sees_and_closes_only_their_own_sessions(self):
        self.create()
        others = [self.browser() for _ in range(3)]
        for client in others:
            self.post("login", {"username": "ana.perez", "password": GOOD}, 200, client)
        stranger = self.browser()
        self.post("login", {"username": "viejo", "password": "test-fixture-only"}, 200, stranger)
        mine = self.client.get("/api/v1/accounts/security").json()["sessions"]
        self.assertEqual([len(mine), sum(s["current"] for s in mine)], [4, 1])
        foreign = stranger.get("/api/v1/accounts/security").json()["sessions"][0]["id"]
        self.post(f"sessions/{foreign}/close", None, 404)
        self.assertEqual(self.post(f"sessions/{next(s['id'] for s in mine if not s['current'])}/close"), {"closed": 1})
        self.assertEqual(sum(self.me(c) == 401 for c in others), 1)
        self.assertEqual(self.post("sessions/others/close"), {"closed": 2})
        self.assertEqual([self.me(c) for c in others], [401] * 3)
        self.assertEqual((self.me()["username"], self.me(stranger)["username"]), ("ana.perez", "viejo"))

    def test_everything_private_needs_a_session(self):
        for path, body in (("password", {"current": "a", "new": GOOD}), ("email", {"email": "a@example.com", "password": "a"}),
                           ("sessions/others/close", {}), ("second-step/start", {"password": "a"}),
                           ("second-step/stop", {"password": "a"}), ("second-step-confirm", {"code": "123456"})):
            self.post(path, body, 401)
        self.assertEqual(self.client.get("/api/v1/accounts/security").status_code, 401)
        self.assertEqual(self.client.post("/api/v1/admin/users/1/recovery").status_code, 401)

    def test_a_failed_delivery_is_noted_without_the_address(self):
        self.mail.status = 403
        with patch("builtins.print") as log:
            self.post("register", ANA, 202)
        self.assertEqual(log.call_args.args, ("[mail] Resend respondió", 403))

    def test_nothing_secret_is_stored_in_the_clear(self):
        self.create()
        held = self.post("recover", {"email": "ana@example.com"}, 202)
        stored = str(self.rows("SELECT * FROM account_codes") + self.rows("SELECT * FROM known_browsers") + self.rows("SELECT * FROM account_logins"))
        for secret in (held["ticket"], self.mail.code(), GOOD, self.client.cookies["__Host-xstream-known"]):
            self.assertNotIn(secret, stored)
        self.assertIn(digest(held["ticket"]), stored)
