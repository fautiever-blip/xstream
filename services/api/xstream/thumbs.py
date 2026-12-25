"""Miniaturas JPEG del arte del catálogo para las pantallas de TV y la web.

Nadie espera por una miniatura. ``Thumbs.url`` devuelve su dirección solo si el archivo ya
existe; si falta, devuelve el arte original y la encarga a un único hilo de fondo. La ruta
pública solo lee del disco: no descarga nada ni acepta direcciones o medidas del cliente.

``python -m xstream.thumbs`` deja hechas las novedades después de cada refresco del catálogo.
"""
import argparse
import io
import logging
import os
import queue
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from PIL import Image, ImageOps

log = logging.getLogger("xstream.thumbs")
router = APIRouter()

PREFIX = "/api/v1/img/"
# Forma parte de la dirección. Súbela si cambian los tamaños o la calidad: las copias
# guardadas en Cloudflare y en los televisores no caducan.
VERSION = 1
# Cada medida cubre varias tarjetas; el cliente recorta el sobrante.
SIZES = {
    "218": (218, 308),    # carátulas de 177x249 a 204x306
    "436": (436, 616),    # las mismas en la web, en móviles y pantallas de alta densidad
    "336": (336, 189),    # 324x183
    "672": (672, 378),    # 504x225 y 672x378
    "840": (840, 474),    # ficha de 768x432 y portada de 840x474
    "1280": (1280, 720),  # vista previa de 1188x612
}
TALL, WIDE = ("218", "436"), ("336", "672", "840", "1280")
HOSTS = frozenset({
    "cftpbe.39114gi1.com",
    "rsoinrbinevu.sk2udp5ku.com",
    "rzpncf.jhgc9hga.xyz",
    os.getenv("XSTREAM_IMAGE_CDN_HOST", "cftpbe.39114gi1.com").lower(),
})
QUALITY = 82
MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_DISK = 2 * 1024 ** 3
RETRY_SECONDS = 6 * 3600
MAX_STREAK = 40
BACKDROP = (0x19, 0x19, 0x1E)
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
ART_PATH = re.compile(rf"/public/images/({UUID.pattern})(?:\.(?:jpe?g|png|webp))?", re.I)


def pick(w, h):
    """Medida guardada que cubre una tarjeta de ``w`` x ``h``, o ``None`` si no hay ninguna."""
    if h > w:
        names = TALL
    elif 1.5 <= w / h <= 2.4:
        names = WIDE
    else:
        return None
    return next((n for n in names if SIZES[n][0] >= w and SIZES[n][1] >= h), None)


