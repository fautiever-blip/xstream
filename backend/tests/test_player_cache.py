"""Caché de segmentos: evicción LRU, concurrencia y event loop libre. Sin red."""

import asyncio
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from app import player
from app.player import DiskCache


def ts_files(folder):
    return {p.name: p.stat().st_size for p in Path(folder).glob("*.ts")}


class DiskCacheTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def seed(self, *names, size=10):
        """Archivos ya presentes al arrancar, del más antiguo al más reciente."""
        for i, name in enumerate(names):
            (self.dir / name).write_bytes(b"x" * size)
            os.utime(self.dir / name, (1000 + i, 1000 + i))

    def test_evicts_least_recently_used(self):
        cache = DiskCache(self.dir, 30)
        for name in ("a.ts", "b.ts", "c.ts"):
            cache.put(name, b"x" * 10)
        self.assertEqual(cache.get("a.ts"), b"x" * 10)
        cache.put("d.ts", b"x" * 10)
        self.assertEqual(set(ts_files(self.dir)), {"a.ts", "c.ts", "d.ts"})
        self.assertIsNone(cache.get("b.ts"))

    def test_eviction_never_stats(self):
        cache = DiskCache(self.dir, 50)
        for i in range(5):
            cache.put(f"{i}.ts", b"x" * 10)
        with patch.object(Path, "stat", side_effect=AssertionError("stat al expulsar")):
            cache.put("nuevo.ts", b"x" * 30)
        self.assertEqual(set(ts_files(self.dir)), {"3.ts", "4.ts", "nuevo.ts"})

    def test_overwrite_counts_size_once(self):
        cache = DiskCache(self.dir, 100)
        cache.put("a.ts", b"x" * 60)
        cache.put("a.ts", b"y" * 40)
        self.assertEqual(cache._total, 40)
        self.assertEqual(cache.get("a.ts"), b"y" * 40)

    def test_restart_keeps_order_applies_new_limit_and_cleans_tmp(self):
        self.seed("z_viejo.ts", "m_medio.ts", "a_nuevo.ts")
        (self.dir / "roto.ts.tmp").write_bytes(b"x")
        cache = DiskCache(self.dir, 20)
        self.assertEqual(set(os.listdir(self.dir)), {"m_medio.ts", "a_nuevo.ts"})
        cache.get("m_medio.ts")
        self.assertEqual(list(DiskCache(self.dir, 20)._index), ["a_nuevo.ts", "m_medio.ts"])

    def test_file_removed_outside_stops_counting(self):
        cache = DiskCache(self.dir, 100)
        cache.put("a.ts", b"x" * 10)
        os.remove(self.dir / "a.ts")
        self.assertIsNone(cache.get("a.ts"))
        self.assertEqual(cache._total, 0)

    def test_failed_write_leaves_no_trace(self):
        cache = DiskCache(self.dir, 100)
        with patch.object(player.os, "replace", side_effect=OSError(28, "disco lleno")), patch("builtins.print"):
            cache.put("a.ts", b"x" * 10)
        self.assertEqual(os.listdir(self.dir), [])
        self.assertEqual(cache._total, 0)

    def test_threads_keep_index_and_disk_in_sync(self):
        cache = DiskCache(self.dir, 2000)
        bad = []

        def work(seed):
            for i in range(150):
                n = (seed * 7 + i) % 40
                body = bytes([n]) * 100
                if i % 2:
                    cache.put(f"{n}.ts", body)
                elif cache.get(f"{n}.ts") not in (None, body):
                    bad.append(n)

        with patch("builtins.print"), ThreadPoolExecutor(8) as pool:
            list(pool.map(work, range(8)))
        self.assertEqual(bad, [])
        self.assertLessEqual(cache._total, 2000)
        self.assertEqual(cache._total, sum(cache._index.values()))
        self.assertEqual(list(self.dir.glob("*.tmp")), [])
        if os.name != "nt":  # Windows no deja borrar un archivo que se está leyendo
            self.assertEqual(ts_files(self.dir), dict(cache._index))


class PlayerCacheTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(player.config, "SEGCACHE_DIR", Path(tmp.name)))
        self.enterContext(patch.object(player.config, "SEGCACHE_MAX_BYTES", 1000))
        self.media = Mock(fetch_range=AsyncMock(return_value=b"raw!"))
        self.encode = self.enterContext(
            patch.object(player, "_transcode_segment_bytes", return_value=b"h264")
        )
        self.player = player.Player(Mock(), self.media)
        self.addCleanup(self.player.shutdown)
        self.session = {
            "sessionId": "s",
            "mediaUrl": "https://cdn.example/a.ts",
            "segments": [{"offset": 0, "size": 4, "start_ms": 0, "dur_ms": 1000}],
        }

    async def test_disk_hit_skips_fetch_and_encode(self):
        self.assertEqual(await self.player.segment(self.session, 0), b"h264")
        self.player._ram.clear()
        self.assertEqual(await self.player.segment(self.session, 0), b"h264")
        self.media.fetch_range.assert_awaited_once()
        self.encode.assert_called_once()

    async def test_disk_never_runs_on_event_loop(self):
        threads = set()
        for name in ("get", "put"):
            real = getattr(self.player._disk, name)

            def spy(*args, real=real):
                threads.add(threading.current_thread())
                return real(*args)

            setattr(self.player._disk, name, spy)
        await self.player.segment(self.session, 0)
        self.assertTrue(threads)
        self.assertNotIn(threading.current_thread(), threads)

    async def test_slow_disk_miss_does_not_repeat_work(self):
        """B falla en disco mientras A termina: no debe volver a descargar."""
        real, first, release = self.player._disk.get, threading.Event(), threading.Event()
        calls = []

        def slow_get(name):
            calls.append(name)
            data = real(name)
            if len(calls) == 2:
                first.set()
                release.wait(2)
            return data

        gate = asyncio.Event()

        async def fetch(*args, **kwargs):
            await gate.wait()
            return b"raw!"

        self.media.fetch_range.side_effect = fetch
        self.player._disk.get = slow_get
        a = asyncio.create_task(self.player.raw_segment(self.session, 0))
        await asyncio.sleep(0.05)
        b = asyncio.create_task(self.player.raw_segment(self.session, 0))
        await asyncio.sleep(0.05)
        gate.set()
        self.assertEqual(await a, b"raw!")
        self.player._ram.clear()
        release.set()
        self.assertEqual(await b, b"raw!")
        self.assertEqual(self.media.fetch_range.await_count, 1)

    async def test_disk_failure_still_serves_segment(self):
        with patch.object(player.os, "replace", side_effect=OSError(28, "disco lleno")), patch("builtins.print"):
            self.assertEqual(await self.player.segment(self.session, 0), b"h264")


if __name__ == "__main__":
    unittest.main()
