"""Registro de lo que se cambia desde el panel y de quién lo hizo."""
import json
import time

# Los disparadores evitan que un error de código edite o borre el registro.
SCHEMA = """
CREATE TABLE IF NOT EXISTS admin_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, actor TEXT,
    action TEXT NOT NULL, target TEXT NOT NULL, label TEXT NOT NULL, before TEXT, after TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS admin_changes_no_update BEFORE UPDATE ON admin_changes
    BEGIN SELECT RAISE(ABORT, 'admin_changes is append-only'); END;
CREATE TRIGGER IF NOT EXISTS admin_changes_no_delete BEFORE DELETE ON admin_changes
    BEGIN SELECT RAISE(ABORT, 'admin_changes is append-only'); END;
"""


def record(conn, actor, action, target, label, before, after):
    """Anota solo los campos que cambian, y nada si no cambia ninguno.

    Usa la conexión de quien hace el cambio: los dos se guardan juntos o no se guarda ninguno.
    ``actor`` es el correo que confirmó Access, o None si se entró por el túnel SSH."""
    if before is not None:
        # SQLite devuelve 0 y 1 donde el panel manda false y true.
        before = {k: bool(before[k]) if isinstance(v, bool) else before[k] for k, v in after.items()}
        changed = [k for k in after if before[k] != after[k]]
        if not changed:
            return
        before, after = ({k: values[k] for k in changed} for values in (before, after))
    conn.execute(
        "INSERT INTO admin_changes(ts,actor,action,target,label,before,after) VALUES(?,?,?,?,?,?,?)",
        (int(time.time()), actor, action, str(target), label, before and pack(before), pack(after)))


def pack(values):
    return json.dumps(values, ensure_ascii=False, separators=(",", ":"))


def recent(conn, before, limit):
    """Los más nuevos primero. ``before`` es el último id ya leído, para seguir hacia atrás."""
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM admin_changes WHERE id<coalesce(?,id+1) ORDER BY id DESC LIMIT ?", (before, limit + 1))]
    for row in rows:
        row["before"], row["after"] = row["before"] and json.loads(row["before"]), json.loads(row["after"])
    return {"items": rows[:limit], "more": len(rows) > limit}
