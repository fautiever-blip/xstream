"""Las sondas del resolver van por las conexiones del servidor. Todo ocurre en 127.0.0.1."""

import asyncio
import contextlib
import io
import socket
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from app import live_resolver, main, media, resolver
from app.player import DiskCache

TS = b"\x47" * 188
# Índice de un vídeo de 188 bytes y 4 s con un solo segmento.
INDEX = (b"\0\0\0\0idxg\0\0\0\0demo.ts" + b"\0" * 4 + struct.pack(">II", 188, 4000)).ljust(0x62, b"\0")
INDEX += struct.pack(">IQ", 4000, 188)
MEDIA = "https://one.example/vod/c1_media.ts"
PUBLIC_SOCKET = media.public_socket


def portal(endpoint, fields, timeout=20):
    if endpoint == "v14/getSlbInfo":
        return {"cdn_list": [{"tag": tag, "main_addr": host,
                              "url_list": [{"url": f"sign_type=cfl&for={host}&token=" + "0" * 32}]}
                             for tag in ("vod", "live") for host in ("one.example", "two.example", "bad.example")]}
    if endpoint == "v4/startPlayLive":
        return {"liveAddressList": [{"playCode": "demo", "license": "fixture"}]}
    track = {"contentId": fields["contentId"], "videoFormat": "ts", "licenseList": [{"license": "fixture"}]}
    return {"episodeList": [{"totalMovieList": [{"quality": "720p", "movieList": [track]}]}]}


class Cdn(unittest.IsolatedAsyncioTestCase):
    """Un CDN falso en 127.0.0.1 con dos nombres permitidos, one.example y two.example."""

    async def asyncSetUp(self):
        self.connections, self.requests, self.dropped = 0, [], []
        self.sizes = {}  # Tamaño que declara el CDN, si no es el real. None: no lo dice.
        # Lo que falta responde 404 y lo que vale None no responde nunca.
        self.files = {"one.example/live/demo.m3u8": b"#EXTM3U\n"}
        for name in ("c1", "c2"):
            for host in ("one.example", "two.example"):
                self.files[f"{host}/vod/{name}_media.ts"] = TS
                self.files[f"{host}/vod/{name}_idx.idxg"] = INDEX
        server = await asyncio.start_server(self.serve, "127.0.0.1", 0)
        self.addCleanup(server.close)
        self.indexes = DiskCache(Path(self.enterContext(tempfile.TemporaryDirectory())), 10_000)
        origin = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
        for context in (
            patch.dict("os.environ", {"XSTREAM_CDN_DOMAINS": "one.example,two.example",
                                      "XSTREAM_HTTP_VOD_HOSTS": "", "XSTREAM_HTTP_LIVE_HOSTS": ""}),
            patch.object(media, "transport_url", lambda url: origin + url.split("//")[1]),
            patch.object(media, "public_socket", lambda info: socket.socket(*info[:3])),
            patch.object(media, "_server", None),
            patch.object(resolver, "portal_call", portal),
            patch.object(resolver, "_index_cache", lambda: self.indexes),
            patch.object(live_resolver, "portal_call", portal),
        ):
            self.enterContext(context)
        self.client = media.MediaClient()
        self.addAsyncCleanup(self.client.close)
        media.serve_probes(self.client)

    async def serve(self, reader, writer):
        self.connections += 1
        with contextlib.suppress(asyncio.IncompleteReadError, ConnectionError, TimeoutError):
            while True:
                head = await reader.readuntil(b"\r\n\r\n")
                path = head.split(b" ")[1].decode().strip("/")
                self.requests.append(path)
                body = self.files.get(path, b"")
                if body is None:
                    async with asyncio.timeout(3):  # Para fallar, y no esperar siempre, si nadie cancela.
                        await reader.read()
                    self.dropped.append(path)
                    break
                status, size, extra = 200 if body else 404, self.sizes.get(path, len(body)), b""
                if body and b"\r\nRange:" in head and size is not None:
                    status, extra = 206, b"Content-Range: bytes 0-%d/%d\r\n" % (len(body) - 1, size)
                writer.write(b"HTTP/1.1 %d -\r\n%sContent-Length: %d\r\n\r\n" % (status, extra, len(body)) + body)
        writer.close()


