import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import candidates_hub as h

def fixture():
    return (json.dumps({'schema':'idea_lab_research_candidate_register_v1',
        'data_class':'research_proposals_without_market_results','as_of':'2026-12-05',
        'candidates':[{'id':f'IL-R{i:03}','ordinal':64+i,'first_signal_at':None,'last_session':None,
            'return_pct':None,'day_return_pct':None,'positions':None} for i in (1,2)]})+'\n').encode()

class CandidatesTests(unittest.TestCase):
    def test_pinned_snapshot_and_corruption(self):
        raw=fixture()
        pin=h.APPROVED_SHA256
        h.APPROVED_SHA256=hashlib.sha256(raw).hexdigest()
        try:
            with TemporaryDirectory() as d:
                manifest,changed=h.ingest(raw,d,'2026-11-30T00:00:00Z')
                self.assertTrue(changed)
                self.assertEqual((manifest,False),h.ingest(raw,d,'2026-11-30T00:00:00Z'))
                self.assertEqual(raw,(Path(d)/manifest['snapshot']).read_bytes())
                with self.assertRaises(ValueError): h.ingest(raw+b' ',d,None)
                (Path(d)/manifest['snapshot']).write_bytes(raw+b' ')
                with self.assertRaises(ValueError): h.read_snapshot(d)
        finally: h.APPROVED_SHA256=pin

    def test_no_proposals_as_results_even_after_new_pin(self):
        obj=json.loads(fixture())
        obj['candidates'][0]['return_pct']=1.5
        raw=json.dumps(obj).encode()
        pin=h.APPROVED_SHA256
        h.APPROVED_SHA256=hashlib.sha256(raw).hexdigest()
        try:
            with self.assertRaises(ValueError): h.validate(raw)
        finally: h.APPROVED_SHA256=pin

    def test_published_manifest_selects_only_the_reviewed_revision(self):
        root=Path(__file__).parent/'output'/'candidates'
        manifest,doc=h.read_snapshot(root)
        self.assertEqual(doc['as_of'], h.APPROVED_AS_OF)
        self.assertEqual(manifest['sha256'], h.APPROVED_SHA256)
        previous_sha='74f9b0f3eaf5c869c1b40c459e299e7d271a50780a805d28fd79dd08121e6bcd'
        previous=(root/'snapshots'/(previous_sha+'.json')).read_bytes()
        self.assertEqual(hashlib.sha256(previous).hexdigest(), previous_sha)
        with self.assertRaisesRegex(ValueError, 'requiere revisión'):
            h.ingest(previous,root,'2026-12-05T14:18:52Z')

if __name__=='__main__': unittest.main()
