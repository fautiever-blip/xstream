import gzip
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from xstream import tv_live
from xstream.main import create_app
from xstream.packed import pack
from xstream.store import digest


class TestCatalog:
    def get_item(self, key):
        return None

    def private_page(self, offset, size, hidden):
        return [{"name": "Prueba privada", "contentId": "private1"}], 1

    def private_title(self, key):
        return key == "private1"

    def close(self):
        pass


def origin(req):
    if req.url.path == "/api/live":
        return httpx.Response(200, json={"items": [
            {"name": "Restringido", "channelCode": "R", "restricted": "1"},
            {"name": "Público", "channelCode": "☆ TV+", "restricted": "0"},
            {"name": "Sin clasificar", "channelCode": "unknown"},
        ]})
    if req.url.path == "/api/live/off":
        return httpx.Response(200, json={"off": {}})
    if req.url.path.startswith("/api/live/play/"):
        ref = "live_" + req.url.path.rsplit("/", 1)[1]
        return httpx.Response(200, json={"sessionId": ref, "hls": f"/live_proxy/{ref}.m3u8"})
    if req.url.path.startswith("/live_proxy/") and req.url.path.endswith(".m3u8"):
        return httpx.Response(200, text="#EXTM3U\n#EXTINF:4,\n" + req.url.path[:-5] + "/https%3A%2F%2Fsource.example%2Fs.ts\n")
    if req.url.path.endswith("s.ts"):
        return httpx.Response(200, content=b"example")
    if req.url.path == "/api/play/private1":
        return httpx.Response(200, json={"sessionId": "vod", "hlsH264": "/hls_h264/vod.m3u8"})
    raise AssertionError(req.url)


