"""Índice público de conjuntos con manifiestos y controles ya verificados."""
from datetime import datetime
import json
from pathlib import Path
import re

DATASETS = (
    ('midas.algorithms.coverage','MIDAS','', 'v1/midas/coverage','midas'),
    ('midas.research.candidates','MIDAS','candidates','v1/midas/candidates','candidates'),
    ('telarana.sources.public','La Telaraña','telarana','v1/telarana/sources','telarana'),
    ('spain.population.public','España en Datos','population','v1/spain/population','population'),
    ('spain.prices.base2021.public','España en Datos','prices','v1/spain/prices-base2021','prices'),
    ('spain.public-finance.2024','España en Datos','finance','v1/spain/public-finance-2024','finance'),
    ('biblioteca.infographics.index','Biblioteca de Montecristo','biblioteca','v1/biblioteca/infographics','biblioteca'),
    ('biblioteca.catalog.metadata','Biblioteca de Montecristo','library_metadata','v1/biblioteca/catalog-metadata','library_metadata'),
    ('history.timeline.dates','Línea de la Historia','timeline','v1/history/timeline-dates','timeline'),
    ('spain.wages.epa2024.capture','España en Datos','wages','v1/spain/wages-epa2024','wages'),
    ('spain.labour.epa.annual','España en Datos','labour','v1/spain/labour-epa','labour'),
    ('spain.minimum-wage.smi.annual','España en Datos','smi','v1/spain/minimum-wage-smi','smi'),
)

def timestamp(value):
    if value is None: return None
    if not isinstance(value,str) or len(value)>40: raise ValueError('Fecha inválida')
    parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    if parsed.tzinfo is None: raise ValueError('Fecha sin zona horaria')
    return value

def build(root, readers):
    root=Path(root)
    entries=[]
    for dataset, owner, relative, route, reader in DATASETS:
        folder=root/relative
        if not (folder/'manifest.json').exists():
            entries.append({'dataset_id':dataset,'owner_project':owner,'available':False})
            continue
        m,_=readers[reader](folder)
        if (m.get('dataset_id') != dataset or m.get('owner_project') != owner or type(m.get('records')) is not int
                or not isinstance(m.get('sha256'),str) or not re.fullmatch(r'[a-f0-9]{64}',m['sha256'])
                or m.get('license','missing') is not None or not isinstance(m.get('canonical_source'),str)
                or not m['canonical_source'].startswith('https://')): raise ValueError('Manifiesto inconsistente')
        health=json.loads((folder/'health.json').read_text(encoding='utf8'))
        status=health.get('source_status')
        if not isinstance(status,str) or not re.fullmatch(r'[a-z_]{1,40}',status): raise ValueError('Estado desconocido')
        quality={'biblioteca.catalog.metadata':'metadata_only_without_descriptions','midas.research.candidates':'proposals_without_verified_results','history.timeline.dates':'imported_not_generally_verified','spain.prices.base2021.public':'source_import_not_independently_verified','spain.public-finance.2024':'source_import_not_independently_verified','spain.wages.epa2024.capture':'values_compared_with_ine_note_2025','spain.labour.epa.annual':'values_compared_with_ine_tables_2026','spain.minimum-wage.smi.annual':'values_compared_with_mites_and_boe_dates'}.get(dataset)
        if quality and m.get('quality') != quality: raise ValueError('Calidad omitida')
        entries.append({'dataset_id':dataset,'owner_project':owner,'available':True,'records':m['records'],
                        'manifest':'../'+route+'/manifest.json','sha256':m['sha256'],'license':None,'canonical_source':m['canonical_source'],
                        'retrieved_at':timestamp(m.get('retrieved_at')),'source_checked_at':timestamp(health.get('checked_at')),
                        'source_status':status,'quality':quality})
    return {'schema':'idealab.catalog.v1','datasets':entries}

def main():
    import hub, candidates_hub, telarana_hub, population_hub, prices_hub, index_contract, timeline_hub, metadata_hub, finance_hub, wages_hub, labour_hub, smi_hub
    import argparse
    p=argparse.ArgumentParser();p.add_argument('output',type=Path);p.add_argument('destination',type=Path);a=p.parse_args()
    readers={'midas':hub.read_snapshot,'telarana':telarana_hub.read_snapshot,'population':population_hub.read_snapshot,
             'biblioteca':index_contract.read_snapshot,'timeline':timeline_hub.read_snapshot,'prices':prices_hub.read_snapshot,'candidates':candidates_hub.read_snapshot,'library_metadata':metadata_hub.read_snapshot,'finance':finance_hub.read_snapshot,'wages':wages_hub.read_snapshot,'labour':labour_hub.read_snapshot,'smi':smi_hub.read_snapshot}
    result=build(a.output,readers)
    a.destination.parent.mkdir(parents=True,exist_ok=True)
    a.destination.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('Catálogo:',sum(x['available'] for x in result['datasets']),'conjuntos disponibles')

if __name__=='__main__': main()