def picture_id(url):
    """Identificador del arte del catálogo, o ``None`` si la dirección no es del CDN conocido."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in HOSTS:
        return None
    match = ART_PATH.fullmatch(parsed.path)
    return match[1].lower() if match else None


def shrink(image, box):
    """Recorta al centro y reduce. Nunca amplía un arte menor que la medida pedida."""
    scale = min(1, image.width / box[0], image.height / box[1])
    size = (max(1, round(box[0] * scale)), max(1, round(box[1] * scale)))
    return ImageOps.fit(image, size, Image.Resampling.LANCZOS)


def decode(data):
    with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
        if image.width * image.height > MAX_PIXELS:
            raise ValueError("arte demasiado grande")
        if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
            layer = image.convert("RGBA")
            flat = Image.new("RGB", layer.size, BACKDROP)
            flat.paste(layer, mask=layer.getchannel("A"))
            return flat
        return image.convert("RGB")


class Thumbs:
    def __init__(self, root, origin="", max_disk=MAX_DISK, transport=None):
        self.root, self.origin, self.max_disk = Path(root) / str(VERSION), origin.rstrip("/"), max_disk
        self.http = httpx.Client(trust_env=False, follow_redirects=False, transport=transport,
                                 timeout=httpx.Timeout(15, connect=4))
        self.jobs = queue.Queue(maxsize=256)
        self.lock = threading.Lock()
        self.pending, self.failed = set(), {}
        self.thread, self.closed, self.made = None, False, 0

    def path(self, size, key):
        return self.root / size / key[:2] / f"{key}.jpg"

    def url(self, src, w, h):
        """Dirección de la miniatura si está hecha. Si no, el original, y la encarga."""
        size, key = pick(w, h), picture_id(src)
        # Los clientes ya instalados solo recortan imágenes con dirección https completa.
        if not size or not key or not self.origin.startswith("https://"):
            return src
        if self.path(size, key).is_file():
            return f"{self.origin}{PREFIX}{VERSION}/{size}/{key}.jpg"
        self.ask(key, src, TALL if size in TALL else WIDE)
        return src

    # -- creación --------------------------------------------------------- #
    def ask(self, key, src, sizes):
        job = (key, sizes)
        with self.lock:
            if self.closed or job in self.pending or self.failed.get(job, 0) > time.monotonic():
                return
            try:
                self.jobs.put_nowait((job, src))
            except queue.Full:
                return
            self.pending.add(job)
            if self.thread is None:
                self.thread = threading.Thread(target=self._work, name="thumbs", daemon=True)
                self.thread.start()

    def _work(self):
        if hasattr(os, "setpriority"):  # En Linux la prioridad es por hilo: el vídeo va primero.
            try:
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 15)
            except OSError:
                pass
        while True:
            entry = self.jobs.get()
            if entry is None or self.closed:
                return
            job, src = entry
            try:
                self.make(job[0], src, job[1])
                self.made += 1
                if self.made % 200 == 0:
                    self.trim()
            except Exception as exc:  # El original sigue a la vista: solo se anota.
                log.warning("miniatura %s: %s", job[0], type(exc).__name__)
                with self.lock:
                    if len(self.failed) > 5000:
                        self.failed.clear()
                    self.failed[job] = time.monotonic() + RETRY_SECONDS
            finally:
                with self.lock:
                    self.pending.discard(job)

    def make(self, key, src, sizes):
        """Descarga una vez el arte y guarda las medidas que falten. Devuelve cuántas hizo."""
        missing = [n for n in sizes if not self.path(n, key).is_file()]
        if not missing:
            return 0
        image = decode(self._download(src))
        for name in missing:
            self._save(shrink(image, SIZES[name]), self.path(name, key))
        return len(missing)

    def _download(self, src):
        if picture_id(src) is None:
            raise ValueError("origen no permitido")
        data = bytearray()
        with self.http.stream("GET", src) as response:
            if response.status_code != 200:
                raise ValueError(f"respuesta {response.status_code}")
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) > MAX_BYTES:
                    raise ValueError("descarga demasiado grande")
        return bytes(data)

    @staticmethod
    def _save(image, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False)
        try:
            with handle:
                # JPEG de base: es el formato que decodifican todos los Roku.
                image.save(handle, "JPEG", quality=QUALITY, optimize=True)
            os.replace(handle.name, path)
        except BaseException:
            Path(handle.name).unlink(missing_ok=True)
            raise

    # -- mantenimiento ---------------------------------------------------- #
    def touch(self, key, sizes):
        for name in sizes:
            try:
                os.utime(self.path(name, key))
            except OSError:
                pass

    def trim(self):
        """Borra las más antiguas hasta dejar libre un 10 % cuando se supera el límite."""
        files, total, old = [], 0, time.time() - 3600
        for path in self.root.rglob("*"):
            try:
                info = path.stat()
                if path.suffix == ".tmp" and info.st_mtime < old:
                    path.unlink()  # Resto de un proceso interrumpido.
                elif path.suffix == ".jpg":
                    files.append((info.st_mtime, info.st_size, path))
                    total += info.st_size
            except OSError:
                continue
        if total > self.max_disk:
            for _, size, path in sorted(files, key=lambda f: f[0]):
                if total <= self.max_disk * 0.9:
                    break
                path.unlink(missing_ok=True)
                total -= size
        return total

    def close(self):
        with self.lock:
            self.closed = True
        if self.thread:
            try:
                self.jobs.put_nowait(None)
            except queue.Full:
                pass
            self.thread.join(timeout=2)
        self.http.close()


def open_thumbs(state_db):
    root = os.getenv("XSTREAM_THUMBS_DIR") or Path(state_db).resolve().parent / "thumbs"
    limit = int(os.getenv("XSTREAM_THUMBS_MAX_MB", "0")) * 1024 ** 2
    return Thumbs(root, os.getenv("XSTREAM_PWA_ORIGIN", "https://ogcorps.com"), limit or MAX_DISK)


@router.api_route(PREFIX + "{version}/{size}/{name}.jpg", methods=["GET", "HEAD"], include_in_schema=False)
def thumbnail(version: str, size: str, name: str, request: Request):
    if version == str(VERSION) and size in SIZES and UUID.fullmatch(name):
        path = request.app.state.thumbs.path(size, name)
        if path.is_file():
            return FileResponse(path, media_type="image/jpeg",
                                headers={"Cache-Control": "public, max-age=31536000, immutable"})
    raise HTTPException(404, "Imagen no disponible", headers={"Cache-Control": "no-store"})


# -- preparación tras el refresco del catálogo ------------------------------ #
def wanted(catalog, full, cards):
    """Arte por preparar, primero el que se ve al abrir la app: ``(clave, dirección, medidas)``."""
    from .tv import art

    seen = set()

    def jobs(items, wide):
        for item in items:
            for source, sizes in ((art(item), TALL), (art(item, True) if wide else "", WIDE)):
                key = picture_id(source)
                if key and (key, sizes) not in seen:
                    seen.add((key, sizes))
                    yield key, source, sizes

    for kind, sort, genre in (("all", "recent", None), ("movie", "recent", None), ("teleplay", "recent", None),
                              ("all", "recent", "Animation"), ("all", "recent", "Family"), ("all", "score", None)):
        yield from jobs(catalog.search("", kind, sort, 36, 0, genre, None, frozenset())[0], True)
    for offset in range(0, max(full, cards), 500):
        items = catalog.search("", "all", "recent", 500, offset, None, None, frozenset())[0]
        cut = max(0, full - offset)
        yield from jobs(items[:cut], True)
        yield from jobs(items[cut:max(0, cards - offset)], False)


def prepare(thumbs, catalog, full=1500, cards=6000, workers=2):
    done = dict(made=0, ready=0, failed=0, skipped=0)
    streak = 0

    def run(job):
        nonlocal streak
        key, source, sizes = job
        if streak >= MAX_STREAK:  # El CDN no responde: mañana se vuelve a intentar.
            return "skipped"
        try:
            count = thumbs.make(key, source, sizes)
            if not count:
                thumbs.touch(key, sizes)  # Siguen en uso: que no las borre ``trim``.
            streak = 0
            return "made" if count else "ready"
        except Exception as exc:
            log.warning("miniatura %s: %s", key, type(exc).__name__)
            streak += 1
            return "failed"

    with ThreadPoolExecutor(workers) as pool:
        for result in pool.map(run, list(wanted(catalog, full, cards))):
            done[result] += 1
    done["mb"] = round(thumbs.trim() / 1024 ** 2)
    return done


def main():
    from .catalog import Catalog
    from .config import CATALOG_DB

    parser = argparse.ArgumentParser(description="Prepara las miniaturas de las novedades del catálogo.")
    parser.add_argument("--full", type=int, default=1500, help="Títulos recientes con todas las medidas")
    parser.add_argument("--cards", type=int, default=6000, help="Títulos recientes con carátula")
    parser.add_argument("--workers", type=int, default=2, choices=range(1, 5))
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.ERROR)
    catalog = Catalog(CATALOG_DB)
    thumbs = open_thumbs(os.getenv("XSTREAM_STATE_DB", "data/admin.sqlite"))
    try:
        print("[thumbs]", prepare(thumbs, catalog, args.full, args.cards, args.workers), flush=True)
    finally:
        thumbs.close()
        catalog.close()


if __name__ == "__main__":
    main()
