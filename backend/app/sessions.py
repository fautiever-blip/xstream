"""Almacén de sesiones: un archivo por sesión + índice en memoria con LRU.

- Escritura atómica (``tmp`` + ``os.replace``), fuera del lock del índice.
- Índice en memoria con tope ``SESSION_MAX`` (evicción LRU; el archivo se borra).
- ``get`` recarga perezosamente del disco si una sesión fue desalojada de RAM.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path


class SessionStore:
    def __init__(self, directory: Path | str, max_sessions: int = 200, ttl: int = 86400):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.max_sessions = max_sessions
        self.ttl = ttl
        self._mem: OrderedDict[str, dict] = OrderedDict()
        self._lock = threading.RLock()
        self._load_existing()

    # -- infra ------------------------------------------------------------ #
    def _path(self, session_id: str) -> Path:
        return self.dir / f"{session_id}.json"

    def _load_existing(self) -> None:
        files = sorted(self.dir.glob("*.json"))
        if len(files) > self.max_sessions:
            files = files[: self.max_sessions]
        for f in files:
            try:
                with open(f, encoding="utf-8") as fh:
                    s = json.load(fh)
                if isinstance(s, dict) and s.get("sessionId"):
                    self._mem[s["sessionId"]] = s
            except Exception:
                continue

    def _load_from_file(self, session_id: str) -> dict | None:
        p = self._path(session_id)
        if not p.exists():
            return None
        try:
            with open(p, encoding="utf-8") as f:
                s = json.load(f)
            if isinstance(s, dict) and s.get("sessionId"):
                self._mem[session_id] = s
                self._enforce_max()
                return s
        except Exception:
            return None
        return None

    def _write_file(self, session_id: str, session: dict) -> None:
        tmp = self.dir / f"{session_id}.json.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(session, f, ensure_ascii=False)
        os.replace(tmp, self._path(session_id))

    def _enforce_max(self) -> None:
        while len(self._mem) > self.max_sessions:
            _, evicted = self._mem.popitem(last=False)
            try:
                os.remove(self._path(evicted.get("sessionId", "")))
            except OSError:
                pass

    # -- API -------------------------------------------------------------- #
    def get(self, session_id: str) -> dict | None:
        with self._lock:
            s = self._mem.get(session_id)
            if s is None:
                s = self._load_from_file(session_id)
            if s is not None:
                self._mem.move_to_end(session_id)
            return s

    def put(self, session: dict) -> None:
        session_id = session["sessionId"]
        # escritura atómica fuera del lock
        self._write_file(session_id, session)
        with self._lock:
            self._mem[session_id] = session
            self._mem.move_to_end(session_id)
            self._enforce_max()

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._mem.pop(session_id, None)
        try:
            os.remove(self._path(session_id))
        except OSError:
            pass

    def all(self) -> list[dict]:
        with self._lock:
            return list(self._mem.values())

    def cleanup(self) -> int:
        """Elimina sesiones caducadas (memoria + archivo). Devuelve cuántas."""
        now = time.time()
        expired: list[str] = []
        with self._lock:
            for sid, s in self._mem.items():
                exp = s.get("expiresAt")
                if exp and exp < now:
                    expired.append(sid)
            for sid in expired:
                self._mem.pop(sid, None)
        for sid in expired:
            try:
                os.remove(self._path(sid))
            except OSError:
                pass
        return len(expired)
