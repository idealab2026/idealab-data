import copy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import catalogo_precios as c
import prices_hub as h

def sample():
    rows=[]
    for key,(unit,subcategory,name,definition,notes) in c.INDICATORS.items():
        rows.append({'year':'2025','category':'Precios','subcategory':subcategory,'indicator_id':key,
            'indicator_name':name,'source':'INE - IPC tabla 50934','value':'100' if unit!='%' else '2.7',
            'source_url':c.SOURCE_URL,'unit':unit,'reference_period':'2025','frequency':'Anual',
            'period_type':'media anual','status':'oficial','geo_level':'País','geo_name':'España',
            'definition':definition,'source_revision_date':'2026-02-13','notes':notes})
    return rows

class PricesHubTests(unittest.TestCase):
    def test_snapshot_pins_history_and_checks_integrity(self):
        raw=c.encode(sample())
        digest=hashlib.sha256(raw).hexdigest()
        old_initial=h.INITIAL_SHA256
        h.INITIAL_SHA256=digest
        try:
            with TemporaryDirectory() as d:
                manifest,changed=h.ingest(raw,d,'2026-11-30T00:00:00Z')
                self.assertTrue(changed)
                self.assertEqual((manifest,False),h.ingest(raw,d,'2026-11-30T00:00:00Z'))
                self.assertEqual(sample(),h.read_snapshot(d)[1]['records'])
                modified=copy.deepcopy(sample()); modified[0]['value']='3.1'
                with self.assertRaises(ValueError): h.ingest(c.encode(modified),d,'2026-11-30T00:00:00Z')
                self.assertEqual(sample(),h.read_snapshot(d)[1]['records'])
                (Path(d)/manifest['snapshot']).write_bytes(raw+b' ')
                with self.assertRaises(ValueError): h.read_snapshot(d)
        finally: h.INITIAL_SHA256=old_initial

    def test_rejects_unreviewed_initial_and_duplicate_json_keys(self):
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError): h.ingest(c.encode(sample()),d,'2026-11-30T00:00:00Z')
        with self.assertRaises(ValueError): h.validate(b'{"schema":"a","schema":"b","records":[]}')

if __name__=='__main__': unittest.main()
