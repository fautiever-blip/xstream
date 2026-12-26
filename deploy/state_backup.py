"""Copia diaria de la base de cuentas y su restauración.

state_backup.py                    guarda una copia comprobada y retira las antiguas
state_backup.py list               enseña las copias guardadas
state_backup.py restore ARCHIVO    vuelve a esa copia y aparta antes la base actual
"""
import argparse
import gzip
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

STATE = Path(os.getenv("XSTREAM_STATE_DB", "/var/lib/xstream-platform/state.sqlite"))
STORE = Path(os.getenv("XSTREAM_BACKUP_DIR", "/var/backups/xstream"))
SERVICE = "xstream-platform-api-v04.service"
DAILY, MONTHLY = 30, 12
NAME = re.compile(r"state-(\d{6})\d{2}T\d{6}Z\.sqlite\.gz")
COUNTED = ("users", "subscriptions", "devices")


def stamp():
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def read_only(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def check(path):
    """Comprueba el archivo entero y cuenta lo importante."""
    with read_only(path) as conn:
        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise SystemExit(f"[copia] base dañada: {result[:200]}")
        return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in COUNTED}


def copies():
    """Las copias, de la más nueva a la más antigua."""
    return sorted((p for p in STORE.glob("state-*") if NAME.fullmatch(p.name)), reverse=True)


def save():
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=STORE, prefix=".") as folder:
        plain, packed = Path(folder, "state.sqlite"), Path(folder, "state.gz")
        # La API sigue escribiendo mientras tanto. La copia sale completa, también lo que está en el WAL.
        with read_only(STATE) as source, closing(sqlite3.connect(plain)) as target:
            source.backup(target)
            target.execute("PRAGMA journal_mode=DELETE")
        counts = check(plain)
        if not counts["users"] and copies():
            raise SystemExit("[copia] la base no tiene usuarios. No se guarda para no retirar copias buenas.")
        with open(packed, "wb") as raw:
            with gzip.GzipFile("state.sqlite", "wb", fileobj=raw) as out:
                out.write(plain.read_bytes())
            raw.flush()
            os.fsync(raw.fileno())
        if gzip.decompress(packed.read_bytes()) != plain.read_bytes():
            raise SystemExit("[copia] el archivo comprimido no coincide")
        final = STORE / f"state-{stamp()}.sqlite.gz"
        os.replace(packed, final)
    print("[copia]", final.name, f"{final.stat().st_size // 1024} KB", counts, flush=True)
    prune()
    return final


def prune():
    """Quedan las últimas 30 y la primera de cada mes durante un año."""
    found = copies()
    first = {NAME.fullmatch(p.name)[1]: p for p in found}  # de nueva a antigua: gana la primera del mes
    keep = {*found[:DAILY], *(first[m] for m in sorted(first, reverse=True)[:MONTHLY])}
    for path in found:
        if path not in keep:
            path.unlink()


def service(action):
    subprocess.run(["systemctl", action, SERVICE], check=True)


def restore(source):
    source = Path(source)
    if not source.is_file() and (STORE / source.name).is_file():
        source = STORE / source.name
    if not source.is_file():
        raise SystemExit(f"[copia] no existe {source}")
    owner = (STATE if STATE.exists() else STATE.parent).stat()
    fresh = STATE.with_name("state.restore")
    try:
        with gzip.open(source) as data, open(fresh, "wb") as out:
            shutil.copyfileobj(data, out)
            out.flush()
            os.fsync(out.fileno())
        counts = check(fresh)
        if hasattr(os, "chown"):
            os.chown(fresh, owner.st_uid, owner.st_gid)
        fresh.chmod(0o600)
        aside = STORE / f"antes-de-restaurar-{stamp()}"
        aside.mkdir(mode=0o700, parents=True)
        service("stop")
        try:
            family = [p for p in (STATE, *(STATE.with_name(STATE.name + s) for s in ("-wal", "-shm"))) if p.exists()]
            for path in family:
                shutil.copy2(path, aside)
            # Un WAL de la base anterior aplicado sobre la restaurada la estropearía.
            for path in family:
                path.unlink()
            os.replace(fresh, STATE)
        finally:
            service("start")
    finally:
        fresh.unlink(missing_ok=True)
    print("[copia] restaurada", source.name, counts, "| la base anterior quedó en", aside, flush=True)


def main():
    parser = argparse.ArgumentParser(description="Copias de la base de cuentas de Xstream.")
    actions = parser.add_subparsers(dest="action")
    actions.add_parser("save")
    actions.add_parser("list")
    actions.add_parser("restore").add_argument("file")
    args = parser.parse_args()
    if args.action == "restore":
        restore(args.file)
    elif args.action == "list":
        for path in copies():
            print(path.name, f"{path.stat().st_size // 1024} KB")
    else:
        save()


if __name__ == "__main__":
    os.umask(0o077)
    main()
