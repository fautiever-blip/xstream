"""Reparto del índice .idxg en segmentos: sin trozos cortos ni bytes perdidos."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from app import player
from vendor.idxg import MIN_SEGMENT_MS, merge_short, segments_from_idxg


def index(*durations, tail=0, tail_bytes=0):
    """Índice con un registro (fin_ms, fin_bytes) por segmento, a 10 bytes/ms."""
    records, t = [], 0
    for d in durations:
        t += d
        records.append((t, t * 10))
    return {"records": records, "total_size": t * 10 + tail_bytes, "total_duration_ms": t + tail}


class Segments(unittest.TestCase):
    def durations(self, *args, **kwargs):
        return [s["dur_ms"] for s in segments_from_idxg(index(*args, **kwargs))]

    def test_normal_segments_are_untouched(self):
        self.assertEqual(self.durations(5000, 1000, 2000), [5000, 1000, 2000])

    def test_short_joins_the_next_one(self):
        self.assertEqual(self.durations(5000, 41, 2000, 3000), [5000, 2041, 3000])

    def test_run_of_shorts_stops_at_the_minimum(self):
        self.assertEqual(self.durations(400, 400, 400, 400, 5000), [1200, 5400])

    def test_short_ending_joins_the_previous_one(self):
        self.assertEqual(self.durations(5000, 2000, 83), [5000, 2083])
        self.assertEqual(self.durations(5000, 2000, tail=42, tail_bytes=99), [5000, 2042])
        self.assertEqual(self.durations(5000, 2000, tail=0, tail_bytes=99), [5000, 2000])

    def test_long_ending_is_kept(self):
        self.assertEqual(self.durations(5000, tail=3000, tail_bytes=99), [5000, 3000])

    def test_whole_video_shorter_than_minimum(self):
        self.assertEqual(self.durations(200, 41), [MIN_SEGMENT_MS])
        self.assertEqual(self.durations(), [])

    def test_ranges_cover_the_file_without_gaps(self):
        idx = index(*[41, 5000, 83, 83, 900, 2000, 125, 126, 3000, 42] * 20, tail=60, tail_bytes=77)
        segs = segments_from_idxg(idx)
        self.assertEqual(segs[0]["offset"], 0)
        for a, b in zip(segs, segs[1:]):
            self.assertEqual(a["offset"] + a["size"], b["offset"])
            self.assertEqual(a["start_ms"] + a["dur_ms"], b["start_ms"])
        self.assertEqual(segs[-1]["offset"] + segs[-1]["size"], idx["total_size"])
        self.assertEqual(sum(s["dur_ms"] for s in segs), idx["total_duration_ms"])
        self.assertGreaterEqual(min(s["dur_ms"] for s in segs), MIN_SEGMENT_MS)
        self.assertEqual(merge_short(segs), segs)


class CacheKey(unittest.IsolatedAsyncioTestCase):
    async def test_new_split_never_reads_the_old_piece(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(player.config, "SEGCACHE_DIR", Path(tmp)):
            media = Mock(fetch_range=AsyncMock(side_effect=lambda url, headers, a, b, backups: b"x" * (b - a + 1)))
            instance = player.Player(Mock(), media)
            self.addCleanup(instance.shutdown)
            for size in (4, 9):
                session = {"sessionId": "s", "mediaUrl": "u", "segments": [{"offset": 0, "size": size}]}
                self.assertEqual(len(await instance.raw_segment(session, 0)), size)


if __name__ == "__main__":
    unittest.main()
