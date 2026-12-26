import hashlib
import secrets
import sqlite3
import time
from collections import deque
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
CREATE TABLE IF NOT EXISTS flyer_trials (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    started_at INTEGER NOT NULL, ends_at INTEGER NOT NULL, replaced INTEGER NOT NULL DEFAULT 0,
    CHECK(ends_at=started_at+2592000)
);
CREATE VIEW IF NOT EXISTS effective_subscriptions AS
    SELECT s.user_id, s.plan, s.expires_on, t.ends_at AS trial_until,
           (s.enabled=1 AND (t.ends_at IS NULL OR t.ends_at>unixepoch())) AS enabled
      FROM subscriptions s LEFT JOIN flyer_trials t ON t.user_id=s.user_id AND t.replaced=0;
CREATE TRIGGER IF NOT EXISTS replace_flyer_trial AFTER UPDATE OF plan,expires_on ON subscriptions
    WHEN NEW.plan IS NOT OLD.plan OR NEW.expires_on IS NOT OLD.expires_on
    BEGIN
        UPDATE flyer_trials SET replaced=1 WHERE user_id=NEW.user_id;
    END;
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
CREATE TABLE IF NOT EXISTS web_events (
    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL, ts INTEGER NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL,
    episode INTEGER NOT NULL, codec TEXT, ms INTEGER, position INTEGER, detail TEXT
);
CREATE INDEX IF NOT EXISTS web_events_ts ON web_events(ts);
CREATE TABLE IF NOT EXISTS favorites (
    device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    content_id TEXT NOT NULL, created INTEGER NOT NULL,
    PRIMARY KEY (device_id, content_id)
);
CREATE TABLE IF NOT EXISTS history (
    device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    content_id TEXT NOT NULL, position_ms INTEGER NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0, title TEXT, poster TEXT,
    program_type TEXT, updated INTEGER NOT NULL,
    PRIMARY KEY (device_id, content_id)
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL, body TEXT, kind TEXT, read INTEGER NOT NULL DEFAULT 0,
    created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS notifications_user ON notifications(user_id, created);
"""

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


ROKU_TOKEN_SECONDS = 30 * 86400


def issue_device(conn, user_id, name, platform):
    token = secrets.token_urlsafe(32)
    expiry = int(time.time()) + ROKU_TOKEN_SECONDS if platform.strip().lower() == "roku" else None
    row = conn.execute(
        "INSERT INTO devices(user_id,name,platform,token_hash,token_expires) VALUES(?,?,?,?,?)",
        (user_id, name, platform, digest(token), expiry),
    )
    return row.lastrowid, token, expiry


def add_notice(conn, user_id, title, body, kind=""):
    now = int(time.time())
    conn.execute("INSERT INTO notifications(user_id,title,body,kind,created) VALUES(?,?,?,?,?)",
                 (user_id, title, body, kind, now))
    conn.execute("DELETE FROM notifications WHERE user_id=? AND created<?", (user_id, now - 90 * 86400))


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._idle = deque()
        self.access_epoch = object()
        with self.db() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            conn.execute("BEGIN IMMEDIATE")
            if "token_expires" not in {c[1] for c in conn.execute("PRAGMA table_info(devices)")}:
                conn.execute("ALTER TABLE devices ADD COLUMN token_expires INTEGER")
            # Give pre-migration Roku devices one term. Restarts never renew a token.
            conn.execute("""UPDATE devices SET token_expires=unixepoch()+?
                            WHERE lower(trim(platform))='roku' AND token_expires IS NULL""",
                         (ROKU_TOKEN_SECONDS,))

    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=5, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        # En WAL, NORMAL no pierde nada si cae el proceso. Un corte de luz puede deshacer
        # las últimas escrituras, pero no dañar la base.
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA cache_size=-8000")
        return conn

    @contextmanager
    def db(self, revokes=True):
        """Presta una conexión abierta. Nadie más la usa hasta que vuelve, así que vale para
        hilos, tareas async y usos anidados.

        Toda escritura renueva ``access_epoch`` y descarta así los permisos recordados en memoria.
        ``revokes=False`` lo evita en las que son frecuentes y no quitan acceso a nadie."""
        try:
            conn = self._idle.pop()
        except IndexError:
            conn = self._connect()
        reusable = False
        before = conn.total_changes
        try:
            with conn:
                yield conn
            reusable = True
        except Exception as exc:
            reusable = not isinstance(exc, sqlite3.Error)
            raise
        finally:
            # Después de confirmar: quien lea la época nueva ya ve los datos nuevos.
            if revokes and conn.total_changes != before:
                self.access_epoch = object()
            if reusable and not conn.in_transaction and len(self._idle) < 16:
                self._idle.append(conn)
            else:
                conn.close()

    def close(self):
        while self._idle:
            self._idle.pop().close()

    def device(self, token):
        with self.db() as conn:
            row = conn.execute("""
                SELECT d.id, d.name, d.platform, d.user_id, u.name AS username,
                       s.plan, s.expires_on,
                       COALESCE(s.enabled=1 AND (s.expires_on IS NULL OR s.expires_on>=date('now')),0) AS entitled
                FROM devices d
                JOIN users u ON d.user_id=u.id
                JOIN effective_subscriptions s ON d.user_id=s.user_id
                WHERE d.token_hash=? AND (d.token_expires IS NULL OR d.token_expires>unixepoch())
                AND d.enabled=1 AND u.enabled=1 AND s.enabled=1
                AND (s.expires_on IS NULL OR s.expires_on>=date('now'))
            """, (digest(token),)).fetchone()
        return dict(row) if row else None

    def add_device(self, user_id, name, platform):
        with self.db() as conn:
            key, token, _ = issue_device(conn, user_id, name, platform)
            return key, token

    def save_event(self, device_id, name, startup_ms):
        now = int(time.time())
        with self.db(revokes=False) as conn:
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

    def save_web_event(self, user_id, event):
        now = int(time.time())
        with self.db(revokes=False) as conn:
            conn.execute(
                """INSERT INTO web_events(user_id,name,ts,kind,key,episode,codec,ms,position,detail)
                   VALUES(:user_id,:name,:ts,:kind,:key,:episode,:codec,:ms,:position,:detail)""",
                {**event, "user_id": user_id, "ts": now})
            conn.execute("DELETE FROM web_events WHERE ts<?", (now - 30 * 86400,))

    # -- cliente: favoritos / historial / notificaciones ------------------- #

    def favorites(self, device_id):
        with self.db() as conn:
            rows = conn.execute(
                "SELECT content_id FROM favorites WHERE device_id=? ORDER BY created DESC",
                (device_id,),
            ).fetchall()
        return [r["content_id"] for r in rows]

    def favorite_set(self, device_id, content_id, present):
        now = int(time.time())
        with self.db() as conn:
            if present:
                conn.execute("INSERT OR IGNORE INTO favorites VALUES(?,?,?)", (device_id, content_id, now))
            else:
                conn.execute("DELETE FROM favorites WHERE device_id=? AND content_id=?", (device_id, content_id))
        return present

    def history_upsert(self, device_id, content_id, position_ms, duration_ms, title, poster, program_type):
        now = int(time.time())
        with self.db() as conn:
            conn.execute("""
                INSERT INTO history VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(device_id,content_id) DO UPDATE SET
                  position_ms=excluded.position_ms, duration_ms=excluded.duration_ms,
                  title=excluded.title, poster=excluded.poster, program_type=excluded.program_type,
                  updated=excluded.updated
            """, (device_id, content_id, position_ms, duration_ms, title, poster, program_type, now))
            conn.execute("DELETE FROM history WHERE device_id=? AND updated<?", (device_id, now - 90 * 86400))

    def history_list(self, device_id):
        with self.db() as conn:
            rows = conn.execute(
                "SELECT content_id, position_ms, duration_ms, title, poster, program_type, updated FROM history "
                "WHERE device_id=? ORDER BY updated DESC", (device_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def history_clear(self, device_id):
        with self.db() as conn:
            conn.execute("DELETE FROM history WHERE device_id=?", (device_id,))

    def notifications(self, user_id):
        with self.db() as conn:
            rows = conn.execute(
                "SELECT id, title, body, kind, read, created FROM notifications "
                "WHERE user_id=? ORDER BY created DESC LIMIT 100", (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def notifications_read(self, user_id):
        with self.db() as conn:
            conn.execute("UPDATE notifications SET read=1 WHERE user_id=?", (user_id,))

    def notify(self, user_id, title, body, kind=""):
        with self.db() as conn:
            add_notice(conn, user_id, title, body, kind)

    def unread(self, user_id):
        with self.db() as conn:
            return conn.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND read=0", (user_id,)).fetchone()[0]

    def stats(self):
        now = int(time.time())
        with self.db() as conn:
            active = conn.execute(
                """SELECT COUNT(*) FROM devices d
                   JOIN users u ON d.user_id=u.id
                   JOIN effective_subscriptions s ON d.user_id=s.user_id
                   WHERE d.enabled=1 AND u.enabled=1 AND s.enabled=1 AND d.last_seen>=?
                   AND (d.token_expires IS NULL OR d.token_expires>unixepoch())
                   AND (s.expires_on IS NULL OR s.expires_on>=date('now'))""", (now - 120,)
            ).fetchone()[0]
            events = conn.execute("""
                SELECT name, COUNT(*) FROM (SELECT name, ts FROM events
                    UNION ALL SELECT name, ts FROM web_events)
                WHERE ts>=? GROUP BY name
            """, (now - 1800,)).fetchall()
            latency = conn.execute("""
                SELECT COUNT(startup_ms), AVG(startup_ms) FROM (SELECT name, ts, startup_ms FROM events
                    UNION ALL SELECT name, ts, ms FROM web_events)
                WHERE ts>=? AND name='first_frame'
            """, (now - 1800,)).fetchone()
        return {
            "devicesActive2m": active, "events30m": dict(events),
            "startupSamples30m": latency[0],
            "avgStartupMs30m": round(latency[1]) if latency[1] is not None else None,
        }
