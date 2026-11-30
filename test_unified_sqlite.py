import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
import build_catalog
import unified_sqlite as u

class UnifiedSQLiteTests(unittest.TestCase):
    def test_six_sets_provenance_and_preserved_rows(self):
        with TemporaryDirectory() as d:
            root=Path(d)/'input'; root.mkdir()
            path=Path(d)/'index.sqlite'
            samples={
                'midas':{'entries':[{'slot':2,'name':'Modelo'}]},
                'candidates':{'candidates':[{'id':'IL-R001','return_pct':None}]},
                'telarana':[{'order':1,'title':'Fuente','progress':{'n':2}}],
                'population':{'records':[{'indicator_id':'poblacion_residente','year':'2025','value':'123','unit':'personas'}]},
                'prices':{'records':[{'indicator_id':'inflacion_ipc_media_anual','year':'2025','value':'2.7','unit':'%'}]},
                'finance':{'hechos':[{'codigo':'X','valor':'7','estado_dato':'ajuste_tecnico'}], 'fuentes':[{'source_id':'S'}], 'figuras':[{'figura':'F','es_sumable_en_sankey':'no'}]},
                'timeline':{'items':[{'id':'e1','date':-20.5}]},
                'library_metadata':{'books':[{'slug':'libro','title':'Libro','chapters':[{'id':'v1'}]}]},
                'biblioteca':json.dumps({'books':{'un-libro':{'book':'libro.png','chapters':{'v1':'v1.png'},'volumes':[{'id':'tomo-1','image':'tomo.png'}]}}}).encode(),
            }
            readers={}
            for dataset,owner,relative,route,reader in build_catalog.DATASETS:
                folder=root/relative;folder.mkdir(parents=True,exist_ok=True)
                (folder/'manifest.json').write_text('{}')
                count=3 if reader in ('biblioteca','finance') else 2 if reader=='library_metadata' else 1
                manifest={'dataset_id':dataset,'owner_project':owner,'canonical_source':'https://example.org',
                          'sha256':'a'*64,'records':count,'quality':None}
                readers[reader]=lambda _, m=manifest, v=samples[reader]:(m,v)
            self.assertEqual((9,14),u.build(root,path,readers))
            with sqlite3.connect(path) as db:
                self.assertEqual([],db.execute('PRAGMA foreign_key_check').fetchall())
                self.assertEqual(('ok',),db.execute('PRAGMA integrity_check').fetchone())
                self.assertEqual([('2025','2.7')],db.execute("SELECT year,value FROM spain_observations WHERE indicator_id='inflacion_ipc_media_anual'").fetchall())
                self.assertEqual(3,db.execute("SELECT count(*) FROM records WHERE dataset_id='biblioteca.infographics.index'").fetchone()[0])
                item=db.execute("SELECT payload FROM records WHERE dataset_id='spain.public-finance.2024' ORDER BY ordinal").fetchone()[0]
                self.assertEqual({'record_type':'hechos','data':{'codigo':'X','valor':'7','estado_dato':'ajuste_tecnico'}},json.loads(item))
                item=db.execute("SELECT payload FROM records WHERE dataset_id='history.timeline.dates'").fetchone()[0]
                self.assertEqual({'id':'e1','date':-20.5},json.loads(item))
            before=path.read_bytes()
            readers['prices']=lambda _: ({'dataset_id':'otro','owner_project':'España en Datos'}, {})
            with self.assertRaises(ValueError): u.build(root,path,readers)
            self.assertEqual(before,path.read_bytes())

    def test_absent_datasets_are_explicit(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'index.sqlite'
            self.assertEqual((0,0),u.build(Path(d)/'empty',path,{}))
            with sqlite3.connect(path) as db:
                self.assertEqual(len(build_catalog.DATASETS),db.execute('SELECT count(*) FROM datasets WHERE available=0').fetchone()[0])

if __name__=='__main__': unittest.main()
