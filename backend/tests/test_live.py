"""El directo con dos CDN: cuál contesta, qué pasa si uno falla y cuándo un canal no emite."""

import asyncio
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from app import live_resolver, main, media
from app.live_resolver import NoSignal, resolve_live, rewrite_live_playlist
from app.live_watch import Health
from test_probes import Cdn

ONE, TWO = "one.example/live/demo.m3u8", "two.example/live/demo.m3u8"


def listing(first, *names):
    return "\n".join(["#EXTM3U", f"#EXT-X-MEDIA-SEQUENCE:{first}",
                      *(line for n in names for line in ("#EXTINF:5,", f"demo/{n}.ts"))]).encode() + b"\n"


def numbers(body):
    """El número con el que sale el primer segmento de la lista."""
    return int(body.decode().split("SEQUENCE:")[1].split("\n")[0])


class Live(Cdn):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.files[ONE] = self.files[TWO] = listing(1, "a", "b")
        self.sessions, self.store = {}, Mock()
        self.store.get.side_effect = self.sessions.get
        self.store.put.side_effect = lambda s: self.sessions.__setitem__(s["sessionId"], s)
        self.health = Health()
        for context in (
            patch.object(live_resolver, "LIVE_SILENCE", 0.1),
            patch.object(live_resolver, "LIVE_PATIENCE", 0.15),
            patch.object(live_resolver, "RECHECK", 0.02),
            patch.object(live_resolver, "health", self.health),
            patch.object(live_resolver, "_served", live_resolver.OrderedDict()),
            patch.object(main, "get_store", lambda: self.store),
            patch.object(main, "get_media", lambda: self.client),
        ):
            self.enterContext(context)

    async def resolve(self, **kw):
        async with asyncio.timeout(5):
            return await asyncio.to_thread(resolve_live, "demo", **kw)

    async def open(self, **kw):
        async with asyncio.timeout(5):
            return (await live_resolver.resolve_and_store_live(self.store, "demo", **kw))[0]

    async def playlist(self):
        async with asyncio.timeout(5):
            return await main.live_proxy_playlist("live_demo", Mock(headers={}))

    async def test_the_second_server_is_kept_but_not_asked(self):
        session = await self.resolve()
        self.assertEqual(session["mediaUrl"], "https://" + ONE)
        self.assertEqual([b["mediaUrl"] for b in session["backups"]], ["https://" + TWO])
        self.assertIn("for=two.example", session["backups"][0]["authBase"])
        self.assertEqual(self.requests, [ONE])
        self.assertNotIn("for=", str(live_resolver.live_session_public(session)))

    async def test_a_silent_or_broken_server_does_not_hold_the_channel(self):
        for answer in (None, b"", b"<html>"):
            with self.subTest(answer=answer):
                self.files[ONE] = answer
                began = time.monotonic()
                session = await self.resolve()
                self.assertLess(time.monotonic() - began, 1)
                self.assertEqual(session["mediaUrl"], "https://" + TWO)
                self.assertEqual([b["mediaUrl"] for b in session["backups"]], ["https://" + ONE])

    async def test_no_signal_needs_every_server_to_deny_it(self):
        self.files[ONE] = self.files[TWO] = b""
        with self.assertRaises(NoSignal):
            await self.resolve()
        self.assertEqual(sorted(self.requests), sorted([ONE, TWO] * 2))
        self.requests.clear()
        with self.assertRaises(NoSignal):
            await self.resolve(rounds=1)
        self.assertEqual(self.requests, [ONE, TWO])
        self.files[TWO] = b"<html>"
        with self.assertRaises(RuntimeError) as failure:
            await self.resolve()
        self.assertNotIsInstance(failure.exception, NoSignal)

    async def test_a_signal_that_was_being_published_is_found(self):
        self.files[ONE] = self.files[TWO] = b""

        def publish(_):
            self.files[TWO] = listing(1, "a")

        with patch.object(live_resolver.time, "sleep", publish):
            self.assertEqual((await self.resolve())["mediaUrl"], "https://" + TWO)

    async def test_viewers_stay_on_the_server_they_were_using(self):
        self.files[ONE] = b""
        self.assertEqual((await self.open())["mediaUrl"], "https://" + TWO)
        self.files[ONE] = listing(1, "a")
        self.assertEqual((await self.open(force=True))["mediaUrl"], "https://" + TWO)
        self.sessions["live_demo"]["resolvedAt"] -= 3600
        self.assertEqual((await self.open(force=True))["mediaUrl"], "https://" + ONE)

    async def test_playing_moves_to_the_other_server_without_a_jump(self):
        self.files[ONE], self.files[TWO] = listing(100, "a", "b", "c"), listing(700, "b", "c", "d")
        await self.open()
        self.assertEqual(numbers((await self.playlist()).body), 100)
        live_resolver._startup.clear()
        for answer in (b"", None):
            with self.subTest(answer=answer):
                self.files[ONE] = answer
                body = (await self.playlist()).body
                self.assertEqual(numbers(body), 101, "«b» conserva su número")
                self.assertEqual(self.sessions["live_demo"]["mediaUrl"], "https://" + TWO)
                self.assertEqual(numbers((await self.playlist()).body), 101)
        self.files[TWO] = listing(701, "c", "d", "e")
        self.assertEqual(numbers((await self.playlist()).body), 102)
        self.files[ONE], self.files[TWO] = listing(900, "x", "y", "z"), b""
        self.assertEqual(numbers((await self.playlist()).body), 103, "Sin nada en común, sigue tras el último")

    def test_servers_that_number_the_same_segments_differently(self):
        """Lo que hacía FOX ESP HD: 366161, 366149, 366163, 366083… con los mismos segmentos."""
        session = dict(sessionId="live_demo", channelCode="demo", isHls=True, baseUrl="https://one.example/live",
                       mediaUrl="https://" + ONE)

        def shown(first, *names):
            return numbers(rewrite_live_playlist(listing(first, *names), "live_demo", session))

        self.assertEqual(shown(366161, "a", "b", "c"), 366161)
        self.assertEqual(shown(366149, "b", "c", "d"), 366162)
        self.assertEqual(shown(366083, "a", "b", "c"), 366161, "Una lista atrasada se ve atrasada")
        self.assertEqual(shown(367530, "d", "e", "f"), 366164)
        self.assertEqual(shown(367533, "g", "h", "i"), 366165, "Sin nada en común ni cuenta que encaje")
        self.assertEqual(shown(366168, "j", "k", "l"), 366168, "Un hueco normal conserva la cuenta")
        with patch.object(live_resolver.time, "monotonic", return_value=time.monotonic() + 61):
            self.assertEqual(shown(5, "a", "b"), 5, "Tras un minuto sin nadie se empieza de nuevo")

    async def test_one_silence_is_forgiven(self):
        await self.open()
        live_resolver._startup.clear()
        real, calls = self.client.open_stream, []

        async def once(*args):
            calls.append(args)
            if len(calls) == 1:
                await asyncio.sleep(5)
            return await real(*args)

        with patch.object(self.client, "open_stream", once):
            self.assertEqual((await self.playlist()).status_code, 200)
        self.assertEqual((len(calls), self.sessions["live_demo"]["mediaUrl"]), (2, "https://" + ONE))

    async def test_a_channel_that_goes_dark_ends(self):
        await self.open()
        live_resolver._startup.clear()
        self.files[ONE] = self.files[TWO] = b""
        self.requests.clear()
        self.assertEqual((await self.playlist()).status_code, 502)
        self.assertEqual(self.requests, [ONE, TWO])

    async def test_a_segment_that_does_not_arrive_moves_the_channel_once(self):
        session = await self.open()
        handle = rewrite_live_playlist(listing(1, "a"), "live_demo", session).decode().split("/")[-1].strip()
        live_resolver._live_seg_cache.clear()
        live_resolver._live_inflight.clear()
        self.files["one.example/live/demo/a.ts"] = None
        with patch.object(main, "LIVE_PATIENCE", 0.05):
            replies = await asyncio.gather(*(main.live_proxy_segment("live_demo", handle, Mock(headers={}))
                                             for _ in range(3)))
        self.assertEqual({r.status_code for r in replies}, {502})
        self.assertEqual(self.sessions["live_demo"]["mediaUrl"], "https://" + TWO)

    async def test_an_old_segment_does_not_blame_the_server(self):
        session = await self.open()
        handle = rewrite_live_playlist(listing(1, "gone"), "live_demo", session).decode().split("/")[-1].strip()
        self.assertEqual((await main.live_proxy_segment("live_demo", handle, Mock(headers={}))).status_code, 502)
        self.assertEqual(self.sessions["live_demo"]["mediaUrl"], "https://" + ONE)

    async def test_the_reply_says_whose_fault_it_is(self):
        guide = Mock()
        guide.get.return_value = {"name": "Demo"}
        for files, domains, status, cause in ((b"", "one.example,two.example", 410, "off"),
                                              (b"<html>", "one.example,two.example", 502, "provider"),
                                              (b"", "other.example", 502, "blocked")):
            with self.subTest(cause), patch.object(main, "get_live", return_value=guide), \
                    patch.dict("os.environ", {"XSTREAM_CDN_DOMAINS": domains}):
                self.files[ONE] = self.files[TWO] = files
                reply = await main.live_play(Mock(headers={}), "demo", 1)
                self.assertEqual((reply.status_code, json.loads(reply.body)["cause"]), (status, cause))

    async def test_opening_a_channel_updates_what_is_known(self):
        self.files[ONE] = self.files[TWO] = b""
        with patch("app.live_watch.time.time", return_value=1000), self.assertRaises(NoSignal):
            await self.open()
        self.assertFalse(self.health.is_off("demo"), "Una sola respuesta no basta")
        with patch("app.live_watch.time.time", return_value=1070), self.assertRaises(NoSignal):
            await self.open()
        self.assertTrue(self.health.is_off("demo"))
        self.requests.clear()
        with self.assertRaises(NoSignal):
            await self.open()
        self.assertEqual(self.requests, [ONE, TWO], "Si ya se sabe, se contesta sin segunda vuelta")
        self.files[ONE] = listing(1, "a")
        await self.open()
        self.assertFalse(self.health.is_off("demo"))


