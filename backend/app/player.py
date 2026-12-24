"""Reproducción HLS + transcodificador H.264 con caché RAM + disco y
prewarm/prefetch con prioridad.

- Caché RAM (LRU) y disco (``data/segcache/``) con clave que incluye la versión
  del encoder.
- Transcodificación ffmpeg en un ejecutor acotado; prioridad alta para la
  petición del reproductor, baja para prewarm/prefetch.
- *Single-flight* por segmento: dos peticiones del mismo segmento comparten el
  resultado.
"""
from __future__ import annotations

import asyncio
import hashlib
import math
import os
import subprocess
import tempfile
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config
from .metrics import metrics
from .media import MediaClient
from .sessions import SessionStore

FFMPEG = config.FFMPEG
_ENCODER_VERSION = config.ENCODER_VERSION + "-tracks-v1"


def _transcode_segment_bytes(in_bytes: bytes, start_sec: float) -> bytes:
    """ffmpeg: HEVC/TS -> H.264/AAC TS (bloqueante; ejecutar en un hilo)."""
    fd_in, in_path = tempfile.mkstemp(suffix=".ts", prefix="xst_in_")
    os.close(fd_in)
    out_path = in_path + ".out.ts"
    try:
        with open(in_path, "wb") as f:
            f.write(in_bytes)
        cmd = [
            FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-i", in_path,
            "-map", "0:v:0", "-map", "0:a?", "-map", "0:s?", "-c:s", "copy",
            "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "main", "-level", "3.1", "-crf", "23", "-threads", "4",
            "-c:a", "aac", "-b:a", "128k",
            "-mpegts_flags", "+resend_headers",
            "-output_ts_offset", f"{start_sec:.3f}",
            "-f", "mpegts", out_path,
        ]
        p = subprocess.run(cmd, capture_output=True, timeout=90)
        if p.returncode != 0 or not os.path.exists(out_path):
            raise RuntimeError("ffmpeg failed: " + p.stderr.decode("utf-8", "replace")[-300:])
        with open(out_path, "rb") as f:
            return f.read()
    finally:
        for fp in (in_path, out_path):
            try:
                os.remove(fp)
            except OSError:
                pass


class DiskCache:
    """Caché en disco de segmentos transcodificados, con evicción por tamaño."""

    def __init__(self, directory: Path, max_bytes: int) -> None:
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._sizes: dict[str, int] = {}
        self._total = 0
        self._scan()

    def _scan(self) -> None:
        for f in self.dir.glob("*.ts"):
            try:
                self._sizes[f.name] = f.stat().st_size
            except OSError:
                continue
        self._total = sum(self._sizes.values())

    def filename(self, key) -> str:
        digest = hashlib.sha1(str(key).encode("utf-8")).hexdigest()
        return digest + ".ts"

    def get(self, filename: str) -> bytes | None:
        p = self.dir / filename
        try:
            data = p.read_bytes()
            # toque de mtime para el LRU
            os.utime(p, None)
            return data
        except OSError:
            return None

    def put(self, filename: str, data: bytes) -> None:
        p = self.dir / filename
        tmp = self.dir / (filename + ".tmp")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, p)
        with self._lock:
            old = self._sizes.get(filename, 0)
            self._sizes[filename] = len(data)
            self._total += len(data) - old
            self._evict()

    def _evict(self) -> None:
        while self._total > self.max_bytes and self._sizes:
            oldest_name = None
            oldest_mtime = None
            for fn in self._sizes:
                try:
                    mt = (self.dir / fn).stat().st_mtime
                except OSError:
                    mt = 0.0
                if oldest_mtime is None or mt < oldest_mtime:
                    oldest_mtime = mt
                    oldest_name = fn
            if oldest_name is None:
                break
            self._total -= self._sizes.pop(oldest_name, 0)
            try:
                os.remove(self.dir / oldest_name)
            except OSError:
                pass


