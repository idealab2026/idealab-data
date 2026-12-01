import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import labour_hub as h

class LabourHubTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).parent/'output/labour'
        manifest,doc=h.read_snapshot(root)
        cls.raw=(root/manifest['snapshot']).read_bytes()
        assert len(doc['records'])==32
    def test_ingest_idempotent_and_preserves_original_periods(self):
        with TemporaryDirectory() as d:
            first,changed=h.ingest(self.raw,d,'2026-12-01T00:00:00Z')
            self.assertTrue(changed)
            again,changed=h.ingest(self.raw,d,'2026-12-02T00:00:00Z')
            self.assertFalse(changed);self.assertEqual(first,again)
            m,doc=h.read_snapshot(d)
            self.assertEqual(m['records'],32)
            self.assertIsNone(doc['historical_availability'])
            self.assertTrue(all(x['reference_period']==x['year'] for x in doc['records']))
    def test_bad_update_cannot_replace_verified_snapshot(self):
        with TemporaryDirectory() as d:
            m,_=h.ingest(self.raw,d,'2026-12-01T00:00:00Z')
            original=(Path(d)/'manifest.json').read_bytes()
            with self.assertRaises(ValueError):h.ingest(self.raw.replace(b'58.96',b'58.97',1),d,'2026-12-02T00:00:00Z')
            self.assertEqual(original,(Path(d)/'manifest.json').read_bytes())
            self.assertEqual(m,h.read_snapshot(d)[0])
    def test_corrupt_snapshot_rejected(self):
        with TemporaryDirectory() as d:
            m,_=h.ingest(self.raw,d,'2026-12-01T00:00:00Z')
            (Path(d)/m['snapshot']).write_bytes(self.raw+b' ')
            with self.assertRaises(ValueError):h.read_snapshot(d)

if __name__=='__main__': unittest.main()
