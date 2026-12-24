"""Métricas ligeras en memoria: contadores, gauges y percentiles de latencia.

No usa dependencias externas; todo queda protegido por un lock. Los percentiles
se calculan sobre un anillo por métrica (muestras más recientes).
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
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
    @contextmanager
    def timed(self, name: str):
        start = time.monotonic()
        try:
            yield
        finally:
            self.record_latency(name, (time.monotonic() - start) * 1000)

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
    @staticmethod
    def _percentile(data: list[float], p: float) -> float | None:
        if not data:
            return None
        idx = int(len(data) * p)
        return round(data[min(idx, len(data) - 1)], 1)

    def snapshot(self) -> dict:
        with self._lock:
            counters = dict(self._counters)
            gauges = dict(self._gauges)
            samples = {key: list(values) for key, values in self._latency.items()}
        latency: dict[str, dict] = {}
        for n, values in samples.items():
            values.sort()
            latency[n] = {
                "p50": self._percentile(values, 0.50),
                "p95": self._percentile(values, 0.95),
                "samples": len(values),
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