class Patrol(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "off.json"
        self.health = Health(self.path)

    def run_patrol(self, codes, check, until):
        stop = self.health.patrol(lambda: codes, check, NoSignal, every=0.001)
        limit = time.monotonic() + 5
        while not until() and time.monotonic() < limit:
            time.sleep(0.005)
        stop.set()
        self.assertTrue(until())

    def test_it_finds_dead_channels_and_brings_them_back(self):
        dead = {"c3"}

        def check(code):
            if code in dead:
                raise NoSignal("fixture")

        with patch("app.live_watch.CONFIRM", 0):
            codes = [f"c{n}" for n in range(9)]
            self.run_patrol(codes, check, lambda: self.health.report()["off"])
            self.assertEqual(list(self.health.report()["off"]), ["c3"])
            again = Health(self.path)
            again.load()
            self.assertEqual(again.report()["off"], self.health.report()["off"])
            dead.clear()
            self.run_patrol(codes, check, lambda: not self.health.report()["off"] and self.health.round_ended)

    def test_a_provider_outage_is_not_a_dead_channel(self):
        calls = []

        def broken(code):
            calls.append(code)
            raise RuntimeError("fixture")

        self.run_patrol(["c1", "c2"], broken, lambda: len(calls) == 3)
        time.sleep(0.05)
        self.assertEqual((len(calls), self.health.report()["off"]), (3, {}), "Con problemas descansa")

    def test_a_sudden_blackout_does_not_empty_the_guide(self):
        codes, dark = [f"c{n}" for n in range(200)], threading.Event()

        def check(code):
            if self.health.checked >= 30:
                dark.set()
            if dark.is_set():
                raise NoSignal("fixture")

        with patch("app.live_watch.CONFIRM", 0):
            self.run_patrol(codes, check, lambda: self.health.checked > 150)
        self.assertLess(len(self.health.report()["off"]), 40)

    def test_channels_that_left_the_guide_are_forgotten(self):
        self.health.seen("viejo", False)
        with patch("app.live_watch.CONFIRM", 0):
            self.run_patrol(["c1"], lambda code: None, lambda: "viejo" not in self.health.report()["off"])

    def test_a_damaged_file_starts_empty(self):
        self.path.write_text("[1,")
        self.health.load()
        self.assertEqual(self.health.report()["off"], {})


if __name__ == "__main__":
    unittest.main()
