from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from xstream.tv import Screen, View
from xstream.main import create_app
from fastapi.testclient import TestClient
from unittest.mock import patch
import os


def film(n):
    return {
        "name": f"Título {n}",
        "contentId": str(n),
        "programType": "teleplay" if n % 2 else "movie",
        "updateCount": 18,
        "score": 8.6,
        "description": "Prueba de interfaz",
    }


class CatalogFixture:
    def get_item(self, key):
        return film(int(key))

    def search(self, q, kind, sort, limit, offset, *unused):
        return [film(i + offset + 1) for i in range(limit)], 100

    def close(self):
        pass


class TvContract(TestCase):
    def test_directional_graph(self):
        with TemporaryDirectory() as d, patch.dict(
            os.environ,
            {"XSTREAM_BOOTSTRAP_USERNAME": "tester", "XSTREAM_BOOTSTRAP_PASSWORD": "test-fixture-only"},
        ):
            with TestClient(create_app(Path(d) / "empty", Path(d) / "state")) as client:
                app = client.app.state
                app.catalog = CatalogFixture()
                _, token = app.store.add_device(1, "TV", "roku")
                account = app.store.device(token)
                from xstream import library

                library.save(app.store, 1, "3", True)
                library.progress(app.store, 1, "1", 2, 61000, 600000)
                _, second = app.store.add_device(1, "Android TV", "android-tv")
                assert client.get("/api/v1/favorites", headers={"Authorization": "Bearer " + second}).json()[
                    "ids"
                ] == ["3"]
                assert (
                    client.get("/api/v1/history", headers={"Authorization": "Bearer " + second}).json()[
                        "items"
                    ][0]["episode"]
                    == 2
                )
                live = {"items": [{"channelCode": str(i), "name": "Canal"} for i in range(7)], "total": 120}
                pages = [
                    f"{a:02}{b:02}"
                    for a, n in [
                        (2, 7),
                        (3, 2),
                        (4, 15),
                        (5, 9),
                        (6, 3),
                        (7, 5),
                        (8, 18),
                        (9, 1),
                        (10, 2),
                        (11, 2),
                    ]
                    for b in range(1, n + 1)
                    if (a, b) != (7, 3)
                ]
                for user in [account, None]:
                    failures = {}
                    for page in pages:
                        state = View(page=page, item="1" if page.startswith("05") else "2")
                        screen = Screen(app, state, user, live).draw()
                        focus = screen["focus"]
                        ids = {b["id"] for b in screen["controls"]}
                        self.assertIn(focus, ids)
                        self.assertEqual(len(ids), len(screen["controls"]))
                        visited = {focus}
                        for _ in ids:
                            for b in screen["controls"]:
                                if b["id"] in visited:
                                    for key, value in b["edges"].items():
                                        if value.startswith("@"):
                                            continue
                                        self.assertIn(value, ids)
                                        visited.add(value)
                        if visited != ids:
                            failures[page] = sorted(ids - visited)
                    self.assertFalse(failures)

    def test_poster_normalization_and_recent_series_grid(self):
        from xstream.tv import _IMAGE_CDN_HOST, _with_art, art

        broken = {
            "contentId": "x1",
            "name": "Con poster caído",
            "posterList": [{"fileType": "icon", "fileUrl": "http://dio3ka.lpsyujwj.xyz/public/images/a.jpg"}],
        }
        empty = {"contentId": "x2", "name": "Sin poster", "posterList": []}
        self.assertEqual(art(broken), f"https://{_IMAGE_CDN_HOST}/public/images/a.jpg")
        self.assertEqual(_with_art([empty, broken]), [broken])
        self.assertEqual(_with_art([empty]), [empty])

        with TemporaryDirectory() as d:
            with TestClient(create_app(Path(d) / "empty", Path(d) / "state")) as client:
                app = client.app.state
                calls = []

                class TrackingCatalog(CatalogFixture):
                    def search(self, q, kind, sort, limit, offset, *unused):
                        calls.append((kind, sort))
                        return super().search(q, kind, sort, limit, offset, *unused)

                app.catalog = TrackingCatalog()
                Screen(app, View(page="0501", section="0204"), None, {"items": [], "total": 0}).draw()
                self.assertEqual(calls[-1], ("teleplay", "recent"))
