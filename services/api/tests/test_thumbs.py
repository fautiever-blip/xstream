import io
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from xstream.main import create_app
from xstream.thumbs import MAX_STREAK, SIZES, TALL, WIDE, Thumbs, decode, picture_id, pick, prepare, shrink
from xstream.tv import _IMAGE_CDN_HOST, Screen, View

KEY = "66a33127-ad87-4118-98ea-baac3f7b2094"
SRC = f"https://{_IMAGE_CDN_HOST}/public/images/{KEY}"


def picture(w=1920, h=1080, fmt="PNG", mode="RGB", color=(200, 30, 60)):
    out = io.BytesIO()
    Image.new(mode, (w, h), color).save(out, fmt)
    return out.getvalue()


class Cdn:
    def __init__(self, body=None, status=200):
        self.calls, self.body, self.status = [], body or picture(), status

    def __call__(self, request):
        self.calls.append(str(request.url))
        return httpx.Response(self.status, content=self.body)


def thumbs(folder, cdn, **kw):
    return Thumbs(folder, "https://tv.test", transport=httpx.MockTransport(cdn), **kw)


def wait(check):
    limit = time.monotonic() + 5
    while not check():
        assert time.monotonic() < limit, "sin respuesta"
        time.sleep(0.01)


class ThumbRules(TestCase):
    def test_every_catalog_card_has_a_size_that_covers_it(self):
        cards = [(180, 255), (177, 249), (189, 284), (198, 273), (204, 306), (324, 183), (504, 225),
                 (672, 378), (768, 432), (840, 474), (1188, 612)]
        for w, h in cards:
            size = SIZES[pick(w, h)]
            self.assertTrue(size[0] >= w and size[1] >= h, (w, h))
        for box in [(249, 222), (65, 52), (1920, 1080)]:
            self.assertIsNone(pick(*box))

    def test_only_known_catalog_addresses(self):
        self.assertEqual(picture_id(SRC), KEY)
        self.assertEqual(picture_id(SRC.upper().replace("HTTPS", "https").replace("PUBLIC/IMAGES", "public/images")), KEY)
        self.assertEqual(picture_id(SRC + ".jpg"), KEY)
        for bad in ["", SRC.replace("https", "http"), SRC + "/../../x", f"https://127.0.0.1/public/images/{KEY}",
                    f"https://{_IMAGE_CDN_HOST}@evil.test/public/images/{KEY}",
                    f"https://{_IMAGE_CDN_HOST}:8443/public/images/{KEY}",
                    f"https://{_IMAGE_CDN_HOST}/public/images/a.jpg"]:
            self.assertIsNone(picture_id(bad), bad)

    def test_shrink_crops_without_enlarging(self):
        self.assertEqual(shrink(Image.new("RGB", (1920, 1080)), (672, 378)).size, (672, 378))
        self.assertEqual(shrink(Image.new("RGB", (2000, 3000)), (218, 308)).size, (218, 308))
        small = shrink(Image.new("RGB", (262, 370)), (1280, 720)).size
        self.assertEqual(small, (262, 147))

    def test_transparency_and_formats(self):
        flat = decode(picture(40, 40, mode="RGBA", color=(255, 255, 255, 0)))
        self.assertEqual((flat.mode, flat.getpixel((0, 0))), ("RGB", (0x19, 0x19, 0x1E)))
        for bad in (b"<html>", picture(40, 40, "BMP")):
            with self.assertRaises(Exception):
                decode(bad)
        with patch("xstream.thumbs.MAX_PIXELS", 100), self.assertRaises(ValueError):
            decode(picture(40, 40))


