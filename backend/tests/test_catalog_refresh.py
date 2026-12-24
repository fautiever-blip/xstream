import json
import sqlite3
import tempfile
from pathlib import Path
from unittest import TestCase

from scripts.refresh_catalog import (
    DEFAULT_IMAGE_HOST,
    compute_updated_num,
    parse_timestamp,
    refresh_catalog_db,
    refresh_live_posters,
    rewrite_poster_url,
)


def _create_catalog(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE titles (
            contentId TEXT PRIMARY KEY,
            name TEXT,
            alias TEXT,
            programType TEXT,
            type TEXT,
            tags TEXT,
            releaseTime TEXT,
            originalCountry TEXT,
            score_num REAL,
            updated_num INTEGER,
            name_norm TEXT,
            alias_norm TEXT,
            search_text TEXT,
            item_json TEXT
        );
        CREATE VIRTUAL TABLE titles_fts USING fts5(
            contentId UNINDEXED,
            programType UNINDEXED,
            name_norm UNINDEXED,
            score_num UNINDEXED,
            updated_num UNINDEXED,
            search_text,
            tokenize='trigram'
        );
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE adult_titles (
            contentId TEXT PRIMARY KEY,
            name TEXT,
            alias TEXT,
            programType TEXT,
            type TEXT,
            tags TEXT,
            releaseTime TEXT,
            originalCountry TEXT,
            score_num REAL,
            updated_num INTEGER,
            name_norm TEXT,
            alias_norm TEXT,
            search_text TEXT,
            item_json TEXT
        );
    """)
    rows = [
        {
            "contentId": "old-az",
            "name": "'A' gai wak",
            "programType": "movie",
            "releaseTime": "1983-12-22",
            "updateTime": "2026-12-18T00:00:00Z",
            "score": "7.5",
            "posterList": [
                {"fileType": "icon", "fileUrl": "https://dio3ka.lpsyujwj.xyz/public/images/aaa.jpg"},
            ],
        },
        {
            "contentId": "no-art",
            "name": "Sin Foto 2026",
            "programType": "movie",
            "releaseTime": "2026-12-20",
            "updateTime": "2026-12-20T00:00:00Z",
            "score": "9.0",
            "posterList": [],
        },
        {
            "contentId": "mid-2026",
            "name": "Estreno Intermedio",
            "programType": "movie",
            "releaseTime": "2026-11-15",
            "updateTime": "2026-12-10T10:00:00Z",
            "score": "8.0",
            "posterList": [
                {"fileType": "icon", "fileUrl": "http://jhxdvb.o8za4kpx.xyz/public/images/bbb.jpg"},
            ],
        },
    ]
    bulk_now = 1797562191
    for item in rows:
        con.execute(
            "INSERT INTO titles VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                item["contentId"],
                item["name"],
                "",
                item["programType"],
                "1",
                "Action",
                item["releaseTime"],
                "US",
                float(item["score"]),
                bulk_now,
                item["name"].lower(),
                "",
                item["name"].lower(),
                json.dumps(item),
            ),
        )
        con.execute(
            "INSERT INTO titles_fts VALUES (?,?,?,?,?,?)",
            (item["contentId"], item["programType"], item["name"].lower(), float(item["score"]), bulk_now, item["name"].lower()),
        )
    adult = {
        "contentId": "adult-1",
        "name": "Adulto",
        "programType": "movie",
        "releaseTime": "2026-10-01",
        "updateTime": "2026-12-01T00:00:00Z",
        "posterList": [{"fileType": "icon", "fileUrl": "https://udskgr.zzux45id.xyz/public/images/ad1.jpg"}],
    }
    con.execute(
        "INSERT INTO adult_titles VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("adult-1", "Adulto", "", "movie", "1", "Adult", "2026-10-01", "", 0.0, bulk_now, "adulto", "", "adulto", json.dumps(adult)),
    )
    con.commit()
    con.close()


class CatalogRefreshTest(TestCase):
    def test_timestamp_and_recency_ranking(self):
        now = parse_timestamp("2026-12-24T08:00:00Z")
        old_item = {"releaseTime": "1983-12-22", "updateTime": "2026-12-18T00:00:00Z"}
        new_item = {"releaseTime": "2026-12-11", "updateTime": "2026-12-21T14:37:12Z"}
        self.assertGreater(
            compute_updated_num(new_item, now, has_poster=True),
            compute_updated_num(old_item, now, has_poster=True),
        )
        # Re-toque reciente sobre título antiguo no supera a un estreno reciente.
        self.assertEqual(compute_updated_num(old_item, now, has_poster=True), parse_timestamp("1983-12-22"))
        # Ficha sin póster queda relegada al final.
        self.assertEqual(compute_updated_num(new_item, now, has_poster=False), 0)
        # Fecha futura (> +1 día) se acota para no congelar el primer lugar.
        promo_future = {"releaseTime": "2027-01-22", "updateTime": "2026-12-17T02:14:53Z"}
        self.assertLessEqual(compute_updated_num(promo_future, now, has_poster=True), now + 86400)

    def test_fetch_column_pages_keeps_partial_pages_on_error(self):
        from scripts.refresh_catalog import fetch_column_pages

        calls = []

        def flaky_call(ep, params, timeout=30):
            calls.append(params["pageNum"])
            if params["pageNum"] == 1:
                return {"assetList": [{"contentId": "a1"}], "totalSize": 1000}
            raise RuntimeError("aaa100027")

        items = fetch_column_pages(flaky_call, "76177", max_pages=3, page_size=1)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["contentId"], "a1")

    def test_rewrite_poster_url_normalizes_cdn_hosts(self):
        self.assertEqual(
            rewrite_poster_url("http://dio3ka.lpsyujwj.xyz/public/images/test.jpg", DEFAULT_IMAGE_HOST, None),
            f"https://{DEFAULT_IMAGE_HOST}/public/images/test.jpg",
        )
        self.assertEqual(rewrite_poster_url("", DEFAULT_IMAGE_HOST, None), "")

    def test_refresh_catalog_db_repairs_posters_and_orders_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "catalog.db"
            live = root / "live_channels.json"
            _create_catalog(db)
            live.write_text(
                json.dumps([{"channelCode": "c1", "name": "Canal 1", "posterList": [{"fileType": "icon", "fileUrl": "https://udskgr.zzux45id.xyz/public/images/live.png"}]}]),
                encoding="utf-8",
            )
            now = parse_timestamp("2026-12-24T09:00:00Z")
            fresh = [
                {
                    "contentId": "brand-new-2026",
                    "name": "Estreno Hoy",
                    "programType": "movie",
                    "releaseTime": "2026-12-22",
                    "updateTime": "2026-12-24T06:00:00Z",
                    "score": "8.4",
                    "tags": "Drama",
                    "posterList": [{"fileType": "icon", "fileUrl": "https://udskgr.zzux45id.xyz/public/images/hoy.jpg"}],
                }
            ]
            stats = refresh_catalog_db(db, fresh, target_host=DEFAULT_IMAGE_HOST, replace_hosts=None, now=now)
            self.assertEqual(stats["total"], 4)
            self.assertEqual(stats["inserted"], 1)

            live_fixed = refresh_live_posters(live, target_host=DEFAULT_IMAGE_HOST, replace_hosts=None)
            self.assertEqual(live_fixed, 1)
            live_data = json.loads(live.read_text(encoding="utf-8"))
            self.assertEqual(
                live_data[0]["posterList"][0]["fileUrl"],
                f"https://{DEFAULT_IMAGE_HOST}/public/images/live.png",
            )

            con = sqlite3.connect(db)
            ordered = [r[0] for r in con.execute("SELECT contentId FROM titles ORDER BY updated_num DESC, name COLLATE NOCASE")]
            self.assertEqual(ordered, ["brand-new-2026", "mid-2026", "old-az", "no-art"])
            old_json = json.loads(con.execute("SELECT item_json FROM titles WHERE contentId='old-az'").fetchone()[0])
            self.assertEqual(
                old_json["posterList"][0]["fileUrl"],
                f"https://{DEFAULT_IMAGE_HOST}/public/images/aaa.jpg",
            )
            fts_ids = [r[0] for r in con.execute("SELECT contentId FROM titles_fts ORDER BY updated_num DESC")]
            self.assertEqual(fts_ids[0], "brand-new-2026")
            con.close()
