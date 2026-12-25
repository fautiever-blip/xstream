"""Separate multiplexed AAC audio for HLS players that read only the first TS audio PID."""
import asyncio
import json
import re
import subprocess
import tempfile
from pathlib import Path

from fastapi import HTTPException

# Copy packet timestamps so the separate playlists stay synchronized across seeks.
FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-copyts", "-f", "mpegts", "-i", "pipe:0"]
COPY = ["-c", "copy", "-mpegts_copyts", "1", "-muxdelay", "0", "-f", "mpegts"]
# Titles carry 1-3 audios. Any beyond this are separated only when a player asks for them.
SPLIT_AUDIOS = 4
LANGUAGES = {
    "spa": ("es", "Español"), "eng": ("en", "Inglés"), "por": ("pt", "Portugués"),
    "fre": ("fr", "Francés"), "fra": ("fr", "Francés"), "ita": ("it", "Italiano"),
    "ger": ("de", "Alemán"), "deu": ("de", "Alemán"), "jpn": ("ja", "Japonés"),
    "kor": ("ko", "Coreano"), "zho": ("zh", "Chino"), "chi": ("zh", "Chino"),
}


def _probe(data):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-f", "mpegts", "-select_streams", "a",
         "-show_entries", "stream=index:stream_tags=language", "-of", "json", "pipe:0"],
        input=data, capture_output=True, timeout=6, check=True)
    return [s.get("tags", {}).get("language", "und") for s in json.loads(result.stdout)["streams"][:32]]


async def detect(app, ref):
    if ref not in app.audio_tracks:
        try:
            prefix = "seg"
            first = await app.upstream.get(f"/seg/{ref}/0.ts")
            if first.status_code == 404:
                prefix = "seg_h264"
                first = await app.upstream.get(f"/seg_h264/{ref}/0.ts")
            first.raise_for_status()
            raw_cache = getattr(app, "vod_raw_segs", None)
            if raw_cache is not None:
                raw_key = (prefix, ref, 0)
                raw_cache[raw_key] = first.content
                raw_cache.move_to_end(raw_key)
                while len(raw_cache) > 48:
                    raw_cache.popitem(last=False)
            async with app.remux:
                found = await asyncio.to_thread(_probe, first.content)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            return []
        if len(app.audio_tracks) >= 1024:
            app.audio_tracks.popitem(last=False)
        app.audio_tracks[ref] = found
    return app.audio_tracks[ref]


def master(roots, languages, codec="h264", hevc_tag="hvc1.1.6.L93.B0"):
    lines = ["#EXTM3U", "#EXT-X-VERSION:3"]
    seen = set()
    for index, lang in enumerate(languages):
        code = lang.lower() if re.fullmatch("[a-zA-Z]{2,3}", lang or "") else "und"
        code, name = LANGUAGES.get(code, (code, code.upper() if code != "und" else "Audio"))
        label = name if code not in seen and code != "und" else f"{name} {index+1}"
        default = "NO" if index else "YES"
        auto = "NO" if code in seen else "YES"
        seen.add(code)
        uri = f',URI="{roots}/a{index}/index.m3u8"' if len(languages) > 1 else ""
        lines.append(f'#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio",NAME="{label}",LANGUAGE="{code}",'
                     f'DEFAULT={default},AUTOSELECT={auto}{uri}')
    video = f"{roots}/v/index.m3u8" if len(languages) > 1 else roots.removesuffix("/track") + "/index.m3u8"
    video_codec = hevc_tag if codec == "hevc" else "avc1.4d401f"
    lines += [f'#EXT-X-STREAM-INF:BANDWIDTH=4500000,CODECS="{video_codec},mp4a.40.2",AUDIO="audio"', video]
    return "\n".join(lines) + "\n"


def select(track, languages):
    if len(languages) > 1:
        if track == "v":
            return ["-map", "0:v:0", "-map", "0:s?"]
        if re.fullmatch(r"a[0-9]{1,2}", track) and int(track[1:]) < len(languages):
            return ["-map", "0:a:" + track[1:]]
    raise HTTPException(404, "Pista no disponible")


def split(data, languages):
    """Separate the video and its audios in one ffmpeg run: starting it costs more than the copy.

    Return {track: bytes}. A track that is missing here must be requested through remux().
    """
    tracks = ["v", *(f"a{i}" for i in range(min(len(languages), SPLIT_AUDIOS)))]
    try:
        with tempfile.TemporaryDirectory(prefix="xstream-split-") as tmp:
            outputs = [arg for track in tracks
                       for arg in (*select(track, languages), *COPY, str(Path(tmp, track)))]
            subprocess.run([*FFMPEG, *outputs], input=data, capture_output=True, timeout=12, check=True)
            parts = {track: Path(tmp, track).read_bytes() for track in tracks}
    except subprocess.TimeoutExpired as exc:
        # Retrying each track now would add load to a server that is already behind.
        raise HTTPException(503, "Pista temporalmente no disponible") from exc
    except (OSError, subprocess.SubprocessError):
        # One damaged or absent audio stops the whole run; the others can still play on their own.
        return {}
    return {track: part for track, part in parts.items() if part}


def remux(data, mapping):
    try:
        process = subprocess.run([*FFMPEG, *mapping, *COPY, "pipe:1"],
                                 input=data, capture_output=True, timeout=12, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "Pista temporalmente no disponible") from exc
    if not process.stdout:
        raise HTTPException(503, "Sin datos de la pista solicitada")
    return process.stdout
