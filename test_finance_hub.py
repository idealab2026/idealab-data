import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import finance_hub as hub

class FinanceHubTests(unittest.TestCase):
    def setUp(self):
        self.doc = {'schema':hub.SCHEMA,'producer':'dashboard-gobierno','quality':hub.QUALITY,
                    'counts':{'hechos':1,'fuentes':1,'figuras':1},
                    'hechos':[{'codigo':'x'}], 'fuentes':[{'source_id':'s'}], 'figuras':[{'figura':'f'}]}
        self.raw = json.dumps(self.doc).encode()
        self.sha = hashlib.sha256(self.raw).hexdigest()
        self.sha_patch = patch.object(hub, 'SHA256', self.sha)
        self.counts_patch = patch.object(hub, 'COUNTS', self.doc['counts'])
        self.sha_patch.start(); self.counts_patch.start()
        self.addCleanup(self.sha_patch.stop); self.addCleanup(self.counts_patch.stop)

    def test_immutable_idempotent_and_preserves_rows(self):
        with TemporaryDirectory() as d:
            manifest, changed = hub.ingest(self.raw,d,'2026-11-30T00:00:00Z')
            self.assertTrue(changed)
            self.assertEqual(manifest['records'],3)
            again, changed = hub.ingest(self.raw,d,'2030-01-01T00:00:00Z')
            self.assertFalse(changed); self.assertEqual(manifest,again)
            self.assertEqual((Path(d)/manifest['snapshot']).read_bytes(),self.raw)
            self.assertEqual(hub.read_snapshot(d)[1],self.doc)

    def test_failure_retains_last_verified_snapshot(self):
        with TemporaryDirectory() as d:
            manifest,_=hub.ingest(self.raw,d,'2026-11-30T00:00:00Z')
            before=(Path(d)/'manifest.json').read_bytes()
            with self.assertRaises(ValueError): hub.ingest(self.raw+b' ',d,'2030-01-01T00:00:00Z')
            self.assertEqual((Path(d)/'manifest.json').read_bytes(),before)
            self.assertEqual((Path(d)/manifest['snapshot']).read_bytes(),self.raw)
            (Path(d)/manifest['snapshot']).write_bytes(self.raw+b' ')
            with self.assertRaises(ValueError): hub.read_snapshot(d)

if __name__=='__main__': unittest.main()
