import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import smi_hub as h

class MinimumWageHubTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root=Path(__file__).parent/'output/smi'
        manifest,doc=h.read_snapshot(root)
        cls.raw=(root/manifest['snapshot']).read_bytes()
        assert len(doc['records'])==18
    def test_ingest_idempotent_and_preserves_original_periods(self):
        with TemporaryDirectory() as d:
            first,changed=h.ingest(self.raw,d,'2026-12-01T00:00:00Z')
            self.assertTrue(changed)
            again,changed=h.ingest(self.raw,d,'2026-12-02T00:00:00Z')
            self.assertFalse(changed);self.assertEqual(first,again)
            m,doc=h.read_snapshot(d)
            self.assertEqual(m['records'],18)
            self.assertIsNone(doc['provenance']['historical_availability'])
            self.assertEqual(sum(x['reference_period']=='1900' for x in doc['records']),14)
            self.assertTrue(all('septiembre de 2021' in x['notes'] for x in doc['records'] if x['year']=='2021'))
    def test_bad_update_cannot_replace_verified_snapshot(self):
        with TemporaryDirectory() as d:
            m,_=h.ingest(self.raw,d,'2026-12-01T00:00:00Z')
            original=(Path(d)/'manifest.json').read_bytes()
            with self.assertRaises(ValueError):h.ingest(self.raw.replace(b'13510',b'13511',1),d,'2026-12-02T00:00:00Z')
            self.assertEqual(original,(Path(d)/'manifest.json').read_bytes())
            self.assertEqual(m,h.read_snapshot(d)[0])
    def test_corrupt_snapshot_rejected(self):
        with TemporaryDirectory() as d:
            m,_=h.ingest(self.raw,d,'2026-12-01T00:00:00Z')
            (Path(d)/m['snapshot']).write_bytes(self.raw+b' ')
            with self.assertRaises(ValueError):h.read_snapshot(d)

if __name__=='__main__': unittest.main()
