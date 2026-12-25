"""Respuestas JSON del catálogo que se montan y comprimen una sola vez."""
import gzip

from fastapi import Response
from starlette.concurrency import run_in_threadpool


def pack(body: bytes, level=3) -> bytes:
    return gzip.compress(body, level, mtime=0)


async def build(cat, make, *args):
    """Con el catálogo optimizado, montar una página cuesta menos que cambiar de hilo.
    Sin optimizar puede tardar segundos, y entonces no debe parar al resto del servicio."""
    return make(*args) if cat.fast else await run_in_threadpool(make, *args)


def packed_json(request, packed: bytes, headers=None) -> Response:
    """Envía los bytes tal cual o, si el cliente no admite gzip, descomprimidos."""
    if "gzip" in request.headers.get("accept-encoding", ""):
        headers = {**(headers or {}), "Content-Encoding": "gzip", "Vary": "Accept-Encoding"}
        return Response(packed, media_type="application/json", headers=headers)
    return Response(gzip.decompress(packed), media_type="application/json", headers=headers)
