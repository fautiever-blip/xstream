"""Cada reproducción de una tele queda con su título, y el panel enseña lo que tardó y lo que falló."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from tests.test_platform import fixture
from xstream import quality
from xstream.main import create_app
from xstream.store import digest

LOGIN = {"username": "viewer", "password": "test-fixture-only"}
KEY = {"Authorization": "Bearer " + "k" * 40}


class Quality(TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory(ignore_cleanup_errors=True)))
        self.enterContext(patch.dict(os.environ, {
            "XSTREAM_ADMIN_TOKEN": "k" * 40, "XSTREAM_BOOTSTRAP_USERNAME": LOGIN["username"],
            "XSTREAM_BOOTSTRAP_PASSWORD": LOGIN["password"]}))
        fixture(folder / "catalog.db")
        self.client = self.enterContext(TestClient(
            create_app(folder / "catalog.db", folder / "state.db"), base_url="https://testserver"))
        self.app = self.client.app.state
        self.app.direct_live = False
        self.app.upstream._transport = httpx.MockTransport(self.origin)
        self.down, self.cause = False, None
        self.device, token = self.app.store.add_device(1, "Sala", "roku")
        self.tv = {"Authorization": "Bearer " + token}

    def origin(self, request):
        path = request.url.path
        if path == "/api/live":
            return httpx.Response(200, json={"items": [
                {"name": "Noticias", "channelCode": "N1", "restricted": "0"},
                {"name": "Canal privado", "channelCode": "P1", "restricted": "1"}]})
        if path == "/api/live/off":
            return httpx.Response(200, json={"off": {"N1": 1700000000, "P1": 1700000000}})
        if self.down is True:
            return httpx.Response(502)
        if self.down == "server":
            raise httpx.ConnectError("fixture")
        if self.cause:
            return httpx.Response(410 if self.cause == "off" else 502, json={"error": "fixture", "cause": self.cause})
        if path.startswith("/api/live/play/"):
            ref = "live_" + path.rsplit("/", 1)[1]
            return httpx.Response(200, json={"sessionId": ref, "hls": f"/live_proxy/{ref}.m3u8"})
        if path.startswith("/api/play/"):
            ref = path.rsplit("/", 1)[1]
            return httpx.Response(200, json={"sessionId": ref, "hlsH264": f"/hls_h264/{ref}.m3u8", "encodeFormat": "h265"})
        return httpx.Response(404)

    def play(self, title="one", expect=200, **more):
        response = self.client.post("/api/v1/playback/" + title, json=more, headers=self.tv)
        self.assertEqual(response.status_code, expect, response.text)

    def live(self, code, access="", expect=200):
        response = self.client.post("/api/v1/tv/playback/live/" + digest(code), json={"access": access}, headers=self.tv)
        self.assertEqual(response.status_code, expect, response.text)

    def event(self, name, ms=None):
        body = {"name": name} | ({} if ms is None else {"startup_ms": ms})
        self.assertEqual(self.client.post("/api/v1/events", json=body, headers=self.tv).status_code, 204)

    def web(self, name, **more):
        if not self.client.cookies:
            self.assertEqual(self.client.post("/api/v1/accounts/login", json=LOGIN).status_code, 200)
        body = {"name": name, "kind": "vod", "key": "one"} | more
        self.assertEqual(self.client.post("/api/v1/events/web", json=body).status_code, 204)

    def report(self, days=7):
        response = self.client.get(f"/api/v1/admin/quality?days={days}", headers=KEY)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def age(self, seconds):
        with self.app.store.db() as conn:
            conn.execute("UPDATE plays SET ts=ts-?", (seconds,))

    def only(self, group, *fields):
        items = self.report()[group]
        self.assertEqual(len(items), 1, items)
        return tuple(items[0][f] for f in fields)

    def test_a_player_failure_says_which_title_it_was(self):
        self.play("two", hevc=True)
        self.event("play_error")
        self.assertEqual(self.only("failures", "title", "platform", "device", "user", "codec", "kind", "watched_s"),
                         ("Dune Parte Dos", "roku", "Sala", "viewer", "hevc", "start", None))

    def test_a_signal_the_server_could_not_get_counts_even_if_the_tv_says_nothing(self):
        self.down = True
        self.play(expect=503)
        self.live("N1", expect=503)
        self.assertEqual([(f["title"], f["live"], f["kind"], f["ready_ms"]) for f in self.report()["failures"]],
                         [("Noticias", 1, "signal", None), ("Dune", 0, "signal", None)])

    def test_a_failed_channel_says_whose_fault_it_was(self):
        for self.cause, status in (("off", 410), ("provider", 503), ("blocked", 503), ("otra cosa", 503)):
            self.live("N1", expect=status)
        self.down = "server"
        self.live("N1", expect=503)
        self.assertEqual([f["kind"] for f in self.report()["failures"]], ["server", "signal", "blocked", "provider", "off"])

    def test_the_panel_lists_the_channels_without_signal(self):
        self.assertEqual(self.report()["channels"],
                         {"total": 1, "off": [{"title": "Noticias", "since": 1700000000}]})

    def test_a_cut_says_how_long_it_had_been_playing(self):
        self.play()
        self.event("first_frame", 2000)
        self.age(302)
        self.event("play_error")
        kind, watched = self.only("failures", "kind", "watched_s")
        self.assertEqual(kind, "cut")
        self.assertAlmostEqual(watched, 300, delta=2)

    def test_a_refused_request_is_not_a_failure(self):
        self.play("no-existe", expect=404)
        self.live("no-existe", expect=404)
        self.live("P1", expect=403)
        self.assertEqual(self.report()["total"]["starts"], 0)

    def test_only_the_first_frame_measures_the_start(self):
        self.play()
        self.event("first_frame", 2000)
        self.event("first_frame", 180000)
        self.assertEqual(self.report()["platforms"][0]["p90_ms"], 2000)

    def test_events_belong_to_what_was_opened_last_even_if_an_older_one_finishes_later(self):
        with quality.attempt(self.app, self.device, "one"):
            self.play("two")
        self.event("first_frame", 9000)
        self.assertEqual(self.only("slow", "title", "startup_ms"), ("Dune Parte Dos", 9000))

    def test_a_long_wait_that_never_showed_is_slow_too(self):
        self.play()
        self.age(90)
        with self.app.store.db() as conn:
            conn.execute("UPDATE plays SET ready_ms=8100")
        self.assertEqual(self.only("slow", "title", "ready_ms", "startup_ms"), ("Dune", 8100, None))
        self.assertEqual(self.only("platforms", "unseen", "slow", "failed", "median_ms"), (1, 1, 0, None))

    def test_a_title_tried_again_and_again_without_a_picture_stands_out(self):
        for title in ("one", "one", "two"):
            self.play(title)
        self.assertEqual(self.report()["titles"], [])  # Acaban de pedirse: pueden estar abriéndose.
        self.age(61)
        self.assertEqual(self.report()["titles"], [{"title": "Dune", "failed": 0, "unseen": 2}])

    def test_the_private_area_is_measured_without_naming_it(self):
        with self.app.store.db() as conn:
            conn.execute("INSERT INTO tv_private VALUES(?,?,unixepoch()+900)", (self.device, digest("pase")))
        self.live("P1", access="pase")
        self.event("play_error")
        self.assertEqual(self.only("failures", "title", "kind"), (None, "start"))
        with self.app.store.db() as conn:
            self.assertEqual(tuple(conn.execute("SELECT content,title FROM plays").fetchone()), (None, None))

    def test_the_web_counts_with_what_it_reports_itself(self):
        for name, more in (("play_request", {}), ("first_frame", {"ms": 7000}), ("stall", {"ms": 1500}),
                           ("play_error", {"kind": "live", "key": "N1", "detail": "manifestLoadError"})):
            self.web(name, **more)
        self.assertEqual(self.client.post("/api/v1/playback/one", json={}).status_code, 200)
        report = self.report()
        self.assertEqual(report["platforms"], [{"platform": "web", "starts": 1, "median_ms": 7000, "p90_ms": 7000,
                                                "slow": 1, "failed": 1, "unseen": None, "stalls": 1}])
        self.assertEqual([(f["title"], f["kind"], f["detail"]) for f in report["failures"]],
                         [("Noticias", "web", "manifestLoadError")])
        self.assertEqual([(s["title"], s["startup_ms"]) for s in report["slow"]], [("Dune", 7000)])

    def test_summary_and_period(self):
        for ms in (1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 9000, 20000):
            self.play()
            self.event("first_frame", ms)
        self.play()
        self.event("play_error")
        self.play()
        self.event("play_error")
        report = self.report()
        self.assertEqual(report["platforms"][0], {"platform": "roku", "starts": 12, "median_ms": 5000, "p90_ms": 9000,
                                                  "slow": 5, "failed": 2, "unseen": 0, "stalls": None})
        self.assertEqual({k: report["total"][k] for k in ("starts", "failed")}, {"starts": 12, "failed": 2})
        self.assertEqual(report["titles"], [{"title": "Dune", "failed": 2, "unseen": 0}])
        self.age(2 * 86400)
        self.assertEqual(self.report(1)["total"]["starts"], 0)
        self.assertEqual(self.report(7)["total"]["starts"], 12)
        self.age(29 * 86400)
        self.play()
        self.assertEqual(self.report(30)["total"]["starts"], 1)

    def test_only_the_panel_can_see_it(self):
        self.assertEqual(self.client.get("/api/v1/admin/quality").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/quality?days=5", headers=KEY).status_code, 422)