class ThumbWork(TestCase):
    def test_first_view_never_waits_and_downloads_once(self):
        with TemporaryDirectory() as d:
            cdn = Cdn()
            t = thumbs(d, cdn)
            try:
                for _ in range(20):
                    self.assertEqual(t.url(SRC, 672, 378), SRC)
                wait(lambda: not t.pending)
                self.assertEqual(len(cdn.calls), 1)
                self.assertEqual(t.url(SRC, 672, 378), f"https://tv.test/api/v1/img/1/672/{KEY}.jpg")
                self.assertEqual(t.url(SRC, 324, 183), f"https://tv.test/api/v1/img/1/336/{KEY}.jpg")
                for name in WIDE:
                    with Image.open(t.path(name, KEY)) as image:
                        self.assertEqual((image.format, image.size), ("JPEG", SIZES[name]))
                        self.assertNotIn("progressive", image.info)
                self.assertFalse(list(Path(d).rglob("*.tmp")))
                self.assertEqual(t.url(SRC, 249, 222), SRC)
                self.assertEqual(t.url("", 672, 378), "")
                self.assertEqual(len(cdn.calls), 1)
            finally:
                t.close()

    def test_one_download_makes_both_posters(self):
        with TemporaryDirectory() as d:
            cdn = Cdn(picture(2000, 3000, "JPEG"))
            t = thumbs(d, cdn)

            def sizes():
                return [Image.open(io.BytesIO(t.path(name, KEY).read_bytes())).size for name in ("218", "436")]
            try:
                self.assertEqual(t.url(SRC, 204, 306), SRC)
                wait(lambda: not t.pending)
                self.assertEqual(sizes(), [(218, 308), (436, 616)])
                self.assertEqual(len(cdn.calls), 1)
                self.assertEqual(t.url(SRC, 204, 306), f"https://tv.test/api/v1/img/1/218/{KEY}.jpg")
                # Las hechas antes de existir la grande: se añade esa y la otra no se toca.
                t.path("436", KEY).unlink()
                os.utime(t.path("218", KEY), (1000, 1000))
                cdn.body = picture(262, 370)
                self.assertEqual(t.make(KEY, SRC, TALL), 1)
                self.assertEqual(t.path("218", KEY).stat().st_mtime, 1000)
                self.assertEqual(sizes(), [(218, 308), (262, 370)])
            finally:
                t.close()

    def test_failure_keeps_original_and_does_not_insist(self):
        with TemporaryDirectory() as d:
            cdn = Cdn(status=503)
            t = thumbs(d, cdn)
            try:
                with self.assertLogs("xstream.thumbs", "WARNING"):
                    t.url(SRC, 672, 378)
                    wait(lambda: t.failed)
                    wait(lambda: not t.pending)
                self.assertEqual(t.url(SRC, 672, 378), SRC)
                self.assertEqual((len(cdn.calls), len(t.pending)), (1, 0))
            finally:
                t.close()

    def test_download_limit_and_trim(self):
        with TemporaryDirectory() as d:
            t = thumbs(d, Cdn())
            try:
                with patch("xstream.thumbs.MAX_BYTES", 100), self.assertRaises(ValueError):
                    t.make(KEY, SRC, TALL)
                keys = [KEY[:-1] + c for c in "0123"]
                for i, key in enumerate(keys):
                    path = t.path("218", key)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"x" * 1000)
                    os.utime(path, (1000 + i, 1000 + i))
                t.touch(keys[0], TALL)
                t.max_disk = 3000
                self.assertLessEqual(t.trim(), 2700)
                self.assertEqual([t.path("218", k).is_file() for k in keys], [True, False, False, True])
            finally:
                t.close()

    def test_nightly_run_covers_news_and_stops_if_the_cdn_is_down(self):
        class Catalog:
            def search(self, q, kind, sort, limit, offset, *unused):
                rows = range(offset, min(offset + limit, 60))
                return [{"contentId": str(n), "posterList": [
                    {"fileType": kind_, "fileUrl": f"https://{_IMAGE_CDN_HOST}/public/images/{KEY[:-3]}{base + n:03x}"}
                    for kind_, base in (("icon", 0), ("stage", 1000))]} for n in rows], 60

        with TemporaryDirectory() as d:
            cdn = Cdn(picture(400, 300))
            t = thumbs(d, cdn)
            try:
                self.assertEqual(prepare(t, Catalog(), full=40, cards=60)["made"], 100)
                self.assertEqual(len(cdn.calls), 100)
                again = prepare(t, Catalog(), full=40, cards=60)
                self.assertEqual((again["made"], again["ready"], len(cdn.calls)), (0, 100, 100))
            finally:
                t.close()
        with TemporaryDirectory() as d:
            cdn = Cdn(status=500)
            t = thumbs(d, cdn)
            try:
                with self.assertLogs("xstream.thumbs", "WARNING"):
                    result = prepare(t, Catalog(), full=60, cards=60)
                self.assertLessEqual(len(cdn.calls), MAX_STREAK + 2)
                self.assertGreater(result["skipped"], 0)
            finally:
                t.close()


