"""Descargas de vídeo que el CDN deja calladas. Todo ocurre en 127.0.0.1."""

import asyncio
import contextlib
import io
import socket
import sys
import time
import unittest
from unittest.mock import patch

from app import media

URL = "https://one.example/vod/c1_media.ts"
OTHER = {"mediaUrl": "https://two.example/vod/c1_media.ts", "headers": {"Content-Auth": "two"}}
BODY = bytes(range(256)) * 40
HEAD = b"HTTP/1.1 206 Partial Content\r\nContent-Length: %d\r\n\r\n" % len(BODY)


class Stalled(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.plan, self.asked, self.closed, self.seen = [], 0, 0, []
        self.hushed = None
        server = await asyncio.start_server(self.serve, "127.0.0.1", 0, backlog=500)
        self.addCleanup(server.close)
        origin = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
        for context in (
            patch.object(media, "transport_url", lambda url: origin + url.split("//")[1]),
            patch.object(media, "public_socket", lambda info: socket.socket(*info[:3])),
            patch.object(media, "SILENCE", 0.2),
        ):
            self.enterContext(context)
        self.client = media.MediaClient()
        self.addAsyncCleanup(self.client.close)

    async def serve(self, reader, writer):
        """Cada petición sigue el paso que le toca del plan; las demás responden bien."""
        try:
            while request := (await reader.readuntil(b"\r\n\r\n")).decode():
                self.seen.append((request.split("/")[1], "Content-Auth: two" in request))
                step = self.plan[self.asked] if self.asked < len(self.plan) else "ok"
                self.asked += 1
                if self.seen[-1][0] == self.hushed:
                    step = "silent"
                if step == "forbidden":
                    writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                elif step == "silent":
                    await reader.read()
                    return
                elif step == "cut":
                    writer.write(HEAD + BODY[:1000])
                    await reader.read()
                    return
                elif step == "slow":
                    writer.write(HEAD)
                    for i in range(0, len(BODY), 1024):
                        writer.write(BODY[i : i + 1024])
                        await asyncio.sleep(0.08)
                elif step == "late":
                    await asyncio.sleep(0.35)
                    writer.write(HEAD + BODY)
                else:
                    writer.write(HEAD + BODY)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self.closed += 1
            writer.close()

    async def fetch(self, *plan, timeout=5.0, backups=()):
        self.plan, self.asked, self.seen = list(plan), 0, []
        self.log = io.StringIO()
        began = time.monotonic()
        with contextlib.redirect_stdout(self.log):
            try:
                return await self.client.fetch_range(URL, {}, 0, len(BODY) - 1, timeout, backups)
            finally:
                self.took = time.monotonic() - began

    async def test_a_normal_download_asks_once(self):
        self.assertEqual(await self.fetch(), BODY)
        self.assertEqual((self.asked, self.log.getvalue()), (1, ""))

    async def test_a_silent_download_is_overtaken(self):
        for step in ("silent", "cut"):
            with self.subTest(step):
                self.assertEqual(await self.fetch(step), BODY)
                self.assertEqual(self.asked, 2)
                self.assertLess(self.took, 1)
                self.assertRegex(self.log.getvalue(), r"^\[cdn\] one\.example callado: 2 descargas, 0\.\d s, sirve one\.example\n$")
        await asyncio.sleep(0.05)
        self.assertEqual(self.closed, 2, "Las descargas colgadas no vuelven al grupo de conexiones")

    async def test_several_silent_downloads(self):
        self.assertEqual(await self.fetch("silent", "silent", "silent"), BODY)
        self.assertEqual(self.asked, 4)

    async def test_another_cdn_overtakes_a_silent_one(self):
        self.assertEqual(await self.fetch("silent", backups=[OTHER]), BODY)
        self.assertEqual(self.seen, [("one.example", False), ("two.example", True)])
        self.assertRegex(self.log.getvalue(), r"^\[cdn\] one\.example callado: 2 descargas, .*sirve two\.example\n$")
        await self.fetch("silent", "silent", "silent", backups=[OTHER])
        self.assertEqual([host for host, _ in self.seen], ["one.example", "two.example"] * 2)

    @unittest.skipIf(sys.platform == "win32", "Windows no abre tantas conexiones locales de golpe")
    async def test_many_silent_downloads_leave_room_for_the_other_cdn(self):
        self.hushed = "one.example"
        with contextlib.redirect_stdout(io.StringIO()):
            async with asyncio.timeout(10):
                bodies = await asyncio.gather(*(
                    self.client.fetch_range(URL, {}, 0, len(BODY) - 1, 5.0, [OTHER]) for _ in range(150)))
        self.assertEqual(set(bodies), {BODY})

    async def test_another_cdn_covers_an_error_at_once(self):
        self.assertEqual(await self.fetch("forbidden", backups=[OTHER]), BODY)
        self.assertEqual(self.asked, 2)
        self.assertLess(self.took, 0.2)
        with self.assertRaisesRegex(RuntimeError, "CDN status 403"):
            await self.fetch("forbidden", "forbidden", backups=[OTHER])
        self.assertEqual(self.asked, 2)

    async def test_a_normal_download_never_asks_the_other_cdn(self):
        self.assertEqual(await self.fetch(backups=[OTHER]), BODY)
        self.assertEqual(self.seen, [("one.example", False)])

    async def test_a_slow_download_is_left_alone(self):
        self.assertEqual(await self.fetch("slow"), BODY)
        self.assertGreater(self.took, 0.5)
        self.assertEqual(self.asked, 1)

    async def test_a_late_download_can_still_win(self):
        self.assertEqual(await self.fetch("late", "silent"), BODY)
        self.assertEqual(self.asked, 2)
        self.assertEqual(await self.fetch("late", "forbidden"), BODY)

    async def test_an_error_is_reported_at_once(self):
        with self.assertRaisesRegex(RuntimeError, "CDN status 403"):
            await self.fetch("forbidden")
        self.assertEqual(self.asked, 1)
        self.assertLess(self.took, 0.2)

    async def test_the_total_limit_still_applies(self):
        with self.assertRaises(TimeoutError):
            await self.fetch(*["silent"] * 6, timeout=1.2)
        self.assertEqual(self.asked, media.MAX_TRIES)
        self.assertLess(self.took, 2)

    async def test_leaving_closes_every_download(self):
        self.plan = ["silent"] * 4
        with contextlib.redirect_stdout(io.StringIO()):
            task = asyncio.create_task(self.client.fetch_range(URL, {}, 0, len(BODY) - 1))
            await asyncio.sleep(0.5)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        await asyncio.sleep(0.05)
        self.assertEqual(self.closed, self.asked)


if __name__ == "__main__":
    unittest.main()