class Probes(Cdn):
    async def resolve(self, content):
        async with asyncio.timeout(5):
            return await asyncio.to_thread(
                resolver.resolve_direct, content, {"programType": "movie"}, 0, content)

    async def test_probes_and_first_segment_share_one_connection(self):
        for _ in range(3):
            self.assertTrue(await asyncio.to_thread(resolver.media_probe, {"mediaUrl": MEDIA}))
        self.assertEqual(await self.client.fetch_range(MEDIA, {}, 0, 187), TS)
        self.assertEqual((self.connections, len(self.requests)), (1, 4))

    async def test_next_resolution_opens_nothing_new(self):
        for content in ("c1", "c2"):
            session = await self.resolve(content)
            self.assertEqual(session["mediaUrl"], f"https://one.example/vod/{content}_media.ts")
            self.assertEqual(session["segments"], [{"offset": 0, "size": 188, "start_ms": 0, "dur_ms": 4000}])
        self.assertEqual(len(self.requests), 4)
        self.assertLessEqual(self.connections, 2)

    async def test_the_other_cdn_is_kept_with_its_own_signature(self):
        session = await self.resolve("c1")
        self.assertEqual([b["mediaUrl"] for b in session["backups"]], ["https://two.example/vod/c1_media.ts"])
        self.assertIn("for=two.example", session["backups"][0]["headers"]["Content-Auth"])
        self.assertEqual({**session["backups"][0]["headers"], "Content-Auth": session["headers"]["Content-Auth"]},
                         session["headers"])
        self.assertFalse([r for r in self.requests if r.startswith("two")], "Guardarlo no pide nada")
        self.files["one.example/vod/c1_media.ts"] = b""
        self.assertEqual(await self.client.fetch_range(
            session["mediaUrl"], session["headers"], 0, 187, backups=session["backups"]), TS)
        self.assertNotIn("for=", str(resolver.session_public(session)))

    async def test_broken_cdn_does_not_hold_the_next_one(self):
        self.files["one.example/vod/c1_media.ts"] = b"<html>"
        self.files["one.example/vod/c1_idx.idxg"] = None
        self.assertEqual((await self.resolve("c1"))["mediaUrl"], "https://two.example/vod/c1_media.ts")
        async with asyncio.timeout(5):
            while not self.dropped:
                await asyncio.sleep(0.01)
        self.assertEqual(self.dropped, ["one.example/vod/c1_idx.idxg"])

    async def test_saved_index_is_not_downloaded_again(self):
        first = await self.resolve("c1")
        self.requests.clear()
        self.assertEqual((await self.resolve("c1"))["segments"], first["segments"])
        self.assertEqual(self.requests, ["one.example/vod/c1_media.ts"])

    async def test_saved_index_serves_any_cdn(self):
        await self.resolve("c1")
        self.files["one.example/vod/c1_media.ts"] = b"<html>"
        self.requests.clear()
        self.assertEqual((await self.resolve("c1"))["mediaUrl"], "https://two.example/vod/c1_media.ts")
        self.assertEqual(self.requests, ["one.example/vod/c1_media.ts", "two.example/vod/c1_media.ts"])

    async def test_changed_file_replaces_its_index(self):
        await self.resolve("c1")
        longer = INDEX.replace(struct.pack(">II", 188, 4000), struct.pack(">II", 376, 9000))
        self.files["one.example/vod/c1_idx.idxg"] = longer
        self.sizes["one.example/vod/c1_media.ts"] = 376
        for downloads in (1, 0):
            self.requests.clear()
            segments = (await self.resolve("c1"))["segments"]
            self.assertEqual(sum(s["size"] for s in segments), 376)
            self.assertEqual(self.requests.count("one.example/vod/c1_idx.idxg"), downloads)

    async def test_index_is_only_trusted_when_the_size_is_known(self):
        self.sizes["one.example/vod/c1_media.ts"] = None
        for _ in range(2):
            self.requests.clear()
            await self.resolve("c1")
            self.assertIn("one.example/vod/c1_idx.idxg", self.requests)

    async def test_damaged_index_is_downloaded_again(self):
        self.indexes.put(self.indexes.filename("c1"), b"roto")
        self.assertEqual(len((await self.resolve("c1"))["segments"]), 1)
        self.assertEqual(self.indexes.get(self.indexes.filename("c1")), INDEX)

    async def test_failures_reach_the_calling_thread(self):
        self.files["one.example/vod/mute.ts"] = None
        with self.assertRaises(TimeoutError):
            await asyncio.to_thread(media.probe, "https://one.example/vod/mute.ts", {}, 0.1)
        missing = await asyncio.to_thread(media.probe, "https://one.example/vod/none.ts", {}, 5)
        self.assertEqual(missing, (404, b""))
        self.assertEqual(await asyncio.to_thread(media.probe, MEDIA, {}, 5, 10), (200, TS[:10]))

    async def test_probes_keep_the_network_policy(self):
        with patch.object(media, "public_socket", PUBLIC_SOCKET):
            self.assertFalse(await asyncio.to_thread(resolver.media_probe, {"mediaUrl": MEDIA}))
        self.assertEqual(self.connections, 0)

    async def test_a_probe_never_blocks_the_server_loop(self):
        with self.assertRaises(RuntimeError):
            media.probe(MEDIA, {}, 1)
        media._server = None
        with self.assertRaises(RuntimeError):
            await asyncio.to_thread(media.probe, MEDIA, {}, 1)

    async def test_portal_calls_overlap(self):
        together = threading.Barrier(2, timeout=5)

        def call(endpoint, fields, timeout=20):
            together.wait()
            return portal(endpoint, fields)

        with patch.object(resolver, "portal_call", call), patch.object(live_resolver, "portal_call", call):
            self.assertEqual((await self.resolve("c1"))["sessionId"], "c1")
            live = await asyncio.to_thread(live_resolver.resolve_live, "demo")
        self.assertEqual(live["mediaUrl"], "https://one.example/live/demo.m3u8")

    async def test_failed_resolution_leaves_no_portal_call_running(self):
        finished = threading.Event()

        def call(endpoint, fields, timeout=20):
            if endpoint != "v14/getSlbInfo":
                raise RuntimeError("fixture")
            time.sleep(0.1)
            finished.set()

        with patch.object(resolver, "portal_call", call), self.assertRaisesRegex(RuntimeError, "fixture"):
            await self.resolve("c1")
        self.assertTrue(finished.is_set())

    async def test_server_start_connects_the_probes(self):
        for context in (
            patch.object(main.config, "ensure_dirs"), patch.object(main.portal, "configure"), patch.object(main.portal, "keep_seeds_fresh"),
            patch.object(main, "get_catalog"), patch.object(main, "get_live"), patch.object(main, "get_store"), patch.object(main, "get_player"),
            patch.object(main, "_media", None), contextlib.redirect_stdout(io.StringIO()),
        ):
            self.enterContext(context)
        media._server = None
        async with main.lifespan(main.app):
            self.assertTrue(await asyncio.to_thread(resolver.media_probe, {"mediaUrl": MEDIA}))
            self.assertIs(media._server[0], main.get_media())
