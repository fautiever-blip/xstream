"""Configuración central del backend Xuper (FastAPI).

Toda ruta, límite y parámetro de concurrencia es configurable por variable de
entorno (prefijo ``XSTREAM_``). Los valores por defecto apuntan a un despliegue
local en Windows con el backend viejo en ``D:\\SPORT XZZ\\xuper_api`` como
referencia de solo lectura.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

# --------------------------------------------------------------------------- #
# Rutas base
# --------------------------------------------------------------------------- #
BACKEND_DIR = Path(__file__).resolve().parent.parent          # backend/
APP_DIR = BACKEND_DIR / "app"

HOST = os.environ.get("XSTREAM_HOST", "127.0.0.1")
# 8080 estaba ocupado por Apache (EDB PEM) en esta máquina; usamos 8081 por
# defecto. Se puede sobrescribir con XSTREAM_PORT.
PORT = int(os.environ.get("XSTREAM_PORT", "8081"))

# Directorio de datos (catalog.db, sesiones, segcache, privado).
DATA_DIR = Path(os.environ.get("XSTREAM_DATA_DIR", str(BACKEND_DIR / "data")))
PRIVATE_DIR = Path(os.environ.get("XSTREAM_PRIVATE_DIR", str(DATA_DIR / "private")))
SESSION_DIR = Path(os.environ.get("XSTREAM_SESSION_DIR", str(DATA_DIR / "sessions")))
SEGCACHE_DIR = Path(os.environ.get("XSTREAM_SEGCACHE_DIR", str(DATA_DIR / "segcache")))

# Frontend estático (build de la PWA). Si existe, se sirve en "/".
STATIC_DIR = Path(os.environ.get("XSTREAM_STATIC_DIR", str(DATA_DIR / "static")))

# Catálogo construido (salida de scripts/build_catalog.py).
CATALOG_DB = Path(os.environ.get("XSTREAM_CATALOG_DB", str(DATA_DIR / "catalog.db")))
LIVE_JSON = Path(os.environ.get("XSTREAM_LIVE_JSON", str(DATA_DIR / "live_channels.json")))

# --------------------------------------------------------------------------- #
# Fuentes de solo lectura (backend viejo / referencia)
# --------------------------------------------------------------------------- #
SOURCE_DB = Path(
    os.environ.get(
        "XSTREAM_SOURCE_DB", r"D:\SPORT XZZ\xuper_api\catalogo_completo.db"
    )
)
CATALOGO_XTV = Path(
    os.environ.get(
        "XSTREAM_CATALOGO_XTV", r"D:\SPORT XZZ\catalogo_xtv\catalogo_xtv.json"
    )
)
# Directorio del backend viejo (para el adaptador 1080p emulador y xuper_engine).
OLD_BACKEND_DIR = Path(
    os.environ.get("XSTREAM_OLD_BACKEND", r"D:\SPORT XZZ\xuper_api")
)

# --------------------------------------------------------------------------- #
# Secretos (nunca en el repo)
# --------------------------------------------------------------------------- #
VIP_SESSION = Path(
    os.environ.get("XSTREAM_VIP_SESSION", str(PRIVATE_DIR / "vip_session.json"))
)
SEEDS_CACHE = Path(
    os.environ.get("XSTREAM_SEEDS_CACHE", str(PRIVATE_DIR / "seeds_cache.json"))
)

# --------------------------------------------------------------------------- #
# Concurrencia
# --------------------------------------------------------------------------- #
# Semáforo que acota las resoluciones simultáneas contra PortalCore.
RESOLVE_CONCURRENCY = int(os.environ.get("XSTREAM_RESOLVE_CONCURRENCY", "4"))
# Número de semillas anónimas a intentar por resolución (rotación).
ANON_SEED_ATTEMPTS = int(os.environ.get("XSTREAM_ANON_SEED_ATTEMPTS", "5"))
# Si falla el 720p anónimo, ¿permitir caer a la cuenta VIP? (por defecto NO).
ALLOW_VIP_FALLBACK = os.environ.get("XSTREAM_ALLOW_VIP_FALLBACK", "0") == "1"
# Ejecutor de transcodificación: prioridad alta (petición del reproductor).
TRANSCODE_WORKERS = int(os.environ.get("XSTREAM_TRANSCODE_WORKERS", "2"))
# Prioridad baja (prewarm/prefetch).
PREFETCH_WORKERS = int(os.environ.get("XSTREAM_PREFETCH_WORKERS", "1"))
# Segmentos a generar en prewarm al resolver una sesión.
PREWARM_SEGMENTS = int(os.environ.get("XSTREAM_PREWARM_SEGMENTS", "3"))
# Segmentos a prefetchear por delante cuando el reproductor pide el segmento n.
PREFETCH_AHEAD = int(os.environ.get("XSTREAM_PREFETCH_AHEAD", "2"))

# --------------------------------------------------------------------------- #
# Caché de segmentos H.264
# --------------------------------------------------------------------------- #
# Segmentos en RAM (LRU). Un segmento ~ unos cientos de KB típicamente.
RAM_SEG_CACHE_MAX = int(os.environ.get("XSTREAM_RAM_SEG_CACHE", "128"))
# Segmentos de TV en vivo en RAM (LRU) para arranque instantáneo.
LIVE_RAM_SEG_CACHE_MAX = int(os.environ.get("XSTREAM_LIVE_RAM_SEG_CACHE", "64"))
LIVE_PREFETCH_SEGMENTS = int(os.environ.get("XSTREAM_LIVE_PREFETCH_SEGMENTS", "3"))
LIVE_SEG_CACHE_TTL = float(os.environ.get("XSTREAM_LIVE_SEG_CACHE_TTL", "25"))
# Segundos entre canal y canal del repaso que busca los que no tienen señal (0 lo apaga).
# Con 3 s, la guía entera se recorre en poco más de una hora con una petición suelta cada vez.
LIVE_CHECK_EVERY = float(os.environ.get("XSTREAM_LIVE_CHECK_EVERY", "3"))
# Tamaño máximo del caché en disco (bytes).
SEGCACHE_MAX_BYTES = int(
    os.environ.get("XSTREAM_SEGCACHE_MAX_BYTES", str(2 * 1024**3))
)

# --------------------------------------------------------------------------- #
# Sesiones
# --------------------------------------------------------------------------- #
SESSION_MAX = int(os.environ.get("XSTREAM_SESSION_MAX", "200"))
# Margen mínimo de vigencia para reutilizar una sesión sin re-probar el CDN.
SESSION_REUSE_MARGIN = int(os.environ.get("XSTREAM_SESSION_REUSE_MARGIN", "45"))
# A partir de esta edad (s) se re-prueba el primer byte del CDN antes de reutilizar.
SESSION_PROBE_AGE = int(os.environ.get("XSTREAM_SESSION_PROBE_AGE", "300"))
# Edad máxima (s) de una sesión de directo antes de re-resolver (señal fresca).
# El edge de live invalida licencias antes de su `expired`; re-resolver es barato (~1 s).
LIVE_RESOLVE_MAX_AGE = int(os.environ.get("XSTREAM_LIVE_RESOLVE_MAX_AGE", "480"))

# --------------------------------------------------------------------------- #
# ffmpeg / transcoder
# --------------------------------------------------------------------------- #
FFMPEG = os.environ.get("XSTREAM_FFMPEG", "") or (
    shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe"
)
# Versión del "pipeline" de transcodificación: parte de la clave del caché de
# segmentos. Súbela cuando cambies los parámetros de ffmpeg para invalidar el
# caché en disco/RAM.
ENCODER_VERSION = os.environ.get("XSTREAM_ENCODER_VERSION", "h264-main-v2")
# Tamaño típico de segmento (bytes) usado para presupuestar el caché en disco.
SEGMENT_AVG_BYTES = int(os.environ.get("XSTREAM_SEGMENT_AVG_BYTES", "450_000"))

# --------------------------------------------------------------------------- #
# HTTP / caché
# --------------------------------------------------------------------------- #
# Orígenes CORS permitidos (coma). "*" para desarrollo local.
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get("XSTREAM_CORS_ORIGINS", "*").split(",")
    if o.strip()
]
# Umbral mínimo (bytes) para comprimir una respuesta JSON.
COMPRESS_MIN_SIZE = int(os.environ.get("XSTREAM_COMPRESS_MIN_SIZE", "1024"))
# TTL de las rutas públicas cacheables (segundos).
CATALOG_CACHE_MAX_AGE = int(os.environ.get("XSTREAM_CATALOG_CACHE_MAX_AGE", "300"))
# Sondas cacheadas de /api/status (segundos).
STATUS_PROBE_TTL = float(os.environ.get("XSTREAM_STATUS_PROBE_TTL", "5"))


def ensure_dirs() -> None:
    """Crea los directorios de datos que el backend necesita."""
    for d in (DATA_DIR, PRIVATE_DIR, SESSION_DIR, SEGCACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)
