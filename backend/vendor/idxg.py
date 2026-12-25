"""Parseo del índice binario ``.idxg`` de PortalCore (adaptado de xuper_engine).

El índice ``.idxg`` describe el MPEG-TS completo: nombre de archivo, tamaño y
duración totales, y una tabla de registros de 12 bytes ``(tiempo_ms, offset)``
a partir de la que se derivan los segmentos ``{offset, size, start_ms, dur_ms}``.
"""
from __future__ import annotations

import struct


def parse_idxg(data: bytes) -> dict:
    if len(data) < 0x62 or data[4:8] != b"idxg":
        raise ValueError("not an idxg payload")
    total_len = struct.unpack_from(">I", data, 0)[0]
    # filename empieza en 0x0c
    z = data.index(b"\x00", 0x0C)
    fname = data[0x0C:z].decode("latin1", "replace").lstrip("#")
    # tras el NUL del filename: u32 zero, total_size u32, total_duration u32
    total_size = struct.unpack_from(">I", data, z + 4)[0]
    total_duration = struct.unpack_from(">I", data, z + 8)[0]
    rec_off = 0x62
    n = (len(data) - rec_off) // 12
    records = []
    for i in range(n):
        t, off = struct.unpack_from(">IQ", data, rec_off + i * 12)
        records.append((t, off))
    return {
        "filename": fname,
        "total_size": total_size,
        "total_duration_ms": total_duration,
        "records": records,
        "idxg_len": len(data),
        "total_len_field": total_len,
    }


# Un segmento de pocos fotogramas suele traer vacía alguna pista de audio (sus
# paquetes van en el vecino), y ffmpeg falla al convertirlo o al separar esa pista.
MIN_SEGMENT_MS = 1000


def _join(first: dict, last: dict) -> dict:
    return {
        "offset": first["offset"],
        "size": last["offset"] + last["size"] - first["offset"],
        "start_ms": first["start_ms"],
        "dur_ms": last["start_ms"] + last["dur_ms"] - first["start_ms"],
    }


def merge_short(segs: list[dict], min_ms: int = MIN_SEGMENT_MS) -> list[dict]:
    """Une cada segmento más corto que ``min_ms`` con el siguiente, o con el
    anterior si es el último. Son rangos seguidos del mismo TS."""
    out: list[dict] = []
    for sg in segs:
        if out and out[-1]["dur_ms"] < min_ms:
            out[-1] = _join(out[-1], sg)
        else:
            out.append(sg)
    if len(out) > 1 and out[-1]["dur_ms"] < min_ms:
        last = out.pop()
        out[-1] = _join(out[-1], last)
    return out


def segments_from_idxg(idx: dict) -> list[dict]:
    recs = idx["records"]
    total_size = idx["total_size"]
    total_dur = idx["total_duration_ms"]
    segs: list[dict] = []
    prev_off = 0
    prev_t = 0
    for t, off in recs:
        size = off - prev_off
        dur = t - prev_t
        if size > 0 and dur > 0:
            segs.append(
                {"offset": prev_off, "size": size, "start_ms": prev_t, "dur_ms": dur}
            )
        prev_off = off
        prev_t = t
    if total_size > prev_off:
        segs.append(
            {
                "offset": prev_off,
                "size": total_size - prev_off,
                "start_ms": prev_t,
                "dur_ms": max(total_dur - prev_t, 0),
            }
        )
    segs = merge_short(segs)
    if segs:
        # Solo queda corto si el vídeo entero lo es.
        segs[-1]["dur_ms"] = max(segs[-1]["dur_ms"], MIN_SEGMENT_MS)
    return segs
