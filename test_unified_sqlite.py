import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
import build_catalog
import check_public_unified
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
                'wages':{'records':[{'indicator_id':'salario','year':'2024','value':'2001.4','unit':'€ bruto mensual'}]},
                'labour':{'records':[{'indicator_id':'paro','year':'2025','value':'10.5','unit':'%'}]},
                'smi':{'provenance':{'historical_availability':None,'temporal_note':'nota 2021'},'records':[{'indicator_id':'smi','year':'2021','value':'965','unit':'€'}]},
                'finance':{'hechos':[
                  {'codigo':'X','indicador_id':'x','parent_codigo':'P','source_id':'S','año':'2024','valor':'7.00','unidad':'M€','estado_dato':'ajuste_tecnico','vintage':'v1','es_ajuste_vintage':'sí','es_corte_analitico':'no'},
                  {'codigo':'P','indicador_id':'p','parent_codigo':'','source_id':'S','año':'2024','valor':'10','unidad':'M€','estado_dato':'oficial','vintage':'v1','es_ajuste_vintage':'no','es_corte_analitico':'no'}],
                  'fuentes':[{'source_id':'S','titulo':'Fuente'}],
                  'figuras':[{'año':'2024','grupo_sec':'D.2','subsector':'Estado','figura':'F','valor_mill_eur':'2','es_exhaustivo':'no','es_sumable_en_sankey':'no'}]},
                'timeline':{'items':[{'id':'e1','date':-20.5}]},
                'library_metadata':{'books':[{'slug':'libro','title':'Libro','chapters':[{'id':'v1'}]}]},
                'biblioteca':json.dumps({'books':{'un-libro':{'book':'libro.png','chapters':{'v1':'v1.png'},'volumes':[{'id':'tomo-1','image':'tomo.png'}]}}}).encode(),
            }
            readers={}
            for dataset,owner,relative,route,reader in build_catalog.DATASETS:
                folder=root/relative;folder.mkdir(parents=True,exist_ok=True)
                (folder/'manifest.json').write_text('{}')
                count=4 if reader=='finance' else 3 if reader=='biblioteca' else 2 if reader=='library_metadata' else 1
                manifest={'dataset_id':dataset,'owner_project':owner,'canonical_source':'https://example.org',
                          'sha256':'a'*64,'records':count,'quality':None}
                readers[reader]=lambda _, m=manifest, v=samples[reader]:(m,v)
            self.assertEqual((12,18),u.build(root,path,readers))
            with sqlite3.connect(path) as db:
                self.assertEqual([],db.execute('PRAGMA foreign_key_check').fetchall())
                self.assertEqual(('ok',),db.execute('PRAGMA integrity_check').fetchone())
                self.assertEqual((2,),db.execute('PRAGMA user_version').fetchone())
                self.assertEqual([('2025','2.7')],db.execute("SELECT year,value FROM spain_observations WHERE indicator_id='inflacion_ipc_media_anual'").fetchall())
                self.assertEqual([('2024','2001.4')],db.execute("SELECT year,value FROM spain_observations WHERE indicator_id='salario'").fetchall())
                self.assertEqual([('2025','10.5')],db.execute("SELECT year,value FROM spain_observations WHERE indicator_id='paro'").fetchall())
                self.assertEqual([('2021','965')],db.execute("SELECT year,value FROM spain_observations WHERE indicator_id='smi'").fetchall())
                self.assertEqual(samples['smi']['provenance'],json.loads(db.execute("SELECT context FROM dataset_context WHERE dataset_id='spain.minimum-wage.smi.annual'").fetchone()[0]))
                check_public_unified.verify_context(db,'spain.minimum-wage.smi.annual',samples['smi'])
                with self.assertRaises(ValueError):check_public_unified.verify_context(db,'spain.minimum-wage.smi.annual',{'provenance':{'historical_availability':'2018'}})
                self.assertEqual(3,db.execute("SELECT count(*) FROM records WHERE dataset_id='biblioteca.infographics.index'").fetchone()[0])
                item=db.execute("SELECT payload FROM records WHERE dataset_id='spain.public-finance.2024' ORDER BY ordinal").fetchone()[0]
                self.assertEqual({'record_type':'hechos','data':samples['finance']['hechos'][0]},json.loads(item))
                result=db.execute("SELECT f.value_text, f.status, s.source_id, p.indicator_id FROM finance_facts f JOIN finance_sources s USING(dataset_id,source_id) JOIN finance_facts p ON p.dataset_id=f.dataset_id AND p.code=f.parent_code WHERE f.code='X'").fetchone()
                self.assertEqual(('7.00','ajuste_tecnico','S','p'),result)
                self.assertEqual(('no','no'),db.execute('SELECT is_exhaustive,is_summable FROM finance_tax_figures').fetchone())
                self.assertEqual((1,2,1),check_public_unified.verify_finance(db,'spain.public-finance.2024',samples['finance']))
                db.execute("UPDATE finance_facts SET value_text='999' WHERE code='X'")
                with self.assertRaises(ValueError):
                    check_public_unified.verify_finance(db,'spain.public-finance.2024',samples['finance'])
                db.rollback()
                item=db.execute("SELECT payload FROM records WHERE dataset_id='history.timeline.dates'").fetchone()[0]
                self.assertEqual({'id':'e1','date':-20.5},json.loads(item))
            before=path.read_bytes()
            samples['finance']['hechos'][0]['source_id']='missing'
            with self.assertRaises((ValueError,sqlite3.IntegrityError)): u.build(root,path,readers)
            self.assertEqual(before,path.read_bytes())
            samples['finance']['hechos'][0]['source_id']='S'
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