class Player:
    def __init__(self, store: SessionStore, media: MediaClient) -> None:
        self.store = store
        self.media = media
        self._ram: OrderedDict[tuple, bytes] = OrderedDict()
        self._ram_lock = threading.Lock()
        self._disk = DiskCache(config.SEGCACHE_DIR, config.SEGCACHE_MAX_BYTES)
        self._hi = ThreadPoolExecutor(max_workers=config.TRANSCODE_WORKERS, thread_name_prefix="xst-hi")
        self._lo = ThreadPoolExecutor(max_workers=config.PREFETCH_WORKERS, thread_name_prefix="xst-lo")
        self._inflight: dict[tuple, asyncio.Future] = {}
        self._inflight_lock = asyncio.Lock()

    # -- caché RAM -------------------------------------------------------- #
    def _ram_get(self, key: tuple) -> bytes | None:
        with self._ram_lock:
            data = self._ram.get(key)
            if data is not None:
                self._ram.move_to_end(key)
            return data

    def _ram_put(self, key: tuple, data: bytes) -> None:
        with self._ram_lock:
            self._ram[key] = data
            self._ram.move_to_end(key)
            while len(self._ram) > config.RAM_SEG_CACHE_MAX:
                self._ram.popitem(last=False)

    def _key(self, session: dict, index: int, mode: str = _ENCODER_VERSION) -> tuple:
        return (
            session["sessionId"],
            session.get("mediaCode"),
            index,
            mode,
        )

    # -- obtención de segmento ------------------------------------------- #
    async def raw_segment(self, session: dict, index: int, priority: str = "hi") -> bytes:
        segs = session.get("segments", [])
        if index < 0 or index >= len(segs):
            raise ValueError("segment out of range")
        key = self._key(session, index, "raw-v1")

        cached = self._ram_get(key)
        if cached is not None:
            metrics.hit()
            return cached

        fname = self._disk.filename(key)
        data = self._disk.get(fname)
        if data is not None:
            metrics.hit()
            self._ram_put(key, data)
            return data

        metrics.miss()
        return await self._single_flight(key, session, segs[index], priority, transcode=False)

    async def segment(self, session: dict, index: int, priority: str = "hi") -> bytes:
        segs = session.get("segments", [])
        if index < 0 or index >= len(segs):
            raise ValueError("segment out of range")
        key = self._key(session, index)

        cached = self._ram_get(key)
        if cached is not None:
            metrics.hit()
            return cached

        fname = self._disk.filename(key)
        data = self._disk.get(fname)
        if data is not None:
            metrics.hit()
            self._ram_put(key, data)
            return data

        metrics.miss()
        return await self._single_flight(key, session, segs[index], priority, transcode=True)

    async def _single_flight(self, key, session, sg, priority, transcode: bool = True) -> bytes:
        async with self._inflight_lock:
            fut = self._inflight.get(key)
            if fut is None:
                coro = (
                    self._fetch_transcode(key, session, sg, priority)
                    if transcode
                    else self._fetch_raw(key, session, sg)
                )
                fut = asyncio.ensure_future(coro)
                self._inflight[key] = fut
        try:
            return await fut
        finally:
            async with self._inflight_lock:
                if self._inflight.get(key) is fut:
                    self._inflight.pop(key, None)

    async def _fetch_raw(self, key, session, sg) -> bytes:
        start = sg["offset"]
        end = sg["offset"] + sg["size"] - 1
        data = None
        last_err = None
        metric_name = "vod.first.download" if key[2] == 0 else "vod.download"
        # Reintento ante fallos transitorios del CDN (licencia/rango).
        for attempt in range(2):
            try:
                with metrics.timed(metric_name):
                    data = await self.media.fetch_range(
                        session["mediaUrl"], session.get("headers"), start, end
                    )
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
                await asyncio.sleep(0.3 * (attempt + 1))
        if data is None:
            raise RuntimeError("CDN fetch failed: " + repr(last_err)[:160])
        if len(data) != sg["size"]:
            raise RuntimeError(f"segment fetch short: {len(data)} != {sg['size']}")
        self._ram_put(key, data)
        self._disk.put(self._disk.filename(key), data)
        return data

    async def _fetch_transcode(self, key, session, sg, priority) -> bytes:
        data = await self.raw_segment(session, key[2], priority=priority)
        start_sec = sg["start_ms"] / 1000.0
        executor = self._hi if priority == "hi" else self._lo
        loop = asyncio.get_running_loop()
        with metrics.timed("vod.first.encode" if key[2] == 0 else "vod.encode"):
            out = await loop.run_in_executor(executor, _transcode_segment_bytes, data, start_sec)
        self._ram_put(key, out)
        self._disk.put(self._disk.filename(key), out)
        return out

    # -- prewarm / prefetch ---------------------------------------------- #
    def prewarm(self, session: dict, transcode: bool = True) -> None:
        """Prioriza la primera imagen antes de ocupar los workers con el resto."""
        count = min(config.PREWARM_SEGMENTS, len(session.get("segments", [])))
        if count:
            asyncio.create_task(self._start(session, count, transcode))

    async def _start(self, session: dict, count: int, transcode: bool = True) -> None:
        try:
            if transcode:
                await self.segment(session, 0, priority="hi")
            else:
                await self.raw_segment(session, 0, priority="hi")
        except Exception:
            # La petición real tiene su propio manejo de errores y puede reintentar.
            return
        for i in range(1, count):
            asyncio.create_task(self._guarded(session, i, transcode))

    def prefetch(self, session: dict, index: int, transcode: bool = True) -> None:
        """Prefetch de index+1..index+PREFETCH_AHEAD (prioridad baja)."""
        total = len(session.get("segments", []))
        for i in range(index + 1, min(index + 1 + config.PREFETCH_AHEAD, total)):
            asyncio.ensure_future(self._guarded(session, i, transcode))

    async def _guarded(self, session: dict, index: int, transcode: bool = True) -> None:
        try:
            if transcode:
                await self.segment(session, index, priority="lo")
            else:
                await self.raw_segment(session, index, priority="lo")
        except Exception:
            # el prewarm/prefetch nunca debe romper la petición real
            return

    # -- playlist --------------------------------------------------------- #
    def build_m3u8(self, session: dict, transcode: bool = False) -> str:
        segs = session.get("segments", [])
        maxdur = 1.0
        for sg in segs:
            maxdur = max(maxdur, sg["dur_ms"] / 1000.0)
        target = int(math.ceil(maxdur))
        prefix = "seg_h264" if transcode else "seg"
        out = [
            "#EXTM3U",
            "#EXT-X-VERSION:3",
            "#EXT-X-PLAYLIST-TYPE:VOD",
            f"#EXT-X-TARGETDURATION:{target}",
            "#EXT-X-MEDIA-SEQUENCE:0",
        ]
        for i, sg in enumerate(segs):
            out.append(f"#EXTINF:{sg['dur_ms'] / 1000.0:.3f},")
            out.append(f'/{prefix}/{session["sessionId"]}/{i}.ts')
        out.append("#EXT-X-ENDLIST")
        return "\n".join(out) + "\n"

    def shutdown(self) -> None:
        self._hi.shutdown(wait=False, cancel_futures=True)
        self._lo.shutdown(wait=False, cancel_futures=True)
