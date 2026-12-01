import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import build_catalog as c

class CatalogTests(unittest.TestCase):
    def test_missing_sets_are_explicit(self):
        with TemporaryDirectory() as d:
            result=c.build(d,{})
            self.assertEqual(len(result['datasets']),10)
            self.assertTrue(all(not x['available'] for x in result['datasets']))
    def test_verified_set_preserves_status_and_unknown_dates(self):
        with TemporaryDirectory() as d:
            root=Path(d);(root/'manifest.json').write_text('{}')
            (root/'health.json').write_text(json.dumps({'checked_at':'2026-11-29T20:00:00Z','source_status':'verified'}))
            m={'dataset_id':'midas.algorithms.coverage','owner_project':'MIDAS','records':64,'sha256':'a'*64,'license':None,'retrieved_at':None,'canonical_source':'https://example.org/source'}
            result=c.build(root,{'midas':lambda _: (m,{})})['datasets'][0]
            self.assertEqual(result['records'],64);self.assertIsNone(result['retrieved_at'])
            self.assertEqual(result['source_status'],'verified')
    def test_invalid_manifest_or_health_fails_closed(self):
        with TemporaryDirectory() as d:
            root=Path(d);(root/'manifest.json').write_text('{}')
            with self.assertRaises(ValueError): c.build(root,{'midas':lambda _: ({}, {})})

if __name__=='__main__': unittest.main()
