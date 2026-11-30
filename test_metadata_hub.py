import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import metadata_hub as h

def fixture():
    return (json.dumps({'version':2,'kind':'idealab-montecristo','channelId':'privado-no-exportar',
      'books':[{'slug':'libro','title':'Un libro','author':'Autor','topic':'Historia',
       'amazonUrl':'https://example.com','chapters':[{'id':'abcdefghijk','number':1,'title':'Capítulo',
       'description':'Texto no exportado','date':'2026-01-01','duration':'PT1M',
       'url':'https://www.youtube.com/watch?v=abcdefghijk'}]}]},ensure_ascii=False)+'\n').encode()

class MetadataHubTests(unittest.TestCase):
    def setUp(self):
        self.raw=fixture(); self.pin=h.SOURCE_SHA256; self.snapshot_pin=h.SNAPSHOT_SHA256
        h.SOURCE_SHA256=hashlib.sha256(self.raw).hexdigest()
        h.SNAPSHOT_SHA256=hashlib.sha256(h.encode(h.project(self.raw))).hexdigest()
    def tearDown(self): h.SOURCE_SHA256=self.pin;h.SNAPSHOT_SHA256=self.snapshot_pin

    def test_projection_and_snapshot_integrity(self):
        obj=h.project(self.raw)
        self.assertEqual(2,h.count(obj))
        self.assertNotIn('description',obj['books'][0]['chapters'][0])
        self.assertNotIn('amazonUrl',obj['books'][0])
        self.assertNotIn('channelId',obj)
        with TemporaryDirectory() as d:
            m,changed=h.ingest(self.raw,d,'2026-11-30T00:00:00Z')
            self.assertTrue(changed);self.assertEqual(obj,h.read_snapshot(d)[1])
            self.assertEqual((m,False),h.ingest(self.raw,d,None))
            with self.assertRaises(ValueError):h.ingest(self.raw+b' ',d,None)
            p=Path(d)/m['snapshot'];p.write_bytes(p.read_bytes()+b' ')
            with self.assertRaises(ValueError):h.read_snapshot(d)

    def test_rejects_personal_patterns_even_if_reapproved(self):
        obj=json.loads(fixture());obj['books'][0]['chapters'][0]['title']='a@example.org'
        raw=json.dumps(obj).encode();h.SOURCE_SHA256=hashlib.sha256(raw).hexdigest()
        with self.assertRaises(ValueError):h.project(raw)

if __name__=='__main__': unittest.main()
