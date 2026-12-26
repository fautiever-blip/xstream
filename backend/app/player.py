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
_DISK_WORKERS = 4
# Con la CPU llena, atender peticiones va antes que convertir.
_NICE = ("nice", "-n", "10") if os.name == "posix" else ()


def _transcode_segment_bytes(in_bytes: bytes, start_sec: float) -> bytes:
    """ffmpeg: HEVC/TS -> H.264/AAC TS (bloqueante; ejecutar en un hilo)."""
    fd_in, in_path = tempfile.mkstemp(suffix=".ts", prefix="xst_in_")
    os.close(fd_in)
    out_path = in_path + ".out.ts"
    try:
        with open(in_path, "wb") as f:
            f.write(in_bytes)
        cmd = [
            *_NICE, FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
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
    """Caché en disco de segmentos, con evicción LRU O(1) por tamaño.

    El orden de uso vive en memoria (``_index``, del más antiguo al más
    reciente), así que expulsar nunca consulta el disco. El mtime solo sirve
    para reconstruir ese orden al arrancar.

    ``get`` y ``put`` son bloqueantes: llamarlos desde un hilo.
    """

    def __init__(self, directory: Path, max_bytes: int) -> None:
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._index: OrderedDict[str, int] = OrderedDict()
        self._total = 0
        self._scan()
        with self._lock:
            # Si se ha bajado el límite, el sobrante se borra aquí y no en un put.
            self._evict()

    def _scan(self) -> None:
        found = []
        with os.scandir(self.dir) as entries:
            for entry in entries:
                try:
                    if entry.name.endswith(".tmp"):
                        os.remove(entry.path)  # escritura interrumpida
                    elif entry.name.endswith(".ts"):
                        info = entry.stat()
                        found.append((info.st_mtime_ns, entry.name, info.st_size))
                except OSError:
                    continue
        found.sort()
        self._index = OrderedDict((name, size) for _, name, size in found)
        self._total = sum(self._index.values())

    def filename(self, key) -> str:
        digest = hashlib.sha1(str(key).encode("utf-8")).hexdigest()
        return digest + ".ts"

    def get(self, filename: str) -> bytes | None:
        p = self.dir / filename
        try:
            data = p.read_bytes()
        except FileNotFoundError:
            with self._lock:
                # Borrado desde fuera: deja de contar su tamaño.
                if filename in self._index and not p.exists():
                    self._total -= self._index.pop(filename)
            return None
        except OSError:
            return None
        with self._lock:
            if filename in self._index:
                self._index.move_to_end(filename)
        try:
            os.utime(p, None)  # conserva el orden LRU entre reinicios
        except OSError:
            pass
        return data

    def put(self, filename: str, data: bytes) -> None:
        """Guarda el segmento. Un fallo de disco se registra, no se propaga:
        el segmento ya está en memoria y se puede servir igualmente."""
        # Nombre propio por hilo: dos put del mismo segmento no se pisan.
        tmp = self.dir / f"{filename}.{threading.get_ident()}.tmp"
        try:
            tmp.write_bytes(data)
            with self._lock:
                os.replace(tmp, self.dir / filename)
                self._total += len(data) - self._index.pop(filename, 0)
                self._index[filename] = len(data)
                self._evict()
        except OSError as e:
            print(f"[segcache] no se pudo guardar {filename}: {e}", flush=True)
            try:
                os.remove(tmp)
            except OSError:
                pass

    def _evict(self) -> None:
        """Borra los menos usados hasta caber en el límite. Requiere ``_lock``."""
        while self._total > self.max_bytes and self._index:
            name, size = self._index.popitem(last=False)
            self._total -= size
            try:
                os.remove(self.dir / name)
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
        # Pool propio: el de asyncio.to_thread lo ocupan las llamadas lentas al
        # proveedor y dejarían esperando al vídeo.
        self._io = ThreadPoolExecutor(max_workers=_DISK_WORKERS, thread_name_prefix="xst-disk")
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

    # -- caché de disco (fuera del event loop) ----------------------------- #
    async def _disk_get(self, key: tuple) -> bytes | None:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self._io, self._disk.get, self._disk.filename(key))

    async def _disk_put(self, key: tuple, data: bytes) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(self._io, self._disk.put, self._disk.filename(key), data)

    def _key(self, session: dict, index: int, mode: str = _ENCODER_VERSION) -> tuple:
        # El rango evita servir otro trozo si cambia el reparto en segmentos.
        sg = session["segments"][index]
        return (
            session["sessionId"],
            session.get("mediaCode"),
            index,
            mode,
            sg["offset"],
            sg["size"],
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

        return await self._single_flight(key, session, segs[index], priority, transcode=True)

    async def _single_flight(self, key, session, sg, priority, transcode: bool = True) -> bytes:
        async with self._inflight_lock:
            fut = self._inflight.get(key)
            if fut is None:
                fut = asyncio.ensure_future(self._load(key, session, sg, priority, transcode))
                self._inflight[key] = fut
            else:
                metrics.miss()
        try:
            return await fut
        finally:
            async with self._inflight_lock:
                if self._inflight.get(key) is fut:
                    self._inflight.pop(key, None)

    async def _load(self, key, session, sg, priority, transcode: bool) -> bytes:
        # El disco se consulta dentro del single-flight: si se hiciera antes, una
        # petición que falla en disco justo cuando otra termina repetiría el trabajo.
        data = await self._disk_get(key)
        if data is not None:
            metrics.hit()
            self._ram_put(key, data)
            return data
        metrics.miss()
        if transcode:
            return await self._fetch_transcode(key, session, sg, priority)
        return await self._fetch_raw(key, session, sg)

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
                        session["mediaUrl"], session.get("headers"), start, end,
                        backups=session.get("backups") or (),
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
        await self._disk_put(key, data)
        return data

    async def _fetch_transcode(self, key, session, sg, priority) -> bytes:
        data = await self.raw_segment(session, key[2], priority=priority)
        start_sec = sg["start_ms"] / 1000.0
        executor = self._hi if priority == "hi" else self._lo
        loop = asyncio.get_running_loop()
        with metrics.timed("vod.first.encode" if key[2] == 0 else "vod.encode"):
            out = await loop.run_in_executor(executor, _transcode_segment_bytes, data, start_sec)
        self._ram_put(key, out)
        await self._disk_put(key, out)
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
        self._io.shutdown(wait=False, cancel_futures=True)
