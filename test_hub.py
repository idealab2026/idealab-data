import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import hub

HERE = Path(__file__).resolve().parent


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.raw = (HERE / "output/snapshots/8f0a47de693283143409febc8f0c441a827827d09151b80a82f48399d6060068.json").read_bytes()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_original_bytes_and_actual_source_blob_are_preserved(self):
        git_sha = hashlib.sha1(f"blob {len(self.raw)}\0".encode() + self.raw).hexdigest()
        self.assertEqual(git_sha, "6c2b3b15af7edbca152863cc446ab8d4ba90260b")
        manifest, changed = hub.ingest(self.raw, self.root, "2026-11-29T00:00:00Z")
        self.assertTrue(changed)
        self.assertEqual(manifest["records"], 64)
        self.assertIsNone(manifest["source_available_at"])
        self.assertIsNone(manifest["license"])
        self.assertEqual((self.root / manifest["snapshot"]).read_bytes(), self.raw)
        self.assertEqual(hub.read_snapshot(self.root)[1], json.loads(self.raw))

    def test_failure_does_not_replace_last_good_version(self):
        previous, _ = hub.ingest(self.raw, self.root, "2026-11-29T00:00:00Z")
        original_manifest = (self.root / "manifest.json").read_bytes()
        malformed = json.loads(self.raw)
        malformed["entries"][1]["slot"] = malformed["entries"][0]["slot"]
        bad_number = json.loads(self.raw)
        bad_number["entries"][0]["return_pct"] = float("nan")
        future_results = json.loads(self.raw)
        future_results["entries"][0]["return_pct"] = 3.1
        leaked = json.loads(self.raw)
        leaked["entries"][0]["name"] = "contact@example.com"
        leaked_path = json.loads(self.raw)
        leaked_path["entries"][0]["name"] = "C:\\Users\\sample\\file"
        duplicate_key = self.raw.replace(b'"expected": 64', b'"expected": 64, "expected": 64', 1)
        for invalid in (b"{", json.dumps(malformed).encode(), json.dumps(bad_number).encode(), json.dumps(future_results).encode(), json.dumps(leaked).encode(), json.dumps(leaked_path).encode(), duplicate_key, b"x" * (hub.MAX_BYTES + 1)):
            with self.assertRaises(hub.InvalidSource):
                hub.ingest(invalid, self.root, "2026-11-29T01:00:00Z")
            self.assertEqual((self.root / "manifest.json").read_bytes(), original_manifest)
            self.assertEqual(hub.read_snapshot(self.root)[0], previous)

    def test_same_version_is_idempotent_and_new_version_keeps_old(self):
        first, _ = hub.ingest(self.raw, self.root, "2026-11-29T00:00:00Z")
        _, changed = hub.ingest(self.raw, self.root, "2026-11-29T01:00:00Z")
        self.assertFalse(changed)
        obj = json.loads(self.raw)
        obj["entries"][0]["name"] += " revisión"
        later = json.dumps(obj, ensure_ascii=False).encode()
        second, changed = hub.ingest(later, self.root, "2026-11-29T02:00:00Z")
        self.assertTrue(changed)
        self.assertNotEqual(first["sha256"], second["sha256"])
        self.assertEqual((self.root / first["snapshot"]).read_bytes(), self.raw)
        self.assertEqual((self.root / second["snapshot"]).read_bytes(), later)

    def test_tampering_and_path_traversal_are_rejected(self):
        manifest, _ = hub.ingest(self.raw, self.root, "2026-11-29T00:00:00Z")
        (self.root / manifest["snapshot"]).write_bytes(b"changed")
        with self.assertRaises(hub.InvalidSource):
            hub.read_snapshot(self.root)
        with self.assertRaises(hub.InvalidSource):
            hub.ingest(self.raw, self.root, "2026-11-29T01:00:00Z")
        manifest["snapshot"] = "../../manifest.json"
        (self.root / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaises(hub.InvalidSource):
            hub.read_snapshot(self.root)

    def test_download_pins_a_verified_commit_before_reading_content(self):
        revision = "1" * 40
        urls = []

        def fixed(url):
            urls.append(url)
            if url == hub.COMMIT_SOURCE:
                return json.dumps({"sha": revision}).encode()
            if url == hub.PINNED_SOURCE.format(revision=revision):
                return self.raw
            raise AssertionError("URL no autorizada")

        with patch.object(hub, "_fetch_fixed", side_effect=fixed):
            raw, observed = hub.fetch()
        self.assertEqual(raw, self.raw)
        self.assertEqual(observed, revision)
        self.assertEqual(urls, [hub.COMMIT_SOURCE, hub.PINNED_SOURCE.format(revision=revision)])
        with patch.object(hub, "_fetch_fixed", return_value=b'{"sha":"main"}'):
            with self.assertRaises(hub.InvalidSource):
                hub.fetch()


if __name__ == "__main__":
    unittest.main()
