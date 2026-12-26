import gzip
import importlib.util
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location(
    "state_backup", Path(__file__).resolve().parents[3] / "deploy/state_backup.py")
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)


class StateBackup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "live").mkdir()
        self.calls = []
        for name, value in {"STATE": root / "live/state.sqlite", "STORE": root / "copias",
                            "service": self.calls.append}.items():
            patch = mock.patch.object(backup, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.db = sqlite3.connect(backup.STATE, isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA journal_mode=WAL")
        for table in backup.COUNTED:
            self.db.execute(f"CREATE TABLE {table}(name TEXT)")
        self.db.execute("INSERT INTO users VALUES('ana')")

    def names(self, path=None):
        with closing(sqlite3.connect(path or backup.STATE)) as conn:
            return [r[0] for r in conn.execute("SELECT name FROM users ORDER BY name")]

    def test_copy_includes_rows_still_in_the_wal(self):
        self.assertTrue(backup.STATE.with_name("state.sqlite-wal").stat().st_size)
        plain = backup.STORE / "suelta.sqlite"
        saved = backup.save()
        plain.write_bytes(gzip.decompress(saved.read_bytes()))
        self.assertEqual(self.names(plain), ["ana"])
        self.assertEqual([p.name for p in backup.STORE.iterdir() if p.name.startswith(".")], [])

    def test_restore_brings_the_data_back_and_keeps_the_previous_base(self):
        saved = backup.save()
        self.db.execute("DELETE FROM users")
        self.db.execute("INSERT INTO users VALUES('intruso')")
        backup.service = lambda action: (self.calls.append(action), action == "stop" and self.db.close())
        backup.restore(saved.name)
        self.assertEqual(self.names(), ["ana"])
        self.assertEqual(self.calls, ["stop", "start"])
        aside, = backup.STORE.glob("antes-de-restaurar-*")
        self.assertEqual(self.names(aside / "state.sqlite"), ["intruso"])
        self.assertFalse(backup.STATE.with_name("state.restore").exists())

    def test_a_damaged_copy_is_refused_before_stopping_the_service(self):
        saved = backup.save()
        data = bytearray(gzip.decompress(saved.read_bytes()))
        data[4096:4196] = b"\xff" * 100
        saved.write_bytes(gzip.compress(bytes(data)))
        with self.assertRaises((SystemExit, sqlite3.DatabaseError)):
            backup.restore(saved)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.names(), ["ana"])

    def test_an_empty_base_does_not_push_good_copies_out(self):
        saved = backup.save()
        self.db.execute("DELETE FROM users")
        with self.assertRaises(SystemExit):
            backup.save()
        self.assertEqual(backup.copies(), [saved])

    def test_keeps_thirty_days_and_the_first_copy_of_each_month(self):
        backup.STORE.mkdir()
        for month in range(1, 13):
            for day in range(1, 29):
                (backup.STORE / f"state-2026{month:02}{day:02}T025000Z.sqlite.gz").touch()
        (backup.STORE / "nota.txt").touch()
        backup.prune()
        kept = [p.name[6:14] for p in backup.copies()]
        self.assertEqual(kept[28:30], ["20261128", "20261127"])
        self.assertEqual(kept[30:], [f"2026{month:02}01" for month in range(11, 0, -1)])
        self.assertTrue((backup.STORE / "nota.txt").exists())


if __name__ == "__main__":
    unittest.main()
