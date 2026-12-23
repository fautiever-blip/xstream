"""Métricas ligeras en memoria: contadores, gauges y percentiles de latencia.

No usa dependencias externas; todo queda protegido por un lock. Los percentiles
se calculan sobre un anillo por métrica (muestras más recientes).
"""
from __future__ import annotations

import threading
from collections import defaultdict, deque


class Metrics:
    def __init__(self, maxlen: int = 2000) -> None:
        self._lock = threading.Lock()
        self._maxlen = maxlen
        self._latency: dict[str, deque[float]] = defaultdict(
            lambda: deque(maxlen=maxlen)
        )
        self._counters: dict[str, int] = defaultdict(int)
        self._gauges: dict[str, float] = {}

    # -- escritura --------------------------------------------------------- #
    def record_latency(self, name: str, ms: float) -> None:
        with self._lock:
            self._latency[name].append(float(ms))

    def incr(self, name: str, n: int = 1) -> None:
        with self._lock:
            self._counters[name] += n

    def gauge(self, name: str, value: float) -> None:
        with self._lock:
            self._gauges[name] = float(value)

    def hit(self) -> None:
        self.incr("segment.hits")

    def miss(self) -> None:
        self.incr("segment.misses")

    # -- lectura ----------------------------------------------------------- #
    def _percentile(self, name: str, p: float) -> float | None:
        data = list(self._latency.get(name, []))
        if not data:
            return None
        data.sort()
        idx = int(len(data) * p)
        return round(data[min(idx, len(data) - 1)], 1)

    def snapshot(self) -> dict:
        with self._lock:
            counters = dict(self._counters)
            gauges = dict(self._gauges)
            names = list(self._latency.keys())
        latency: dict[str, dict] = {}
        for n in names:
            latency[n] = {
                "p50": self._percentile(n, 0.50),
                "p95": self._percentile(n, 0.95),
                "samples": len(self._latency[n]),
            }
        hits = counters.get("segment.hits", 0)
        misses = counters.get("segment.misses", 0)
        total = hits + misses
        hit_ratio = round(hits / total, 4) if total else None
        return {
            "counters": counters,
            "gauges": gauges,
            "latency": latency,
            "hitRatio": hit_ratio,
        }


metrics = Metrics()
