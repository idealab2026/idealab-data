import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import timeline_hub as h

def encode(value): return (json.dumps(value, ensure_ascii=False) + '\n').encode()

class TimelineHubTests(unittest.TestCase):
    def setUp(self):
        self.data = {'schema':h.SCHEMA,'quality':'imported_not_generally_verified','items':[{'id':'p-1','y':-42.25,'e':19.1}]}
    def test_contract_and_unverified_quality(self):
        self.assertEqual(h.validate(encode(self.data)),self.data)
        self.data['quality']='verified'
        with self.assertRaises(ValueError): h.validate(encode(self.data))
    def test_duplicate_id_unsafe_id_and_nonfinite(self):
        for rows in [[{'id':'p-1','y':1},{'id':'p-1','y':2}],[{'id':'personal-name','y':1}],[{'id':'p-1','y':float('nan')}]]:
            self.data['items']=rows
            with self.assertRaises(ValueError): h.validate(encode(self.data))
    def test_initial_pin_and_quarantine_of_changed_history(self):
        raw=encode(self.data)
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError): h.ingest(raw,d,'now','0'*64)
            manifest,_=h.ingest(raw,d,'now',hashlib.sha256(raw).hexdigest())
            self.data['items'][0]['y']=0
            with self.assertRaises(ValueError): h.ingest(encode(self.data),d,'later')
            self.assertEqual(h.read_snapshot(d)[0],manifest)
            Path(d,manifest['snapshot']).write_bytes(b'{}')
            with self.assertRaises(ValueError): h.read_snapshot(d)
    def test_new_ids_may_extend_without_rewriting_history(self):
        raw=encode(self.data)
        with TemporaryDirectory() as d:
            h.ingest(raw,d,'now',hashlib.sha256(raw).hexdigest())
            self.data['items'].append({'id':'p-2','y':0})
            m,changed=h.ingest(encode(self.data),d,'later')
            self.assertTrue(changed)
            self.assertEqual(m['records'],2)

if __name__ == '__main__': unittest.main()
