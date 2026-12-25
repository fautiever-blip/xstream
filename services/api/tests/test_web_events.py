"""La web informa de arranques, parones y errores con su sesión, sin dispositivo."""
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from xstream.main import create_app

LOGIN = {"username": "viewer", "password": "test-fixture-only"}
STALL = {"name": "stall", "kind": "vod", "key": "abc", "codec": "hevc", "ms": 4200, "position": 61}


class WebEvents(TestCase):
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "state"
        self.enterContext(patch.dict(os.environ, {
            "XSTREAM_BOOTSTRAP_USERNAME": LOGIN["username"], "XSTREAM_BOOTSTRAP_PASSWORD": LOGIN["password"]}))
        self.client = self.enterContext(TestClient(
            create_app(path.with_name("empty"), path), base_url="https://testserver"))
        self.store = self.client.app.state.store

    def send(self, body):
        out = io.StringIO()
        with redirect_stdout(out):
            status = self.client.post("/api/v1/events/web", json=body).status_code
        return status, out.getvalue()

    def login(self):
        self.assertTrue(self.client.post("/api/v1/accounts/login", json=LOGIN).is_success)

    def rows(self):
        with self.store.db() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM web_events ORDER BY id")]

    def test_needs_a_web_session(self):
        self.assertEqual(self.send(STALL), (401, ""))
        self.assertEqual(self.rows(), [])

    def test_problems_reach_the_table_and_the_log_without_the_account(self):
        self.login()
        status, log = self.send(STALL)
        self.assertEqual(status, 204)
        row = self.rows()[0]
        self.assertEqual({k: row[k] for k in STALL}, STALL)
        self.assertEqual(row["user_id"], 1)
        self.assertEqual(json.loads(log.removeprefix("[web] ")), {**STALL, "episode": 1})

    def test_normal_starts_count_in_the_panel_but_not_in_the_log(self):
        self.login()
        for body in ({"name": "play_request"}, {"name": "first_frame", "ms": 3000}):
            self.assertEqual(self.send({"kind": "live", "key": "24h☆", **body}), (204, ""))
        stats = self.store.stats()
        self.assertEqual(stats["events30m"], {"play_request": 1, "first_frame": 1})
        self.assertEqual((stats["startupSamples30m"], stats["avgStartupMs30m"]), (1, 3000))

    def test_text_cannot_forge_another_log_line(self):
        self.login()
        _, log = self.send({**STALL, "name": "play_error", "detail": "x\n[web] falso"})
        self.assertEqual(log.count("\n"), 1)

    def test_rejects_what_the_player_never_sends(self):
        self.login()
        for bad in ({"name": "otro"}, {"kind": "x"}, {"key": ""}, {"ms": -1}, {"detail": "x" * 121}):
            self.assertEqual(self.send({**STALL, **bad})[0], 422, bad)

    def test_reporting_keeps_playback_permissions_in_memory(self):
        self.login()
        epoch = self.store.access_epoch
        self.send(STALL)
        self.assertIs(self.store.access_epoch, epoch)
