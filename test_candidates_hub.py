import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import candidates_hub as h

def fixture():
    return (json.dumps({'schema':'idea_lab_research_candidate_register_v1',
        'data_class':'research_proposals_without_market_results','as_of':'2026-11-08',
        'candidates':[{'id':f'IL-R{i:03}','ordinal':64+i,'first_signal_at':None,'last_session':None,
            'return_pct':None,'day_return_pct':None,'positions':None} for i in (1,2)]})+'\n').encode()

class CandidatesTests(unittest.TestCase):
    def test_pinned_snapshot_and_corruption(self):
        raw=fixture()
        pin=h.INITIAL_SHA256
        h.INITIAL_SHA256=hashlib.sha256(raw).hexdigest()
        try:
            with TemporaryDirectory() as d:
                manifest,changed=h.ingest(raw,d,'2026-11-30T00:00:00Z')
                self.assertTrue(changed)
                self.assertEqual((manifest,False),h.ingest(raw,d,'2026-11-30T00:00:00Z'))
                self.assertEqual(raw,(Path(d)/manifest['snapshot']).read_bytes())
                with self.assertRaises(ValueError): h.ingest(raw+b' ',d,None)
                (Path(d)/manifest['snapshot']).write_bytes(raw+b' ')
                with self.assertRaises(ValueError): h.read_snapshot(d)
        finally: h.INITIAL_SHA256=pin

    def test_no_proposals_as_results_even_after_new_pin(self):
        obj=json.loads(fixture())
        obj['candidates'][0]['return_pct']=1.5
        raw=json.dumps(obj).encode()
        pin=h.INITIAL_SHA256
        h.INITIAL_SHA256=hashlib.sha256(raw).hexdigest()
        try:
            with self.assertRaises(ValueError): h.validate(raw)
        finally: h.INITIAL_SHA256=pin

    def test_reviewed_update_preserves_history_and_forbids_rollback(self):
        old=fixture()
        data=json.loads(old);data['as_of']='2026-12-05'
        data['candidates'][0]['status']='Investigación sin resultados'
        new=(json.dumps(data)+'\n').encode()
        initial,reviewed=h.INITIAL_SHA256,h.REVIEWED_SHA256
        h.INITIAL_SHA256=hashlib.sha256(old).hexdigest()
        h.REVIEWED_SHA256=hashlib.sha256(new).hexdigest()
        try:
            with TemporaryDirectory() as d:
                previous,_=h.ingest(old,d,'2026-11-30T00:00:00Z')
                updated,changed=h.ingest(new,d,'2026-12-05T00:00:00Z')
                self.assertTrue(changed)
                self.assertEqual((Path(d)/previous['snapshot']).read_bytes(),old)
                self.assertEqual((Path(d)/updated['snapshot']).read_bytes(),new)
                self.assertEqual(h.read_snapshot(d)[0]['sha256'],h.REVIEWED_SHA256)
                self.assertEqual(h.ingest(new,d,'2026-12-05T01:00:00Z'),(updated,False))
                with self.assertRaisesRegex(ValueError,'Retroceso'):
                    h.ingest(old,d,'2026-12-05T02:00:00Z')
                with self.assertRaises(ValueError):
                    h.ingest(new+b' ',d,'2026-12-05T03:00:00Z')
        finally:
            h.INITIAL_SHA256,h.REVIEWED_SHA256=initial,reviewed

if __name__=='__main__': unittest.main()
