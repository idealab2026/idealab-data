import json
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import telarana_hub as hub


class TelaranaHubTests(unittest.TestCase):
    def setUp(self):
        progress = {'version': 2, 'targetEntities': 12, 'targetStatements': 20, 'targetReferences': 8,
                    'textCoverage': None, 'textBasis': None, 'anchorRecovery': None, 'closed': False,
                    'audioVerified': False, 'recordedStatements': 0, 'recordedChecks': 0, 'originalUnavailable': False}
        self.rows = [{'order': i, 'title': 'Fuente de prueba ' + str(i), 'duplicateOf': None,
                      'type': 'Vídeo', 'sourceUrl': None, 'percent': 0, 'percentInherited': False,
                      'creator': None, 'participants': [], 'progressV2': progress.copy()} for i in range(1, 75)]
        identity = [{key: row[key] for key in hub.IDENTITY_FIELDS} for row in self.rows]
        encoded = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
        self.patch = patch.object(hub, 'BASELINE_IDENTITY', hashlib.sha256(encoded).hexdigest())
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.raw = (json.dumps(self.rows, ensure_ascii=False, indent=2) + '\n').encode()
        self.source = (hub.HEADER + '\n' + hub.MARKER).encode() + self.raw.rstrip() + b';\n'

    def test_roundtrip_and_idempotence(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest, changed = hub.snapshot(self.raw, directory)
            self.assertTrue(changed)
            self.assertEqual(hub.read_snapshot(directory)[1], self.rows)
            self.assertEqual(manifest['records'], 74)
            self.assertIsNone(manifest['license'])
            self.assertFalse(hub.snapshot(self.raw, directory)[1])

    def test_strict_progress_and_recovered_anchors(self):
        p = self.rows[0]['progressV2']
        p.update(textCoverage=25.56, textBasis='caption_segments', strictAudit={
            'active': True, 'reviewedSegments': 600, 'totalSegments': 2347, 'complete': False})
        p['anchorRecovery'] = {'total': 4, 'unique': 1, 'ambiguous': 1, 'missing': 0,
                               'sharedAnchorRecords': 2, 'anchoredRecords': 3}
        hub.validate(json.dumps(self.rows).encode())
        p['textCoverage'] = 25.57
        with self.assertRaises(ValueError):
            hub.validate(json.dumps(self.rows).encode())
        p['textCoverage'] = 25.56
        p['strictAudit']['complete'] = True
        with self.assertRaises(ValueError):
            hub.validate(json.dumps(self.rows).encode())
        p['strictAudit']['complete'] = False
        p['anchorRecovery']['anchoredRecords'] = 4
        with self.assertRaises(ValueError):
            hub.validate(json.dumps(self.rows).encode())

    def test_bad_update_preserves_previous(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest, _ = hub.snapshot(self.raw, directory)
            self.rows[0]['sourceUrl'] = 'https://drive.google.com/private'
            with self.assertRaises(ValueError):
                hub.snapshot(json.dumps(self.rows).encode(), directory)
            self.assertEqual(hub.read_snapshot(directory)[0], manifest)

    def test_unknown_fields_and_duplicates_rejected(self):
        self.rows[0]['secret'] = 'data'
        with self.assertRaises(ValueError):
            hub.validate(json.dumps(self.rows).encode())
        with self.assertRaises(ValueError):
            hub.validate(b'[{"order":1,"order":2}]')

    def test_tampering_is_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest, _ = hub.snapshot(self.raw, directory)
            (Path(directory) / manifest['snapshot']).write_bytes(b'[]')
            with self.assertRaises(ValueError):
                hub.read_snapshot(directory)

    def test_source_bytes_and_identity_are_preserved(self):
        self.assertEqual(hub.extract_source(self.source), self.raw)
        with tempfile.TemporaryDirectory() as directory:
            manifest, _ = hub.snapshot(self.raw, directory, source_raw=self.source)
            self.assertIsNotNone(manifest['source_sha256'])
            self.assertEqual(hub.read_snapshot(directory)[1], self.rows)
            path = Path(directory) / 'source-snapshots' / (manifest['source_sha256'] + '.js')
            path.write_bytes(b'tampered')
            with self.assertRaises(ValueError):
                hub.read_snapshot(directory)
        with self.assertRaises(ValueError):
            hub.extract_source(b'alert(1);' + self.source)
        self.rows[0]['title'] += ' cambio'
        with self.assertRaises(ValueError):
            hub.validate(json.dumps(self.rows).encode())

    def test_migrates_legacy_source_without_changing_data(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest, _ = hub.snapshot(self.raw, directory, source_raw=self.source)
            manifest['canonical_source'] = hub.LEGACY_SOURCE
            Path(directory, 'manifest.json').write_text(json.dumps(manifest), encoding='utf8')
            self.assertEqual(hub.read_snapshot(directory)[1], self.rows)
            updated, changed = hub.snapshot(self.raw, directory, source_raw=self.source)
            self.assertTrue(changed)
            self.assertEqual(updated['canonical_source'], hub.SOURCE)
            self.assertEqual(updated['sha256'], manifest['sha256'])
            self.assertEqual(updated['source_sha256'], manifest['source_sha256'])
            self.assertFalse(hub.snapshot(self.raw, directory, source_raw=self.source)[1])

    def test_publishes_new_identity_without_rewriting_archived_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            previous, _ = hub.snapshot(self.raw, directory, source_raw=self.source)
            previous_identity = hub.BASELINE_IDENTITY
            update = [dict(row) for row in self.rows]
            update[48]['type'] = 'Documento · conversación'
            identity = [{key: row[key] for key in hub.IDENTITY_FIELDS} for row in update]
            encoded = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
            current_identity = hashlib.sha256(encoded).hexdigest()
            raw = (json.dumps(update, ensure_ascii=False, indent=2) + '\n').encode()
            source = (hub.HEADER + '\n' + hub.MARKER).encode() + raw.rstrip() + b';\n'
            with patch.object(hub, 'BASELINE_IDENTITY', current_identity), \
                    patch.object(hub, 'HISTORICAL_IDENTITIES', frozenset({previous_identity})):
                self.assertEqual(hub.read_snapshot(directory)[0], previous)
                with self.assertRaisesRegex(ValueError, 'identidades públicas'):
                    hub.snapshot(self.raw, directory, source_raw=self.source)
                current, changed = hub.snapshot(raw, directory, source_raw=source)
                self.assertTrue(changed)
                self.assertEqual(hub.read_snapshot(directory), (current, update))
                self.assertEqual((Path(directory) / previous['snapshot']).read_bytes(), self.raw)
                self.assertEqual((Path(directory) / 'source-snapshots' / (previous['source_sha256'] + '.js')).read_bytes(), self.source)


if __name__ == '__main__':
    unittest.main()
