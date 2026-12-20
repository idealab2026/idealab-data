#!/usr/bin/env python3
"""Índice SQL descargable, derivado solo de snapshots públicos validados."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import build_catalog

SCHEMA = """
PRAGMA foreign_keys = ON;
PRAGMA user_version = 2;
CREATE TABLE projects (name TEXT PRIMARY KEY);
CREATE TABLE datasets (
  dataset_id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(name),
  available INTEGER NOT NULL CHECK(available IN (0,1)),
  source TEXT, sha256 TEXT, records INTEGER, quality TEXT,
  CHECK ((available = 0 AND source IS NULL AND sha256 IS NULL AND records IS NULL)
      OR (available = 1 AND source IS NOT NULL AND sha256 IS NOT NULL AND records >= 0))
);
CREATE TABLE records (
  dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
  ordinal INTEGER NOT NULL CHECK(ordinal >= 0),
  payload TEXT NOT NULL CHECK(json_valid(payload)),
  PRIMARY KEY(dataset_id, ordinal)
);
-- Contexto estructurado de las capturas que lo requieren, reconstruido del snapshot.
CREATE TABLE dataset_context (
  dataset_id TEXT PRIMARY KEY REFERENCES datasets(dataset_id),
  context TEXT NOT NULL CHECK(json_valid(context))
);
-- Derivados del snapshot; los importes siguen siendo el texto original.
CREATE TABLE finance_sources (
  dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
  source_id TEXT NOT NULL, payload TEXT NOT NULL CHECK(json_valid(payload)),
  PRIMARY KEY(dataset_id, source_id)
);
CREATE TABLE finance_facts (
  dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id), code TEXT NOT NULL,
  indicator_id TEXT NOT NULL, parent_code TEXT, source_id TEXT NOT NULL,
  year TEXT NOT NULL CHECK(year GLOB '[0-9][0-9][0-9][0-9]'),
  value_text TEXT NOT NULL, unit TEXT NOT NULL, status TEXT NOT NULL, vintage TEXT NOT NULL,
  is_vintage_adjustment TEXT NOT NULL CHECK(is_vintage_adjustment IN ('sí','no')),
  is_analytic_cut TEXT NOT NULL CHECK(is_analytic_cut IN ('sí','no')),
  payload TEXT NOT NULL CHECK(json_valid(payload)),
  PRIMARY KEY(dataset_id, code), UNIQUE(dataset_id, indicator_id),
  FOREIGN KEY(dataset_id, source_id) REFERENCES finance_sources(dataset_id, source_id),
  FOREIGN KEY(dataset_id, parent_code) REFERENCES finance_facts(dataset_id, code) DEFERRABLE INITIALLY DEFERRED,
  CHECK(parent_code IS NULL OR parent_code <> code)
);
CREATE INDEX finance_facts_parent ON finance_facts(dataset_id, parent_code);
CREATE INDEX finance_facts_source ON finance_facts(dataset_id, source_id);
CREATE TABLE finance_tax_figures (
  dataset_id TEXT NOT NULL REFERENCES datasets(dataset_id),
  year TEXT NOT NULL CHECK(year GLOB '[0-9][0-9][0-9][0-9]'),
  sec_group TEXT NOT NULL, subsector TEXT NOT NULL, figure TEXT NOT NULL,
  value_text TEXT NOT NULL, is_exhaustive TEXT NOT NULL CHECK(is_exhaustive = 'no'),
  is_summable TEXT NOT NULL CHECK(is_summable = 'no'),
  payload TEXT NOT NULL CHECK(json_valid(payload)),
  PRIMARY KEY(dataset_id, year, sec_group, subsector, figure)
);
CREATE VIEW spain_observations AS
SELECT dataset_id, json_extract(payload,'$.indicator_id') AS indicator_id,
       json_extract(payload,'$.year') AS year, json_extract(payload,'$.value') AS value,
       json_extract(payload,'$.unit') AS unit, payload
