"""Cómo fue cada reproducción: cuánto tardó en verse y qué falló, con su título."""
import time
from collections import Counter
from contextlib import contextmanager
from math import ceil

from .store import digest
from .support import describe

SLOW_MS = 5000
SHOWN = 50
SCHEMA = """
CREATE TABLE IF NOT EXISTS plays (
    id INTEGER PRIMARY KEY, device_id INTEGER NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    ts INTEGER NOT NULL, live INTEGER NOT NULL DEFAULT 0, content TEXT, title TEXT, episode INTEGER,
    codec TEXT, ready_ms INTEGER, startup_ms INTEGER, failed INTEGER, error TEXT
);
CREATE INDEX IF NOT EXISTS plays_ts ON plays(ts);
CREATE INDEX IF NOT EXISTS plays_device ON plays(device_id, id);
"""


@contextmanager
def attempt(app, device_id, content, episode=None, live=False):
    """Anota lo que abre una tele y cuánto tarda el servidor en conseguirle la señal.

    Se escribe antes de pedirla: así el último intento es el que está en pantalla, aunque
    uno anterior termine después. La web informa por su cuenta en ``web_events``."""
    play = {"codec": None}
    if device_id is None:
        yield play
        return
    title, episode = describe(app, content, episode)
    now, start = int(time.time()), time.monotonic()
    with app.store.db(revokes=False) as conn:
        conn.execute("DELETE FROM plays WHERE ts<?", (now - 30 * 86400,))
        # Del área privada queda la medida, sin decir qué era.
        key = conn.execute("INSERT INTO plays(device_id,ts,live,content,title,episode) VALUES(?,?,?,?,?,?)",
                           (device_id, now, live, content if title else None, title, episode)).lastrowid
    try:
        yield play
    except Exception as reason:
        with app.store.db(revokes=False) as conn:
            conn.execute("UPDATE plays SET failed=?,error=? WHERE id=?",
                         (int(time.time()), getattr(reason, "cause", "signal"), key))
        raise
    with app.store.db(revokes=False) as conn:
        conn.execute("UPDATE plays SET ready_ms=?,codec=? WHERE id=?",
                     (round((time.monotonic() - start) * 1000), play["codec"], key))


def mark(store, device_id, name, startup_ms):
    """Lleva al último intento lo que cuenta la tele.

    Solo vale el primer aviso: si cambia de códec a mitad, la tele repite el primer
    fotograma contando desde el principio, y eso no fue lo que tardó en arrancar."""
    last = "id=(SELECT MAX(id) FROM plays WHERE device_id=?)"
    with store.db(revokes=False) as conn:
        if name == "first_frame":
            conn.execute(f"UPDATE plays SET startup_ms=? WHERE {last} AND startup_ms IS NULL", (startup_ms, device_id))
        elif name == "play_error":
            conn.execute(f"UPDATE plays SET failed=?,error='player' WHERE {last} AND failed IS NULL",
                         (int(time.time()), device_id))


def _late(play):
    """Lo que tardó en verse o, si se dejó antes, lo que ya había tardado la señal."""
    waited = play["ready_ms"] if play["startup_ms"] is None and not play["error"] else play["startup_ms"]
    return (waited or 0) > SLOW_MS


def _summary(starts, times, slow, failed, unseen=None, stalls=None):
    times = sorted(times)
    return {"starts": starts, "median_ms": times[(len(times) - 1) // 2] if times else None,
            "p90_ms": times[ceil(len(times) * 0.9) - 1] if times else None,
            "slow": slow, "failed": failed, "unseen": unseen, "stalls": stalls}


def _tv(play):
    """Un intento de una tele tal como lo enseña el panel."""
    kind = play["error"]
    if kind == "player":
        kind = "start" if play["startup_ms"] is None else "cut"
    watched = play["failed"] - play["ts"] - play["startup_ms"] // 1000 if kind == "cut" else None
    return {k: play[k] for k in ("ts", "platform", "device", "user", "title", "episode", "live", "codec",
                                 "ready_ms", "startup_ms")} | {"kind": kind, "watched_s": watched and max(watched, 0)}


def _web(app, event):
    title, episode = describe(app, digest(event["key"]) if event["kind"] == "live" else event["key"], event["episode"])
    return {"ts": event["ts"], "platform": "web", "device": None, "user": event["user"], "title": title,
            "episode": episode, "live": event["kind"] == "live", "codec": event["codec"], "ready_ms": None,
            "startup_ms": event["ms"], "kind": "web" if event["name"] == "play_error" else None,
            "watched_s": None, "detail": event["detail"] if event["name"] == "play_error" else None}


def report(app, days):
    now = int(time.time())
    since = now - days * 86400
    with app.store.db() as conn:
        plays = [dict(r) for r in conn.execute("""
            SELECT p.*, d.platform, d.name AS device, u.name AS user FROM plays p
            JOIN devices d ON d.id=p.device_id JOIN users u ON u.id=d.user_id WHERE p.ts>=? ORDER BY p.id DESC
        """, (since,))]
        web = [dict(r) for r in conn.execute("""
            SELECT w.*, u.name AS user FROM web_events w JOIN users u ON u.id=w.user_id
            WHERE w.ts>=? ORDER BY w.id DESC
        """, (since,))]
    # Los del último minuto pueden estar abriéndose todavía.
    unseen = [p for p in plays if p["startup_ms"] is None and not p["error"] and p["ts"] < now - 60]
    platforms = []
    for name in {p["platform"] for p in plays}:
        own = [p for p in plays if p["platform"] == name]
        platforms.append({"platform": name} | _summary(
            len(own), [p["startup_ms"] for p in own if p["startup_ms"] is not None], sum(map(_late, own)),
            sum(p["error"] is not None for p in own), unseen=sum(p["platform"] == name for p in unseen)))
    counts = Counter(e["name"] for e in web)
    times = [e["ms"] for e in web if e["name"] == "first_frame" and e["ms"] is not None]
    if web:
        platforms.append({"platform": "web"} | _summary(
            counts["play_request"], times, sum(ms > SLOW_MS for ms in times), counts["play_error"], stalls=counts["stall"]))
    failures = [_tv(p) for p in plays if p["error"]] + [_web(app, e) for e in web if e["name"] == "play_error"]
    slow = [_tv(p) for p in plays if _late(p)]
    slow += [_web(app, e) for e in web if e["name"] == "first_frame" and (e["ms"] or 0) > SLOW_MS]
    for found in failures, slow:
        found.sort(key=lambda x: -x["ts"])
    failed, left = (Counter(x["title"] for x in group if x["title"]) for group in (failures, unseen))
    guide = getattr(app, "guide", None) or {}
    silent = sorted((c for c in guide.values() if c.get("off") and not c["restricted"]), key=lambda c: -c["off"])
    return {
        "slow_ms": SLOW_MS,
        "channels": {"total": sum(not c["restricted"] for c in guide.values()),
                     "off": [{"title": str(c.get("name") or "").strip(), "since": c["off"]} for c in silent]},
        "total": _summary(len(plays) + counts["play_request"],
                          [p["startup_ms"] for p in plays if p["startup_ms"] is not None] + times,
                          len(slow), len(failures)),
        "platforms": sorted(platforms, key=lambda p: -p["starts"]),
        "titles": [{"title": title, "failed": failed[title], "unseen": left[title]}
                   for title, n in (failed + left).most_common(5) if n > 1],
        "failures": failures[:SHOWN], "slow": slow[:SHOWN],
    }
