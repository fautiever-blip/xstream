import shutil
import subprocess
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi import HTTPException

from xstream import audio_tracks

LANGUAGES = ["spa", "eng", "por"]


def sample(audios):
    inputs = [a for i in range(audios) for a in ("-f", "lavfi", "-i", f"sine=frequency={300 + 200*i}:duration=2")]
    maps = [a for i in range(audios) for a in ("-map", f"{i + 1}:a")]
    return subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=25:duration=2", *inputs,
         "-map", "0:v", *maps, "-c:v", "mpeg2video", "-c:a", "aac", "-output_ts_offset", "600", "-f", "mpegts", "pipe:1"],
        capture_output=True, check=True, timeout=30).stdout


@skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
class AudioSplit(TestCase):
    def alone(self, data, track):
        return audio_tracks.remux(data, audio_tracks.select(track, LANGUAGES))

    def test_one_run_returns_the_same_bytes_as_separate_runs(self):
        data = sample(3)
        with patch("xstream.audio_tracks.subprocess.run", wraps=subprocess.run) as run:
            parts = audio_tracks.split(data, LANGUAGES)
            self.assertEqual(run.call_count, 1)
        self.assertEqual(list(parts), ["v", "a0", "a1", "a2"])
        for track, part in parts.items():
            self.assertEqual(part, self.alone(data, track), track)

    def test_segment_without_one_audio_keeps_the_others(self):
        data = sample(2)
        self.assertEqual(audio_tracks.split(data, LANGUAGES), {})
        self.assertTrue(self.alone(data, "v"))
        self.assertTrue(self.alone(data, "a1"))
        with self.assertRaises(HTTPException):
            self.alone(data, "a2")

    def test_only_the_first_audios_share_the_run(self):
        with patch("xstream.audio_tracks.SPLIT_AUDIOS", 1):
            self.assertEqual(list(audio_tracks.split(sample(3), LANGUAGES)), ["v", "a0"])

    def test_no_temporary_space_falls_back(self):
        with patch("xstream.audio_tracks.tempfile.TemporaryDirectory", side_effect=OSError("full")):
            self.assertEqual(audio_tracks.split(b"transport", LANGUAGES), {})

    def test_timeout_does_not_add_more_work(self):
        with patch("xstream.audio_tracks.subprocess.run", side_effect=subprocess.TimeoutExpired("ffmpeg", 12)):
            with self.assertRaises(HTTPException) as raised:
                audio_tracks.split(b"transport", LANGUAGES)
        self.assertEqual(raised.exception.status_code, 503)
