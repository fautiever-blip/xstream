"""Qué canales no tienen señal en el proveedor.

Lo cuentan dos fuentes: cada canal que alguien abre y un repaso lento de la guía entera. Un canal
se da por apagado con dos respuestas separadas, y vuelve con la primera imagen.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from pathlib import Path

from . import config

CONFIRM = 60  # Segundos entre la primera respuesta «no existe» y la que lo confirma.


class Health:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._silent: dict[str, list[int]] = {}  # código: [primera vez, última vez]
        self.checked = 0
        self.round_ended = None

    def load(self) -> None:
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
            with self._lock:
                self._silent = {str(code): [int(first), int(last)] for code, (first, last) in saved.items()}
        except (OSError, ValueError, TypeError, AttributeError):
            pass  # Sin archivo, o dañado: el repaso lo rehace.

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._silent), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError as e:
            print(f"[live] no se pudo guardar el repaso: {e}", flush=True)

    def seen(self, code: str, alive: bool) -> None:
        now = int(time.time())
        with self._lock:
            if alive:
                if self._silent.pop(code, None) is None:
                    return
            else:
                self._silent.setdefault(code, [now, now])[1] = now
            self._save()

    def _is_off(self, times) -> bool:
        return times is not None and times[1] - times[0] >= CONFIRM

    def is_off(self, code: str) -> bool:
        with self._lock:
            return self._is_off(self._silent.get(code))

    def report(self) -> dict:
        with self._lock:
            return {"off": {code: times[0] for code, times in self._silent.items() if self._is_off(times)},
                    "checked": self.checked, "round_ended": self.round_ended}

    def _next_silent(self, known) -> str | None:
        """El que espera confirmación o, si no hay, el apagado que lleva más tiempo sin mirarse."""
        now = time.time()
        with self._lock:
            for code in [c for c in self._silent if c not in known]:
                del self._silent[code]  # Ya no está en la guía.
            waiting = [(self._is_off(times), times[1], code) for code, times in self._silent.items()
                       if now - times[1] >= CONFIRM]
        return min(waiting)[2] if waiting else None

    def patrol(self, codes, check, no_signal, every: float | None = None) -> threading.Event:
        """Repasa ``codes()`` sin parar, un canal cada ``every`` segundos, hasta que se active el evento.

        ``check(código)`` abre el canal y lanza ``no_signal`` si no existe. Uno de cada tres turnos es
        para los apagados: así vuelven a la guía en minutos y no en una vuelta entera."""
        every = config.LIVE_CHECK_EVERY if every is None else every
        stop = threading.Event()

        def run():
            turn, position, broken, recent = 0, 0, 0, deque(maxlen=30)
            while not stop.wait(every):
                known = codes()
                if not known:
                    continue
                turn += 1
                code = self._next_silent(set(known)) if turn % 3 == 0 else None
                suspect = code is not None
                if not suspect:
                    if position >= len(known):
                        position, self.round_ended = 0, int(time.time())
                    code = known[position]
                    position += 1
                try:
                    check(code)
                    alive = True
                except no_signal:
                    alive = False
                except Exception:  # noqa: BLE001 - falla el proveedor, no el canal
                    broken += 1
                    if broken >= 3 and stop.wait(300):  # Con problemas no se le insiste.
                        return
                    continue
                broken = 0
                self.checked += 1
                if not suspect and not self.is_off(code):
                    recent.append(alive)
                # Si de pronto caen casi todos, el problema es otro: no se vacía la guía por eso.
                if alive or recent.count(False) <= len(recent) / 2 or len(recent) < 10:
                    self.seen(code, alive)

        if every > 0:
            threading.Thread(target=run, name="xst-live-watch", daemon=True).start()
        return stop


health = Health(config.PRIVATE_DIR / "live_off.json")
