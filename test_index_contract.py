import json
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from index_contract import validate, extends, ingest, read_snapshot


def encode(value):
    return json.dumps(value).encode()


class IndexContractTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {"version": 2, "kind": "idealab-montecristo", "books": [{"slug": "conde-montecristo", "chapters": [{"id": "abcdefghijk"}]}]}
        self.index = {"version": 1, "books": {"conde-montecristo": {"chapters": {"abcdefghijk": "./infografias/conde-montecristo/abcdefghijk.png"}}}}

    def check(self):
        return validate(encode(self.index), encode(self.catalog))

    def test_valid_and_counts(self):
        self.assertEqual(self.check()["count"], 1)
        self.assertEqual(len(self.check()["sha256"]), 64)

    def test_reject_unknown_video_and_path_traversal(self):
        self.index["books"]["conde-montecristo"]["chapters"] = {"abcdefghijk": "./infografias/conde-montecristo/../../secreto.png"}
        with self.assertRaises(ValueError): self.check()
        self.index["books"]["conde-montecristo"]["chapters"] = {"01234567890": "./infografias/conde-montecristo/01234567890.png"}
        with self.assertRaises(ValueError): self.check()

    def test_duplicate_json_key_rejected(self):
        with self.assertRaises(ValueError):
            validate(b'{"version":1,"version":1,"books":{}}', encode(self.catalog))

    def test_existing_entries_cannot_be_silently_removed(self):
        updated = {"version": 1, "books": {"conde-montecristo": {"chapters": {}}}}
        self.assertFalse(extends(encode(self.index), encode(updated)))
        self.assertTrue(extends(encode(updated), encode(self.index)))

    def test_additional_field_cannot_smuggle_content(self):
        self.index["books"]["conde-montecristo"]["description"] = "arbitrary text"
        with self.assertRaises(ValueError): self.check()

    def test_ingest_preserves_previous_snapshot_after_rejected_change(self):
        raw = encode(self.index)
        with TemporaryDirectory() as directory:
            initial = hashlib.sha256(raw).hexdigest()
            manifest, changed = ingest(raw, encode(self.catalog), directory, "2026-11-29T00:00:00Z", initial)
            self.assertTrue(changed)
            self.assertEqual(read_snapshot(directory)[0], manifest)
            empty = encode({"version": 1, "books": {}})
            with self.assertRaises(ValueError):
                ingest(empty, encode(self.catalog), directory, "later", initial)
            self.assertEqual(read_snapshot(directory)[0], manifest)
            Path(directory, manifest["snapshot"]).write_bytes(b"tampered")
            with self.assertRaises(ValueError): read_snapshot(directory)

    def test_first_snapshot_must_be_reviewed(self):
        with TemporaryDirectory() as directory, self.assertRaises(ValueError):
            ingest(encode(self.index), encode(self.catalog), directory, "now", "0" * 64)


if __name__ == "__main__":
    unittest.main()
