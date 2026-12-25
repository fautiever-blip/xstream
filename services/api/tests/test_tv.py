from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from xstream.tv import Screen, View, jumps
from xstream.main import create_app
from fastapi.testclient import TestClient
from unittest.mock import patch
import json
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

    def get_items_raw(self, keys):
        return {key: json.dumps(film(int(key))).encode() for key in keys}

    def search(self, q, kind, sort, limit, offset, *unused):
        return [film(i + offset + 1) for i in range(limit)], 100

    def close(self):
        pass


def connect(*buttons, focus="", **state):
    """Calcula los saltos del mando entre estos botones: (nombre, caja, saltos ya fijados)."""
    controls = [{"id": k, "box": list(box), "edges": dict(*edges)} for k, box, *edges in buttons]
    screen = SimpleNamespace(controls=controls, focus=focus, **state)
    Screen.connect(screen)
    return screen.focus, {b["id"]: b["edges"] for b in controls}


class RemoteJumps(TestCase):
    A = ("a", (0, 0, 100, 50))

    def jump(self, *others, **state):
        return connect(self.A, *others, **state)[1]["a"]

    def test_grid(self):
        focus, edges = connect(
            self.A, ("b", (120, 0, 100, 50)), ("c", (0, 70, 100, 50)), ("d", (120, 70, 100, 50)), focus="gone"
        )
        self.assertEqual(focus, "a")
        self.assertEqual(
            edges,
            {
                "a": dict(left="a", right="b", up="a", down="c"),
                "b": dict(left="a", right="b", up="b", down="d"),
                "c": dict(left="c", right="d", up="a", down="c"),
                "d": dict(left="c", right="d", up="b", down="d"),
            },
        )

    def test_nearest(self):
        straight = ("straight", (0, 230, 100, 50))
        for expected, *others in (
            # Desviarse cuesta 0,6 por punto, y 300 más si el botón cae fuera de la columna.
            ("straight", straight, ("near", (60, 200, 100, 50))),
            ("near", straight, ("near", (60, 190, 100, 50))),
            ("straight", straight, ("near", (110, 70, 100, 50))),
            ("near", ("straight", (0, 450, 100, 50)), ("near", (110, 70, 100, 50))),
            ("m", ("z", (-40, 100, 100, 50)), ("m", (40, 100, 100, 50))),  # Empate: por nombre.
        ):
            with self.subTest(others=others):
                self.assertEqual(self.jump(*others)["down"], expected)

    def test_rows(self):
        for y, right, down in ((47, "b", "a"), (48, "b", "b"), (49, "b", "b"), (50, "a", "b")):
            with self.subTest(y=y):
                edges = self.jump(("b", (110, y, 100, 50)))
                self.assertEqual((edges["right"], edges["down"]), (right, down))
        for y, expected in ((33, "low"), (34, "level")):
            with self.subTest(y=y):
                edges = self.jump(("low", (120, y, 100, 50)), ("level", (140, 0, 100, 50)))
                self.assertEqual(edges["right"], expected)

    def test_menu_is_reached_only_from_the_left_edge(self):
        menu = [("nav0", (-200, 0, 50, 50)), ("nav1", (-200, 60, 50, 50))]
        self.assertEqual(self.jump(*menu, active="nav1"), dict(left="nav1", right="a", up="a", down="a"))
        self.assertEqual(self.jump(*menu, active="nav0")["left"], "nav0")
        self.assertEqual(self.jump(*menu, active="nav9")["left"], "a")
        self.assertEqual(self.jump(*menu)["left"], "a")
        self.assertEqual(self.jump(*menu, ("b", (-120, 0, 100, 50)), active="nav1")["left"], "b")
        self.assertEqual(connect(self.A, *menu)[1]["nav0"], dict(left="nav0", right="a", up="nav0", down="nav0"))

    def test_fixed_jumps_win(self):
        fixed = ("a", (0, 0, 100, 50), dict(right="c", down="@ok", up="gone"))
        others = ("b", (120, 0, 100, 50)), ("c", (240, 0, 100, 50)), ("d", (0, 70, 100, 50))
        self.assertEqual(connect(fixed, *others)[1]["a"], dict(right="c", down="@ok", up="a", left="a"))
        self.assertEqual(self.jump(*others), dict(left="a", right="b", up="a", down="d"))

    def test_same_layout_is_computed_once(self):
        jumps.cache_clear()
        b = ("b", (120, 0, 100, 50))
        first = connect(self.A, b)[1]
        first["a"]["right"] = "changed"
        self.assertEqual(connect(self.A, b)[1]["a"]["right"], "b")
        self.assertEqual(jumps.cache_info().misses, 1)
        self.assertEqual(connect(self.A, ("b", (0, 70, 100, 50)))[1]["a"], dict(left="a", right="a", up="a", down="b"))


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