FROM records WHERE dataset_id IN ('spain.population.public','spain.prices.base2021.public','spain.wages.epa2024.capture','spain.labour.epa.annual','spain.minimum-wage.smi.annual');
"""

def library_records(raw):
    index = json.loads(raw)
    rows = []
    for slug, block in index['books'].items():
        if 'book' in block:
            rows.append({'book':slug,'kind':'book','id':None,'image':block['book']})
        for video, image in block.get('chapters',{}).items():
            rows.append({'book':slug,'kind':'chapter','id':video,'image':image})
        for volume in block.get('volumes',[]):
            rows.append({'book':slug,'kind':'volume','id':volume['id'],'image':volume['image']})
    return rows

def rows_for(reader, data):
    if reader == 'midas': return data['entries']
    if reader == 'candidates': return data['candidates']
    if reader == 'telarana': return data
    if reader in ('population','prices','wages','labour','smi'): return data['records']
    if reader == 'finance':
        return [{'record_type':kind,'data':row} for kind in ('hechos','fuentes','figuras') for row in data[kind]]
    if reader == 'timeline': return data['items']
    if reader == 'biblioteca': return library_records(data)
    if reader == 'library_metadata':
        rows=[]
        for book in data['books']:
            rows.append({'kind':'book',**{k:v for k,v in book.items() if k!='chapters'}})
            rows.extend({'kind':'chapter','book':book['slug'],**chapter} for chapter in book['chapters'])
        return rows
    raise ValueError('Conjunto desconocido')

def build_finance_relations(db, dataset, data):
    def payload(row): return json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    db.executemany('INSERT INTO finance_sources VALUES (?,?,?)',
        ((dataset,row['source_id'],payload(row)) for row in data['fuentes']))
    db.executemany('INSERT INTO finance_facts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
        ((dataset,row['codigo'],row['indicador_id'],row['parent_codigo'] or None,row['source_id'],
          row['año'],row['valor'],row['unidad'],row['estado_dato'],row['vintage'],
          row['es_ajuste_vintage'],row['es_corte_analitico'],payload(row)) for row in data['hechos']))
    db.executemany('INSERT INTO finance_tax_figures VALUES (?,?,?,?,?,?,?,?,?)',
        ((dataset,row['año'],row['grupo_sec'],row['subsector'],row['figura'],row['valor_mill_eur'],
          row['es_exhaustivo'],row['es_sumable_en_sankey'],payload(row)) for row in data['figuras']))

def build(root, destination, readers):
    root, destination = Path(root), Path(destination)
    destination.parent.mkdir(parents=True,exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.unified-',suffix='.sqlite',dir=destination.parent)
    os.close(fd)
    try:
        db=sqlite3.connect(temporary)
        try:
            db.executescript(SCHEMA)
            with db:
                for dataset, owner, relative, route, reader in build_catalog.DATASETS:
                    db.execute('INSERT OR IGNORE INTO projects VALUES (?)',(owner,))
                    folder=root/relative
                    if not (folder/'manifest.json').exists():
                        db.execute('INSERT INTO datasets VALUES (?,?,0,NULL,NULL,NULL,NULL)',(dataset,owner))
                        continue
                    manifest, data=readers[reader](folder)
                    if manifest.get('dataset_id') != dataset or manifest.get('owner_project') != owner:
                        raise ValueError('Manifiesto de otro conjunto')
                    rows=rows_for(reader,data)
                    if not isinstance(rows,list) or type(manifest.get('records')) is not int or len(rows) != manifest['records']:
                        raise ValueError('Recuento distinto al manifiesto')
                    db.execute('INSERT INTO datasets VALUES (?,?,1,?,?,?,?)',
                        (dataset,owner,manifest['canonical_source'],manifest['sha256'],len(rows),manifest.get('quality')))
                    db.executemany('INSERT INTO records VALUES (?,?,?)',
                        ((dataset,i,json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(',',':'))) for i,row in enumerate(rows)))
                    if reader == 'smi':
                        db.execute('INSERT INTO dataset_context VALUES (?,?)',(dataset,json.dumps(data['provenance'],ensure_ascii=False,allow_nan=False,separators=(',',':'))))
                    if reader == 'finance': build_finance_relations(db,dataset,data)
                for dataset, count in db.execute('SELECT dataset_id,records FROM datasets WHERE available=1'):
                    if db.execute('SELECT count(*) FROM records WHERE dataset_id=?',(dataset,)).fetchone()[0] != count:
                        raise ValueError('Recuento SQL incorrecto')
                if db.execute('PRAGMA foreign_key_check').fetchall() or db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Integridad SQL incorrecta')
            count=db.execute('SELECT count(*) FROM records').fetchone()[0]
            available=db.execute('SELECT count(*) FROM datasets WHERE available=1').fetchone()[0]
        finally:
            db.close()
        os.replace(temporary,destination)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)
    return available,count

def main():
    import hub, candidates_hub, telarana_hub, population_hub, prices_hub, index_contract, timeline_hub, metadata_hub, finance_hub, wages_hub, labour_hub, smi_hub
    readers={'midas':hub.read_snapshot,'telarana':telarana_hub.read_snapshot,
             'population':population_hub.read_snapshot,'prices':prices_hub.read_snapshot,
             'biblioteca':index_contract.read_snapshot,'timeline':timeline_hub.read_snapshot,'candidates':candidates_hub.read_snapshot,'library_metadata':metadata_hub.read_snapshot,'finance':finance_hub.read_snapshot,'wages':wages_hub.read_snapshot,'labour':labour_hub.read_snapshot,'smi':smi_hub.read_snapshot}
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    datasets,records=build(args.root,args.destination,readers)
    print(f'Índice SQL unificado: {datasets} conjuntos, {records} registros')

if __name__=='__main__': main()