class ThumbRoute(TestCase):
    def test_public_route_and_screen(self):
        item = {"contentId": "x1", "name": "Título", "programType": "movie",
                "posterList": [{"fileType": "stage", "fileUrl": SRC}, {"fileType": "icon", "fileUrl": SRC}]}

        class Catalog:
            def get_item(self, key):
                return item

            def search(self, *args):
                return [dict(item, contentId=f"x{n}") for n in range(13)], 13

            def close(self):
                pass

        with TemporaryDirectory() as d, patch.dict(os.environ, {"XSTREAM_PWA_ORIGIN": "https://tv.test"}):
            with TestClient(create_app(Path(d) / "empty", Path(d) / "state")) as client:
                state, cdn = client.app.state, Cdn()
                self.assertEqual(state.thumbs.root, Path(d).resolve() / "thumbs" / "1")
                state.thumbs.http.close()
                state.thumbs.http = httpx.Client(transport=httpx.MockTransport(cdn))
                state.catalog = Catalog()
                state.catalog_page = state.catalog.search

                def art(page):
                    nodes = Screen(state, View(page=page, item="x1"), None, {}).draw()["nodes"]
                    return {n[5] for n in nodes if n[0] == "image" and n[5].startswith("https://")}

                self.assertEqual(art("0202"), {SRC})
                wait(lambda: not state.thumbs.pending)
                self.assertEqual(len(cdn.calls), 2)
                base = "https://tv.test/api/v1/img/1/"
                self.assertEqual(art("0202"), {f"{base}{n}/{KEY}.jpg" for n in ("218", "336", "672")})
                self.assertIn(f"{base}840/{KEY}.jpg", art("0401"))
                self.assertIn(f"{base}1280/{KEY}.jpg", art("0402"))

                good = client.get(f"/api/v1/img/1/672/{KEY}.jpg", headers={"Accept-Encoding": "gzip"})
                self.assertEqual((good.status_code, good.headers["content-type"]), (200, "image/jpeg"))
                self.assertEqual(good.headers["cache-control"], "public, max-age=31536000, immutable")
                self.assertNotIn("content-encoding", good.headers)
                self.assertEqual(client.head(f"/api/v1/img/1/672/{KEY}.jpg").status_code, 200)
                for bad in [f"2/672/{KEY}.jpg", f"1/999/{KEY}.jpg", f"1/672/{KEY[:-1]}0.jpg", "1/672/..%2f..%2fstate.jpg",
                            "1/672/a.jpg", f"1/672/{KEY.upper()}.jpg"]:
                    r = client.get("/api/v1/img/" + bad)
                    self.assertEqual(r.status_code, 404, bad)
                self.assertEqual(client.get(f"/api/v1/img/1/672/{KEY[:-1]}0.jpg").headers["cache-control"], "no-store")
                self.assertEqual(len(cdn.calls), 2)
                self.assertEqual(client.get("/api/v1/runtime").headers["cache-control"], "private, no-store")