class TVMedia(TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"XSTREAM_BOOTSTRAP_USERNAME": "viewer",
                                                  "XSTREAM_BOOTSTRAP_PASSWORD": "test-fixture-only"}))
        self.client = self.enterContext(TestClient(create_app(Path(tmp)/"empty", Path(tmp)/"state"), base_url="https://testserver"))
        app = self.client.app.state
        app.direct_live = False
        app.catalog = TestCatalog()
        app.upstream._transport = httpx.MockTransport(origin)
        self.tv, self.other = [{"Authorization": "Bearer " + app.store.add_device(1, device, device)[1]}
                               for device in ("roku", "android-tv")]

    def post(self, path, data, auth=None):
        return self.client.post("/api/v1/tv/" + path, json=data, headers=auth or self.tv)

    def view(self, page, **kw):
        result = self.post("view", dict(page=page, client=5, **kw))
        self.assertEqual(result.status_code, 200)
        return result.json()

    def test_live(self):
        self.assertEqual(self.client.get("/api/v1/live").json()["total"], 1)
        guide = self.view("0201")
        self.assertNotIn("Restringido", str(guide))
        action = next(x["action"] for x in guide["controls"] if x["id"] == "channel0")
        self.assertEqual(action["stream"], "live")
        uri = self.post("playback/live/" + action["item"], {}).json()["hlsH264"]
        def get(path):
            self.assertEqual(self.client.get(path, headers=self.other).status_code, 401)
            return self.client.get(path, headers=self.tv)
        playlist = get(uri).text.splitlines()[-1]
        parts = get(playlist).text
        self.assertNotIn("source.example", parts)
        self.assertEqual(get(parts.splitlines()[-1]).content, b"example")
        self.assertEqual(get(playlist.replace("index.m3u8", "0.ts")).status_code, 404)

    def test_live_direct_keeps_segment_auth(self):
        self.client.app.state.direct_live = True
        uri = self.post("playback/live/" + digest("☆ TV+"), {}).json()["hlsH264"]
        response = self.client.get(uri, headers=self.tv)
        self.assertEqual(response.status_code, 200)
        self.assertIn("#EXTINF", response.text)
        self.assertNotIn("source.example", response.text)
        segment = response.text.splitlines()[-1]
        self.assertEqual(self.client.get(segment, headers=self.tv).content, b"example")
        for path in (uri, segment):
            self.assertEqual(self.client.get(path, headers=self.other).status_code, 401)
        with self.client.app.state.store.db() as db:
            db.execute("UPDATE subscriptions SET enabled=0")
        for path in (uri, segment):
            self.assertEqual(self.client.get(path, headers=self.tv).status_code, 401)

    def test_live_guide_v6(self):
        def render(page, **kwargs):
            data = self.post("view", dict(client=6, page=page, **kwargs)).json()
            controls = {c["id"]: c for c in data["controls"]}
            reached = {data["focus"]}
            for _ in controls:
                for key in list(reached):
                    if key in controls:
                        reached.update(controls[key]["edges"].values())
            self.assertFalse(set(controls)-reached, (page,set(controls)-reached))
            return data, controls
        data, buttons = render("0201")
        self.assertEqual(data["preview"]["item"], digest("☆ TV+"))
        self.assertEqual(data["window"], [438,210,944,531])
        self.assertEqual(buttons["channel0"]["action"]["stream"], "live")
        favorite = buttons["channel0"]["favorite"]
        self.assertEqual(self.post("change", favorite).status_code, 200)
        self.assertEqual(self.post("change", dict(kind="channel",value=digest("R"))).status_code,404)
        for args in ({},{"item":"favorites"},{"item":"recent"},{"item":"kids"}):
            guide, buttons = render("0302", **args)
            self.assertNotIn("Restringido",str(guide))
            if args.get("item")=="favorites":
                self.assertIn("channel0", buttons)
        self.assertIn("channel0", render("0303", q="publico")[1])
        self.assertNotIn("channel0",render("0303", q="unknown")[1])
        for p in self.client.get("/api/v1/tv/plans").json()["items"]:
            data, buttons = render("0802", item=p["id"])
            path = "/api/v1/tv/share.png?plan="+p["id"]
            self.assertIn(path, str(data))
            self.assertEqual(self.client.get(path).headers["content-type"],"image/png")
        self.assertEqual(self.client.get("/api/v1/tv/share.png?plan=bad").status_code,404)
        self.assertIn("plan2",render("0802")[1])

    def publish(self, *items):
        """El resolver publica esta guía; se descargará cuando caduque la que haya."""
        self.client.app.state.upstream._transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"items": [
            dict(zip(("channelCode", "name", "restricted", "tags"), item)) for item in items]}))

    def codes(self, path="/api/v1/live", **params):
        guide = self.client.get(path, params=params).json()
        return guide["total"], [c["channelCode"] for c in guide["items"]]

    def test_guide_pages_and_search(self):
        self.publish(("c1", "Canal Fútbol", "0", "Live"), ("c2", "Straße TV", "0"), ("c3", "Fútbol privado", "1"),
                     ("c4", "ESPN", "0", "Fútbol,HD"), ("a/b", "Fútbol sin código válido", "0"), ("c5", None, 0, None),
                     ("c2", "Straße dos", "0"))
        for path in ("/api/v1/live", "/api/live"):
            for params, expected in (
                ({}, (4, ["c1", "c2", "c4", "c5"])),
                (dict(limit=2, offset=1), (4, ["c2", "c4"])),
                (dict(offset=9), (4, [])),
                (dict(q="FÚTBOL"), (2, ["c1", "c4"])),
                (dict(q="FÚTBOL", limit=1, offset=1), (2, ["c4"])),
                (dict(q="strasse DOS"), (1, ["c2"])),
                (dict(q="C5"), (1, ["c5"])),
                (dict(q="straße tv"), (0, [])),
            ):
                with self.subTest(path=path, **params):
                    self.assertEqual(self.codes(path, **params), expected)

    def test_whole_guide_is_prebuilt(self):
        self.publish(("c1", "Público", "0", "Live"), ("c2", "Privado", "1"))
        with patch("xstream.tv_media.pack", wraps=pack) as packs:
            zipped, plain = [self.client.get("/api/live", headers={"Accept-Encoding": e}) for e in ("gzip", "identity")]
            part = self.client.get("/api/live?q=público")
            self.assertEqual(packs.call_count, 1)
            self.assertEqual(zipped.headers["content-encoding"], "gzip")
            self.assertNotIn("content-encoding", plain.headers)
            for r in (zipped, plain, part):
                self.assertEqual((r.status_code, r.content), (200, part.content))
                self.assertEqual(r.headers["cache-control"], "private, no-store")
                self.assertEqual(r.headers["content-type"], "application/json")
            self.assertEqual(part.json()["items"][0], {"name": "Público", "channelCode": "c1", "tags": "Live",
                                                       "channelKey": digest("c1"), "restricted": False})
            self.publish(("c3", "Nuevo", "0"))
            self.client.app.state.guide_until = 0
            self.assertEqual(self.codes("/api/live"), (1, ["c3"]))
            self.assertEqual(packs.call_count, 2)
            self.publish()
            self.client.app.state.guide_until = 0
            self.assertEqual(self.client.get("/api/live").json(), {"total": 0, "items": []})

    def silence(self, *codes, status=200):
        """Tres canales, de los que estos no emiten."""
        def reply(req):
            if req.url.path == "/api/live/off":
                return httpx.Response(status, json={"off": {code: 1700000000 for code in codes}})
            return httpx.Response(200, json={"items": [
                {"channelCode": code, "name": name, "restricted": "0"}
                for code, name in (("c1", "Uno"), ("c2", "Dos"), ("c3", "Tres"))]})

        self.client.app.state.upstream._transport = httpx.MockTransport(reply)
        self.client.app.state.guide_until = 0

    def test_silent_channels_go_last_and_keep_their_number(self):
        def rows(page="0302", **more):
            data = self.post("view", dict(client=6, page=page, **more)).json()
            text = [node[5] for node in data["nodes"] if node[0] == "label"]
            return data, [t for t in text if t in ("Uno", "Dos", "Tres", "Sin señal", "1", "2", "3")][1:]  # El total.

        self.silence("c1")
        self.assertEqual(self.codes(), (3, ["c2", "c3", "c1"]))
        web = self.client.get("/api/live").json()["items"]
        self.assertEqual([c.get("off") for c in web], [None, None, 1700000000])
        data, shown = rows()
        self.assertEqual(shown, ["2", "Dos", "3", "Tres", "1", "Uno", "Sin señal"])
        self.assertEqual(rows("0303", q="1")[1].count("Uno"), 1, "Se busca por su número de siempre")
        # La portada abre un canal que se vea, salvo que se haya elegido otro.
        with self.client.app.state.store.db() as db:
            db.execute("INSERT INTO live_shelf(user_id,channel,watched) VALUES(1,?,2),(1,?,1)", (digest("c1"), digest("c3")))
        self.assertEqual(rows("0201")[0]["preview"]["item"], digest("c3"))
        self.assertEqual(rows("0201", tuned=digest("c1"))[0]["preview"]["item"], digest("c1"))
        self.silence("c1", "c2", "c3")
        self.assertEqual(rows("0201")[0]["preview"]["item"], digest("c1"))
        self.silence()
        self.assertEqual(self.codes(), (3, ["c1", "c2", "c3"]))
        self.silence("c1", status=404)
        self.assertEqual(self.codes(), (3, ["c1", "c2", "c3"]), "Sin esa lista, la guía sale como siempre")

    def test_guide_refresh(self):
        self.publish(("c1", "Uno", "0"), ("c2", "Dos", "1"))
        self.assertEqual(self.codes(), (1, ["c1"]))
        self.publish(("c1", "Uno", "1"), ("c2", "Dos nuevo", "0"))
        self.assertEqual(self.codes(), (1, ["c1"]))
        self.client.app.state.guide_until = 0
        self.assertEqual(self.codes(), (1, ["c2"]))
        self.assertEqual(self.codes(q="nuevo"), (1, ["c2"]))
        self.assertEqual(self.codes(q="uno"), (0, []))
        self.assertNotIn("Uno", str(self.post("view", dict(client=6, page="0303", q="uno")).json()))
        self.assertIn("Dos nuevo", str(self.post("view", dict(client=6, page="0303", q="dos")).json()))

    def test_guide_is_prepared_once(self):
        class Name(str):
            read = 0

            def __format__(self, spec):
                Name.read += 1
                return str(self)

        items = [{"channelCode": f"c{n}", "name": Name(f"Deportes {n}"), "restricted": "0"} for n in range(30)]
        tv_live.plain.cache_clear()
        with patch("xstream.tv_media.origin", AsyncMock(return_value={"items": items})):
            for q in ("", "", "deportes 7", "Deportes 8"):
                self.assertEqual(self.codes(q=q)[0], 1 if q else 30)
            self.assertEqual(Name.read, 30)
            for search in (dict(page="0302", item="sport"), dict(page="0303", q="depor"), dict(page="0303", q="29")):
                self.assertIn("channel0", str(self.post("view", dict(client=6, **search)).json()))
            self.assertLess(tv_live.plain.cache_info().misses, 40)

    def test_live_ignores_older_edge(self):
        counter = iter([101, 43, 102])
        def edge(req):
            if req.url.path.endswith("m3u8"):
                seq = next(counter)
                return httpx.Response(200,text=f"#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:{seq}\n#EXTINF:5,\n"
                                      + req.url.path[:-5] + f"/{seq}.ts\n")
            return origin(req)
        self.client.app.state.upstream._transport = httpx.MockTransport(edge)
        master = self.post("playback/live/"+digest("☆ TV+"),{}).json()["hlsH264"]
        url = self.client.get(master,headers=self.tv).text.splitlines()[-1]
        windows = [self.client.get(url,headers=self.tv).text for _ in range(3)]
        self.assertEqual(windows[0], windows[1])
        self.assertIn("MEDIA-SEQUENCE:102", windows[2])

    def test_tv_settings_from_web(self):
        path = "/api/v1/accounts/settings"
        self.assertEqual(self.client.get(path).status_code,401)
        login = {"username":"viewer","password":"test-fixture-only"}
        self.client.post("/api/v1/accounts/login",json=login)
        self.assertEqual(self.client.get("/api/v1/accounts/me").json()["plan"],"Casa")
        change = "/api/v1/tv/change"
        self.assertEqual(self.client.post(change,json={"kind":"pref","value":"02"}).status_code,200)
        self.assertEqual(self.client.post(change,json={"kind":"pin","value":"1234"}).status_code,200)
        self.assertEqual(self.client.post(change,json={"kind":"unlock","value":"1234"}).status_code,401)
        self.assertTrue(self.client.get(path).json()["parental"])
        self.assertEqual(self.view("0814")["prefs"][0],"2")
        self.assertEqual(self.client.post(change,json={"kind":"pin","value":"4567"}).status_code,403)
        self.assertEqual(self.client.post(change,json={"kind":"pin","value":"1234"}).status_code,200)
        self.assertFalse(self.client.get(path).json()["parental"])

    def test_web_live(self):
        guide = self.client.get("/api/v1/live").json()
        self.assertEqual(guide["total"], 1)
        channel = guide["items"][0]
        self.assertNotIn("liveAddressList", channel)
        path = "/api/v1/tv/playback/live/" + channel["channelKey"]
        self.assertEqual(self.client.post(path, json={}).status_code, 401)
        login = {"username": "viewer", "password": "test-fixture-only"}
        self.assertEqual(self.client.post("/api/v1/accounts/login", json=login).status_code, 200)
        self.assertEqual(self.client.post(path, json={}, headers={"Origin": "https://example.invalid"}).status_code, 403)
        favorites = "/api/v1/tv/favorites"
        self.assertEqual(self.client.post(favorites, json={"code":"R","present":True}).status_code,404)
        self.assertEqual(self.client.post(favorites, json={"code":"☆ TV+","present":True}).status_code,200)
        self.assertEqual(self.client.get(favorites).json()["channels"],["☆ TV+"])
        self.assertIn("channel0",str(self.post("view",dict(client=6,page="0302",item="favorites")).json()))
        self.assertEqual(self.client.post("/api/v1/tv/playback/live/" + digest("R"), json={}).status_code, 404)
        self.assertEqual(self.client.post("/api/v1/tv/playback/adult/private1", json={}).status_code, 401)
        with self.client.app.state.store.db() as db:
            db.execute("UPDATE subscriptions SET enabled=0")
        self.assertEqual(self.client.post(path, json={}).status_code, 403)
        with self.client.app.state.store.db() as db:
            db.execute("UPDATE subscriptions SET enabled=1")
        response = self.client.post(path, json={})
        self.assertIn("no-store", response.headers["cache-control"])
        master = response.json()["hlsH264"]
        playlist = self.client.get(master).text.splitlines()[-1]
        segment = self.client.get(playlist).text.splitlines()[-1]
        self.assertEqual(self.client.get(segment).content, b"example")
        with self.client.app.state.store.db() as db:
            db.execute("UPDATE subscriptions SET enabled=0")
        self.assertEqual(self.client.get(segment).status_code, 401)
        with self.client.app.state.store.db() as db:
            db.execute("UPDATE subscriptions SET enabled=1")
        self.client.post("/api/v1/accounts/logout")
        self.client.post("/api/v1/accounts/login", json=login)
        for url in (master, playlist, segment):
            self.assertEqual(self.client.get(url).status_code, 401)

    def test_parental(self):
        def change(kind, value):
            return self.post("change", dict(kind=kind, value=value))
        self.assertEqual(change("unlock", "1234").status_code, 403)
        self.assertEqual(change("pin", "1234").status_code, 200)
        self.assertEqual(change("unlock", "9999").status_code, 403)
        self.assertNotIn("Prueba privada", str(self.view("1201")))
        access = change("unlock", "1234").json()["access"]
        data = {"access": access}
        self.assertIn("Prueba privada", str(self.view("1201", **data)))
        self.assertNotIn(access, str(self.view("1201", **data)))
        self.assertIn("Restringido", str(self.view("1202", **data)))
        self.assertNotIn("Público", str(self.view("1202", **data)))
        self.assertEqual(self.client.post("/api/v1/playback/private1", json={}, headers=self.tv).status_code, 404)
        uris = []
        for route in ("playback/adult/private1", "playback/live/" + digest("R")):
            self.assertEqual(self.post(route, {}).status_code, 403)
            self.assertEqual(self.post(route, data, self.other).status_code, 403)
            uris.append(self.post(route, data).json()["hlsH264"])
        self.assertEqual(self.client.get(uris[1], headers=self.tv).status_code, 200)
        self.post("lock", data)
        for uri in uris:
            self.assertEqual(self.client.get(uri, headers=self.tv).status_code, 401)
        self.assertNotIn("Prueba privada", str(self.view("1201", **data)))
        access = change("unlock", "1234").json()["access"]
        change("pin", "1234")
        self.assertNotIn("Prueba privada", str(self.view("1201", access=access)))

    def test_separate_renditions(self):
        def upstream(req):
            if req.url.path == "/api/play/demo":
                return httpx.Response(200, json={"sessionId": "demo", "hlsH264": "/hls_h264/demo.m3u8"})
            if req.url.path.endswith(".ts"):
                return httpx.Response(200, content=b"transport")
            return httpx.Response(200, text="#EXTM3U\n#EXTINF:4,\n/seg_h264/demo/0.ts\n")
        app = self.client.app.state
        app.catalog = None
        app.upstream._transport = httpx.MockTransport(upstream)
        with patch("xstream.audio_tracks._probe", return_value=["spa", "eng"]):
            uri = self.client.post("/api/v1/playback/demo", json={}, headers=self.tv).json()["hlsH264"]
            master = self.client.get(uri, headers=self.tv).text
        self.assertIn('LANGUAGE="es"', master)
        self.assertIn('LANGUAGE="en"', master)
        playlist = master.splitlines()[-1].replace("/v/", "/a1/")
        self.assertEqual(self.client.get(playlist, headers=self.other).status_code, 401)
        self.assertEqual(self.client.get(playlist.replace("/a1/", "/a3/"), headers=self.tv).status_code, 404)
        part = self.client.get(playlist, headers=self.tv).text.splitlines()[-1]
        self.assertEqual(self.client.get(part, headers=self.other).status_code, 401)
        video = part.replace("/a1/", "/v/")
        with patch("xstream.audio_tracks.split", return_value={"v": b"video", "a1": b"audio"}) as split, \
             patch("xstream.audio_tracks.remux", return_value=b"alone") as remux:
            self.assertEqual(self.client.get(part, headers=self.tv).content, b"audio")
            self.assertEqual(self.client.get(video, headers=self.tv).content, b"video")
            split.assert_called_once_with(b"transport", ["spa", "eng"])
            remux.assert_not_called()
            # A track that the shared run did not return is separated on its own, once.
            for _ in range(2):
                self.assertEqual(self.client.get(part.replace("/a1/", "/a0/"), headers=self.tv).content, b"alone")
            remux.assert_called_once_with(b"transport", ["-map", "0:a:0"])
            split.assert_called_once()

    def test_single_audio_skips_the_master(self):
        def upstream(req):
            if req.url.path == "/api/play/demo":
                return httpx.Response(200, json={"sessionId": "demo", "hls": "/hls/demo.m3u8", "encodeFormat": "h265",
                                                 "hlsH264": "/hls_h264/demo.m3u8", "audioLangs": ["spa"]})
            if req.url.path.endswith(".ts"):
                return httpx.Response(200, content=b"transport")
            seg = "seg_h264" if "h264" in req.url.path else "seg"
            return httpx.Response(200, text=f"#EXTM3U\n#EXTINF:4,\n/{seg}/demo/0.ts\n")
        app = self.client.app.state
        app.catalog = None
        app.upstream._transport = httpx.MockTransport(upstream)
        with patch("xstream.audio_tracks._probe", return_value=["spa"]):
            tv = self.client.post("/api/v1/playback/demo", json={"hevc": True}, headers=self.tv).json()
            direct = self.client.get(tv["hlsH264"], headers=self.tv).text
            self.assertNotIn("STREAM-INF", direct)
            self.assertEqual(self.client.get(direct.splitlines()[-1], headers=self.tv).content, b"transport")
            # A TV still needs the codec up front to choose its HEVC decoder.
            hevc = self.client.get(tv["hls"], headers=self.tv).text
            self.assertIn("hvc1.1.6.L93.B0", hevc)
            self.assertIn('LANGUAGE="es"', hevc)
            self.assertNotIn("/track/", hevc)
            self.client.post("/api/v1/accounts/login", json={"username": "viewer", "password": "test-fixture-only"})
            web = self.client.post("/api/v1/playback/demo", json={"hevc": True}).json()
            self.assertEqual(web["audioLangs"], ["spa"])
            for uri in (web["hls"], web["hlsH264"]):
                body = self.client.get(uri).text
                self.assertNotIn("STREAM-INF", body)
                self.assertEqual(self.client.get(body.splitlines()[-1]).content, b"transport")

    def test_segment_length_is_forwarded(self):
        def upstream(req):
            if req.url.path == "/api/play/demo":
                return httpx.Response(200, json={"sessionId": "demo", "hlsH264": "/hls_h264/demo.m3u8"})
            if req.url.path.endswith("/1.ts"):
                return httpx.Response(200, content=gzip.compress(b"transport"), headers={"Content-Encoding": "gzip"})
            return httpx.Response(200, content=b"transport")
        app = self.client.app.state
        app.catalog = None
        app.upstream._transport = httpx.MockTransport(upstream)
        with patch("xstream.audio_tracks._probe", return_value=[]):
            uri = self.client.post("/api/v1/playback/demo", json={}, headers=self.tv).json()["hlsH264"]
        base = "/api/v1/media/" + uri.rsplit("/", 1)[1].removesuffix(".m3u8")
        plain = self.client.get(base + "/2.ts", headers=self.tv)
        self.assertEqual((plain.content, plain.headers.get("Content-Length")), (b"transport", "9"))
        # The size of a compressed body is not the size of what the player receives.
        packed = self.client.get(base + "/1.ts", headers=self.tv)
        self.assertEqual((packed.content, packed.headers.get("Content-Length")), (b"transport", None))

    def test_navigation(self):
        self.post("change", {"kind":"pin", "value":"4321"})
        access = self.post("change", {"kind":"unlock", "value":"4321"}).json()["access"]
        for page in ["0812", "0809", "0302", "1201", "1202", "0409"]:
            data = self.view(page, access=access, audio=[{"name":"A"}]*8, subtitles=[{"name":"B"}]*3)
            reached = {data["focus"]}
            for _ in data["controls"]:
                for c in data["controls"]:
                    if c["id"] in reached:
                        reached.update(c["edges"].values())
            self.assertFalse({c["id"] for c in data["controls"]} - reached, page)

    def test_actual_tracks(self):
        for page in ("0409", "0509"):
            screen = self.view(page, audio=[{"name": "Catalán", "selected": True}],
                               subtitles=[{"name": "Italiano"}])
            self.assertIn("Catalán", str(screen))
            self.assertNotIn("Tamaño", str(screen))
            self.assertEqual([c["action"]["op"] for c in screen["controls"]], ["track"]*3 + ["resume"])
            self.assertIn("Sin pistas disponibles", str(self.view(page)))
        self.assertIn("Tamaño", str(self.view("0814")))

    def test_hevc_direct_negotiation_and_fallback(self):
        seen_paths = []
        def upstream(req):
            seen_paths.append(req.url.path)
            if req.url.path == "/api/play/hevc1":
                return httpx.Response(200, json={
                    "sessionId": "hevc1",
                    "hls": "/hls/hevc1.m3u8",
                    "hlsH264": "/hls_h264/hevc1.m3u8",
                    "encodeFormat": "h265",
                    "audioInfo": "spa,eng",
                })
            if req.url.path == "/hls/hevc1.m3u8":
                return httpx.Response(200, text="#EXTM3U\n#EXTINF:4,\n/seg/hevc1/0.ts\n")
            if req.url.path == "/hls_h264/hevc1.m3u8":
                return httpx.Response(200, text="#EXTM3U\n#EXTINF:4,\n/seg_h264/hevc1/0.ts\n")
            if req.url.path == "/seg/hevc1/0.ts":
                return httpx.Response(200, content=b"hevc-ts")
            if req.url.path == "/seg_h264/hevc1/0.ts":
                return httpx.Response(200, content=b"h264-ts")
            raise AssertionError(req.url)

        app = self.client.app.state
        app.catalog = None
        app.upstream._transport = httpx.MockTransport(upstream)
        with patch("xstream.audio_tracks._probe", return_value=["spa", "eng"]):
            res = self.client.post("/api/v1/playback/hevc1", json={"hevc": True}, headers=self.tv)
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["codec"], "hevc")
            self.assertTrue(data["hls"].startswith("/api/v1/media/"))
            self.assertTrue(data["hlsH264"].startswith("/hls_h264/"))

            master = self.client.get(data["hls"], headers=self.tv).text
            self.assertIn("hvc1.1.6.L93.B0", master)
            v_pl = master.splitlines()[-1]
            seg_url = self.client.get(v_pl, headers=self.tv).text.splitlines()[-1]
            with patch("xstream.audio_tracks.split", return_value={"v": b"hevc-video-only"}) as split:
                self.assertEqual(self.client.get(seg_url, headers=self.tv).content, b"hevc-video-only")
                split.assert_called_once_with(b"hevc-ts", ["spa", "eng"])

            # Fallback grant still serves H.264 playlist/segments on the same session
            fb_master = self.client.get(data["hlsH264"], headers=self.tv).text
            self.assertIn("avc1.4d401f", fb_master)
            fb_pl = fb_master.splitlines()[-1]
            fb_seg = self.client.get(fb_pl, headers=self.tv).text.splitlines()[-1]
            with patch("xstream.audio_tracks.split", return_value={"v": b"h264-video-only"}):
                self.assertEqual(self.client.get(fb_seg, headers=self.tv).content, b"h264-video-only")
        self.assertIn("/seg/hevc1/0.ts", seen_paths)

    def test_preload_endpoints_require_auth_and_queue(self):
        seen = []
        def upstream(req):
            seen.append((req.url.path, str(req.url.query)))
            if req.url.path == "/api/live":
                return origin(req)
            if req.url.path.startswith("/api/live/play/"):
                return origin(req)
            if req.url.path == "/api/play/vod1":
                return httpx.Response(200, json={"sessionId": "vod1", "hlsH264": "/hls_h264/vod1.m3u8"})
            return httpx.Response(200, text="#EXTM3U\n#EXTINF:4,\n/seg/vod1/0.ts\n")

        app = self.client.app.state
        app.catalog = None
        app.upstream._transport = httpx.MockTransport(upstream)
        self.assertEqual(self.client.post("/api/v1/preload", json={"kind": "vod", "key": "vod1"}).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/tv/preload", json={"kind": "vod", "item": "vod1"}).status_code, 401)
        r_vod = self.client.post("/api/v1/tv/preload", json={"kind": "vod", "item": "vod1", "episode": 2, "hevc": True}, headers=self.tv)
        self.assertEqual(r_vod.status_code, 202)
        r_live = self.client.post("/api/v1/preload", json={"kind": "live", "key": digest("☆ TV+")}, headers=self.tv)
        self.assertEqual(r_live.status_code, 202)
        # Wait briefly via TestClient event loop by doing one more quick request
        self.client.get("/api/v1/health")
        self.assertTrue(any(p == "/api/play/vod1" and "hevc=1" in q for p, q in seen))
