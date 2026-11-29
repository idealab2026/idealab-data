import sqlite3
import tempfile
import unittest
from pathlib import Path

import catalog_sqlite
import hub

HERE = Path(__file__).resolve().parent


class CatalogSqliteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        raw = (HERE / "output/snapshots/8f0a47de693283143409febc8f0c441a827827d09151b80a82f48399d6060068.json").read_bytes()
        self.manifest, _ = hub.ingest(raw, self.root / "input", None)
        self.dbpath = self.root / "catalog.sqlite"

    def test_relational_index_matches_source_and_enforces_references(self):
        digest, count = catalog_sqlite.build(self.root / "input", self.dbpath)
        _, doc = hub.read_snapshot(self.root / "input")
        with sqlite3.connect(self.dbpath) as db:
            db.execute("PRAGMA foreign_keys = ON")
            actual = db.execute("SELECT id,name,group_name,record_status,activity FROM algorithms ORDER BY id").fetchall()
            expected = sorted((r["slot"], r["name"], r["group"], r["record_status"], r["activity"]) for r in doc["entries"])
            self.assertEqual(actual, expected)
            self.assertEqual(count, 64)
            self.assertEqual(digest, self.manifest["sha256"])
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertIsNone(db.execute("SELECT license FROM datasets").fetchone()[0])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO algorithms VALUES (?,?,?,?,?,?)", ("IL-999", "0" * 64, "A", "B", "C", "D"))

    def test_corrupt_source_does_not_replace_last_good_index(self):
        catalog_sqlite.build(self.root / "input", self.dbpath)
        original = self.dbpath.read_bytes()
        (self.root / "input" / self.manifest["snapshot"]).write_bytes(b"invalid")
        with self.assertRaises(hub.InvalidSource):
            catalog_sqlite.build(self.root / "input", self.dbpath)
        self.assertEqual(self.dbpath.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
