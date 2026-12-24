"""Offline regressions. Never contact a provider or process an unsafe payload."""

import asyncio
import ssl
import unittest
from unittest.mock import AsyncMock, Mock, patch

from app import main, media, player, live_resolver
from app.live_resolver import rewrite_live_playlist
from vendor import portal_client

SID = "live_demo"
BASE = "https://cdn.example/live"
SESSION = dict(
    sessionId=SID,
    channelCode="demo",
    isHls=True,
    baseUrl=BASE,
    mediaUrl=BASE + "/demo.m3u8",
)
ENTRY = BASE + "/demo/demo_1.ts"


class Security(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.origin = AsyncMock()
        self.origin.open_stream.return_value.status = 200
        self.origin.open_stream.return_value.headers = {}
        self.req = Mock(headers={})
        self.store = Mock()
        self.store.get.return_value = SESSION
        self.enterContext(patch.object(main, "get_store", return_value=self.store))
        self.enterContext(patch.object(main, "get_media", return_value=self.origin))
        self.enterContext(
            patch.dict(
                "os.environ",
                {
                    "XSTREAM_LIVE_SEGMENT_HOSTS": "segments.example",
                    "XSTREAM_CDN_DOMAINS": "cdn.example,segments.example",
                },
            )
        )

    async def test_initial_playlist_is_consumed_once_and_not_persisted(self):
        body = b"#EXTM3U\n#EXTINF:5,\ndemo/demo_1.ts\n"
        session = dict(SESSION, _startup_playlist=(live_resolver.time.monotonic(), body))
        with patch.object(live_resolver, "resolve_live", return_value=session):
            stored, reused = await live_resolver.resolve_and_store_live(self.store, "demo", force=True)
        self.assertFalse(reused)
        self.assertNotIn("_startup_playlist", self.store.put.call_args.args[0])
        self.store.get.return_value = stored
        reply = await main.live_proxy_playlist(SID, self.req)
        self.assertIn(b"/live_proxy/live_demo/", reply.body)
        self.assertNotIn(b"demo_1.ts", reply.body)
        self.origin.open_stream.assert_not_called()
        self.assertIsNone(live_resolver.take_playlist(stored))
        live_resolver._startup[SID] = (stored, live_resolver.time.monotonic() - 2, body)
        self.assertIsNone(live_resolver.take_playlist(stored))

    async def test_start_prioritizes_first_segment(self):
        ready = asyncio.Event()
        calls = []
        async def segment(session, index, priority):
            calls.append((index, priority))
            if index == 0:
                await ready.wait()
        instance = object.__new__(player.Player)
        instance.segment = segment
        with patch.object(player.config, "PREWARM_SEGMENTS", 3):
            instance.prewarm({"segments": [{}, {}, {}]})
            await asyncio.sleep(0)
            self.assertEqual(calls, [(0, "hi")])
            ready.set()
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            self.assertEqual(calls, [(0, "hi"), (1, "lo"), (2, "lo")])

    async def test_raw_hevc_prewarm_and_cache(self):
        calls = []
        async def raw_segment(session, index, priority):
            calls.append((index, priority))
            return b"hevc-ts"
        instance = object.__new__(player.Player)
        instance.raw_segment = raw_segment
        with patch.object(player.config, "PREWARM_SEGMENTS", 3):
            instance.prewarm({"segments": [{}, {}, {}]}, transcode=False)
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            self.assertEqual(calls, [(0, "hi"), (1, "lo"), (2, "lo")])

    async def test_live_segment_ram_cache_hit(self):
        playlist = ("#EXTM3U\n#EXTINF:5,\n" + ENTRY + "\n").encode()
        encoded = rewrite_live_playlist(playlist, SID, SESSION)
        handle = encoded.decode().splitlines()[-1].split("/")[-1]
        live_resolver.put_cached_live_segment(ENTRY, b"cached-live-ts")
        try:
            response = await main.live_proxy_segment(SID, handle, self.req)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.body, b"cached-live-ts")
            self.origin.open_stream.assert_not_called()
        finally:
            live_resolver._live_seg_cache.clear()

    def test_http_exceptions_are_exact_and_scoped(self):
        with patch.dict("os.environ", {"XSTREAM_HTTP_LIVE_HOSTS": "cdn.example", "XSTREAM_HTTP_VOD_HOSTS": ""}):
            url = "http://cdn.example/live/demo.m3u8"
            self.assertEqual(media.transport_url(url), url)
            for other in (url.replace("cdn.", "sub.cdn."), url.replace("live", "vod") + "?sig=x%2Fy"):
                self.assertEqual(media.transport_url(other), other.replace("http:", "https:"))
            self.assertEqual(media.transport_url(ENTRY), ENTRY)

    async def test_origin_requires_service_credential(self):
        app = AsyncMock()
        guard = main.OriginGuard(app)
        scope = dict(type="http", method="GET", path="/api/live", headers=[])
        send = AsyncMock()
        with patch.object(main, "ORIGIN_KEY", b"fixture"):
            await guard(scope, AsyncMock(), send)
            self.assertEqual(send.await_args_list[0].args[0]["status"], 401)
            app.assert_not_awaited()
            await guard(dict(scope, path="/api/vod"), AsyncMock(), send)
            self.assertIn((b"x-xstream-public", b"1"), app.await_args.args[0]["headers"])
            scope["headers"] = [(b"x-xstream-origin-key", b"fixture")]
            await guard(scope, AsyncMock(), send)
            self.assertEqual(app.await_args.args[0], scope)

    async def test_unissued_urls_are_not_fetched(self):
        for value in ("https://other.example/live/demo/demo_1.ts", ENTRY, "unknown"):
            res = await main.live_proxy_segment(SID, value, self.req)
            self.assertIn(res.status_code, (400, 404))
        self.origin.open_stream.assert_not_called()

    async def test_vod_never_uses_live_proxy(self):
        self.store.get.return_value = {"sessionId": "movie", "mediaUrl": ENTRY}
        res = await main.live_proxy_segment("movie", ENTRY, self.req)
        self.assertIn(res.status_code, (400, 404))
        self.origin.open_stream.assert_not_called()

    async def test_no_decoder_on_untrusted_media(self):
        client = media.MediaClient()
        try:
            self.assertFalse((await client._get()).auto_decompress)
            self.assertEqual(
                client._headers({"accept-encoding": "br"})["Accept-Encoding"],
                "identity",
            )
        finally:
            await client.close()

    async def test_certificates_verified(self):
        self.assertTrue(portal_client.SSL_CTX.check_hostname)
        self.assertEqual(portal_client.SSL_CTX.verify_mode, ssl.CERT_REQUIRED)

    async def test_segment_is_opaque_stable_and_session_bound(self):
        from app.live_resolver import resolve_segment

        playlist = ("#EXTM3U\n#EXTINF:5,\n" + ENTRY + "\n").encode()
        encoded = rewrite_live_playlist(playlist, SID, SESSION)
        self.assertNotIn(b"https", encoded)
        self.assertEqual(encoded, rewrite_live_playlist(playlist, SID, SESSION))
        handle = encoded.decode().splitlines()[-1].split("/")[-1]
        self.assertEqual(resolve_segment(SESSION, SID, handle), ENTRY)
        other = dict(SESSION, sessionId="live_other", channelCode="other")
        self.assertIsNone(resolve_segment(other, "live_other", handle))
        with patch("app.live_resolver.time.monotonic", return_value=float("inf")):
            self.assertIsNone(resolve_segment(SESSION, SID, handle))
        response = await main.live_proxy_segment(SID, handle, self.req)
        self.assertEqual(response.status_code, 200)
        self.origin.open_stream.assert_awaited_once_with(ENTRY, {}, None)

    async def test_playlist_policy(self):
        from app.live_resolver import resolve_segment

        approved = "https://segments.example/live/demo/demo_2.ts"
        for url in (approved, "demo/demo_1.ts"):
            handle = (
                rewrite_live_playlist(("#EXTM3U\n" + url).encode(), SID, SESSION)
                .decode()
                .split("/")[-1]
                .strip()
            )
            self.assertEqual(
                resolve_segment(SESSION, SID, handle),
                approved if url == approved else ENTRY,
            )
        for url in (
            "https://different.example/live/demo/demo_1.ts",
            "demo/../file.ts",
            "other/demo_2.ts",
            "https://segments.example:8443/live/demo/demo_2.ts",
            "http://segments.example/live/demo/demo_2.ts",
            "demo/%2F.ts",
            "https://segments.example/other/demo/demo_2.ts",
            "demo/file.json",
            '#EXT-X-KEY:METHOD=NONE,URI="unused"',
        ):
            with self.subTest(url=url), self.assertRaises(media.MediaPolicyError):
                rewrite_live_playlist(("#EXTM3U\n" + url).encode(), SID, SESSION)
        self.origin.open_stream.assert_not_called()

    async def test_redirects_and_encoded_data_are_closed(self):
        from multidict import CIMultiDict

        for code, coding in ((302, "identity"), (200, "br"), (206, "gzip")):
            response = Mock(
                status=code, headers=CIMultiDict({"Content-Encoding": coding})
            )
            with self.assertRaises(media.MediaPolicyError):
                media.validate_response(response)
            response.close.assert_called_once()
        client = media.MediaClient()
        session = AsyncMock()
        session.get.return_value = Mock(status=200, headers=CIMultiDict())
        with patch.object(client, "_get", return_value=session):
            await client.open_stream(ENTRY, {})
            self.assertFalse(session.get.await_args.kwargs["allow_redirects"])

    async def test_block_non_global_connections_before_open(self):
        with patch.object(media.socket, "socket") as opened:
            for ip in (
                "127.0.0.1",
                "192.0.2.1",
                "10.0.0.1",
                "::1",
                "fe80::1",
                "::ffff:127.0.0.1",
                "224.0.0.1",
            ):
                with self.assertRaises(OSError):
                    media.public_socket((2, 1, 6, "", (ip, 80)))
            opened.assert_not_called()

    async def test_no_continuous_proxy_for_vod(self):
        self.assertEqual((await main.live_proxy_ts("movie", self.req)).status_code, 404)
        self.origin.open_stream.assert_not_called()
