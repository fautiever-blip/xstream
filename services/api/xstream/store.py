import hashlib
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id INTEGER PRIMARY KEY REFERENCES users(id), plan TEXT NOT NULL,
    expires_on TEXT, enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
    name TEXT NOT NULL, platform TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE,
    enabled INTEGER NOT NULL DEFAULT 1, last_seen INTEGER
);
CREATE TABLE IF NOT EXISTS catalog_overrides (
    content_id TEXT PRIMARY KEY, featured INTEGER NOT NULL, hidden INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, device_id INTEGER NOT NULL REFERENCES devices(id),
    name TEXT NOT NULL, ts INTEGER NOT NULL, startup_ms INTEGER
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS events_device_ts ON events(device_id, ts);
"""

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def device(self, token):
        with self.db() as conn:
            row = conn.execute("""
                SELECT d.id, d.name, d.platform FROM devices d
                JOIN users u ON d.user_id=u.id
                JOIN subscriptions s ON d.user_id=s.user_id
                WHERE d.token_hash=? AND d.enabled=1 AND u.enabled=1 AND s.enabled=1
                AND (s.expires_on IS NULL OR s.expires_on>=date('now'))
            """, (digest(token),)).fetchone()
        return dict(row) if row else None

    def add_device(self, user_id, name, platform):
        token = secrets.token_urlsafe(32)
        with self.db() as conn:
            row = conn.execute(
                "INSERT INTO devices(user_id,name,platform,token_hash) VALUES(?,?,?,?)",
                (user_id, name, platform, digest(token)),
            )
            return row.lastrowid, token

    def save_event(self, device_id, name, startup_ms):
        now = int(time.time())
        with self.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            count = conn.execute(
                "SELECT COUNT(*) FROM events WHERE device_id=? AND ts>=?",
                (device_id, now - 60),
            ).fetchone()[0]
            if count >= 60:
                return False
            conn.execute("UPDATE devices SET last_seen=? WHERE id=?", (now, device_id))
            conn.execute(
                "INSERT INTO events(device_id,name,ts,startup_ms) VALUES(?,?,?,?)",
                (device_id, name, now, startup_ms),
            )
            conn.execute("DELETE FROM events WHERE ts<?", (now - 30 * 86400,))
            return True

    def stats(self):
        now = int(time.time())
        with self.db() as conn:
            active = conn.execute(
                """SELECT COUNT(*) FROM devices d
                   JOIN users u ON d.user_id=u.id
                   JOIN subscriptions s ON d.user_id=s.user_id
                   WHERE d.enabled=1 AND u.enabled=1 AND s.enabled=1 AND d.last_seen>=?
                   AND (s.expires_on IS NULL OR s.expires_on>=date('now'))""", (now - 120,)
            ).fetchone()[0]
            events = conn.execute(
                "SELECT name, COUNT(*) FROM events WHERE ts>=? GROUP BY name", (now - 1800,)
            ).fetchall()
            latency = conn.execute("""
                SELECT COUNT(startup_ms), AVG(startup_ms) FROM events
                WHERE ts>=? AND name='first_frame'
            """, (now - 1800,)).fetchone()
        return {
            "devicesActive2m": active, "events30m": dict(events),
            "startupSamples30m": latency[0],
            "avgStartupMs30m": round(latency[1]) if latency[1] is not None else None,
        }
