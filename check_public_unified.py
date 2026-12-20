#!/usr/bin/env python3
"""Contrasta el SQLite publicado con los manifiestos y snapshots públicos."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.request import HTTPRedirectHandler, Request, build_opener
import build_catalog
import unified_sqlite

BASE='https://idealab2026.github.io/idealab-data/'
MAX_BYTES=30_000_000

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None

def fetch(path):
    url=BASE+path
    request=Request(url,headers={'User-Agent':'IdeaLabDataVerifier/1.0'})
    with build_opener(NoRedirect()).open(request,timeout=30) as response:
        if response.status != 200 or response.geturl()!=url: raise ValueError('Respuesta inesperada')
        raw=response.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ValueError('Respuesta demasiado grande')
    return raw

def verify_finance(db, dataset, data):
    actual_sources={row[0]:json.loads(row[1]) for row in db.execute(
        'SELECT source_id,payload FROM finance_sources WHERE dataset_id=?',(dataset,))}
    expected_sources={row['source_id']:row for row in data['fuentes']}
    if actual_sources != expected_sources: raise ValueError('Fuentes financieras SQL distintas')
    actual_facts={row[0]:(tuple(row[1:-1]),json.loads(row[-1])) for row in db.execute(
        'SELECT code,indicator_id,parent_code,source_id,year,value_text,unit,status,vintage,is_vintage_adjustment,is_analytic_cut,payload FROM finance_facts WHERE dataset_id=?',(dataset,))}
    expected_facts={row['codigo']:((row['indicador_id'],row['parent_codigo'] or None,row['source_id'],row['año'],
        row['valor'],row['unidad'],row['estado_dato'],row['vintage'],row['es_ajuste_vintage'],row['es_corte_analitico']),row)
        for row in data['hechos']}
    if actual_facts != expected_facts: raise ValueError('Hechos financieros SQL distintos')
    actual_figures={tuple(row[:4]):(tuple(row[4:-1]),json.loads(row[-1])) for row in db.execute(
        'SELECT year,sec_group,subsector,figure,value_text,is_exhaustive,is_summable,payload FROM finance_tax_figures WHERE dataset_id=?',(dataset,))}
    expected_figures={(row['año'],row['grupo_sec'],row['subsector'],row['figura']):
        ((row['valor_mill_eur'],row['es_exhaustivo'],row['es_sumable_en_sankey']),row) for row in data['figuras']}
    if actual_figures != expected_figures: raise ValueError('Figuras financieras SQL distintas')
    return len(actual_sources),len(actual_facts),len(actual_figures)

def verify_context(db, dataset, data):
    row=db.execute('SELECT context FROM dataset_context WHERE dataset_id=?',(dataset,)).fetchone()
    if row is None or json.loads(row[0]) != data.get('provenance'):
        raise ValueError('Contexto de captura SQL distinto del snapshot')

def verify(read=fetch, candidate_extra=None):
    catalog=json.loads(read('v1/catalog.json'))
    if catalog.get('schema')!='idealab.catalog.v1' or not isinstance(catalog.get('datasets'),list):
        raise ValueError('Catálogo público inválido')
    published={entry['dataset_id']:entry for entry in catalog['datasets']}
    if len(published)!=len(catalog['datasets']) or not set(published).issubset({entry[0] for entry in build_catalog.DATASETS}):
        raise ValueError('Identidad de conjuntos inválida')
    raw_db=read('v1/catalog.sqlite')
    fd,name=tempfile.mkstemp(prefix='idealab-verify-',suffix='.sqlite')
    try:
        with os.fdopen(fd,'wb') as f: f.write(raw_db)
        db=sqlite3.connect('file:'+name+'?mode=ro',uri=True)
        try:
            if db.execute('PRAGMA user_version').fetchone()[0] != 2:
                raise ValueError('Versión del esquema SQL desconocida')
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or db.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Integridad SQLite inválida')
            db_ids={row[0] for row in db.execute('SELECT dataset_id FROM datasets')}
            smi_id='spain.minimum-wage.smi.annual'
            extra_id=smi_id if candidate_extra is not None and smi_id not in published else None
            if db_ids != set(published) | ({extra_id} if extra_id else set()):
                raise ValueError('Catálogo incompleto')
            if extra_id is None:
                candidate_extra=None
            total=0
            available=0
            finance_counts=(0,0,0)
            context_count=0
            for dataset,owner,_,route,reader in build_catalog.DATASETS:
                if dataset not in published: continue
                entry=published[dataset]
                if entry.get('owner_project')!=owner or type(entry.get('available')) is not bool:
                    raise ValueError('Conjunto anunciado incorrectamente')
                if not entry['available']:
                    missing=db.execute('SELECT project,available,source,sha256,records FROM datasets WHERE dataset_id=?',(dataset,)).fetchone()
                    if missing!=(owner,0,None,None,None): raise ValueError('Conjunto ausente incompatible')
                    continue
                manifest=json.loads(read(route+'/manifest.json'))
                digest=manifest.get('sha256')
                if (manifest.get('dataset_id')!=dataset or manifest.get('owner_project')!=owner
                    or not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}',digest)
                    or manifest.get('snapshot')!='snapshots/'+digest+'.json'):
                    raise ValueError('Manifiesto incompatible')
                raw=read(route+'/'+manifest['snapshot'])
                if hashlib.sha256(raw).hexdigest()!=digest: raise ValueError('Snapshot alterado')
                data=raw if reader=='biblioteca' else json.loads(raw)
                expected=unified_sqlite.rows_for(reader,data)
                row=db.execute('SELECT project,available,source,sha256,records,quality FROM datasets WHERE dataset_id=?',(dataset,)).fetchone()
                want=(owner,1,manifest['canonical_source'],digest,len(expected),manifest.get('quality'))
                if (row!=want or entry.get('sha256')!=digest or entry.get('records')!=len(expected) or entry.get('quality')!=manifest.get('quality')
                    or type(manifest.get('records')) is not int or manifest['records']!=len(expected)):
                    raise ValueError('Procedencia o recuento incompatibles')
                actual=db.execute('SELECT ordinal,payload FROM records WHERE dataset_id=? ORDER BY ordinal',(dataset,)).fetchall()
                if len(actual)!=len(expected) or any(i!=ordinal or json.loads(payload)!=expected[i] for i,(ordinal,payload) in enumerate(actual)):
                    raise ValueError('Registros SQL distintos de la instantánea')
                if reader=='finance': finance_counts=verify_finance(db,dataset,data)
                if reader=='smi':
                    verify_context(db,dataset,data)
                    context_count+=1
                total+=len(actual)
                available+=1
            if candidate_extra is not None:
                manifest, data = candidate_extra
                expected=unified_sqlite.rows_for('smi',data)
                if manifest.get('dataset_id') != extra_id or manifest.get('owner_project') != 'España en Datos' or len(expected) != 18 or manifest.get('records') != 18:
                    raise ValueError('Captura candidata incompatible')
                row=db.execute('SELECT project,available,source,sha256,records,quality FROM datasets WHERE dataset_id=?',(extra_id,)).fetchone()
                if row != ('España en Datos',1,manifest['canonical_source'],manifest['sha256'],18,manifest.get('quality')):
                    raise ValueError('Procedencia de captura candidata incorrecta')
                actual=db.execute('SELECT ordinal,payload FROM records WHERE dataset_id=? ORDER BY ordinal',(extra_id,)).fetchall()
                if len(actual)!=18 or any(i!=ordinal or json.loads(payload)!=expected[i] for i,(ordinal,payload) in enumerate(actual)):
                    raise ValueError('Registros de captura candidata incorrectos')
                verify_context(db,extra_id,data)
                context_count+=1
                total+=18
                available+=1
            if db.execute('SELECT count(*) FROM records').fetchone()[0]!=total:
                raise ValueError('Hay registros adicionales')
            if db.execute('SELECT count(*) FROM dataset_context').fetchone()[0]!=context_count:
                raise ValueError('Hay contextos adicionales')
            for table, count in zip(('finance_sources','finance_facts','finance_tax_figures'),finance_counts):
                if db.execute('SELECT count(*) FROM '+table).fetchone()[0]!=count:
                    raise ValueError('Hay relaciones financieras adicionales')
            return available,total
        finally:
            db.close()
    finally:
        if os.path.exists(name): os.unlink(name)

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--candidate-db',type=Path,help='Índice local para validar antes de publicarlo')
    args=parser.parse_args()
    def read(path):
        return args.candidate_db.read_bytes() if args.candidate_db and path=='v1/catalog.sqlite' else fetch(path)
    candidate_extra=None
    if args.candidate_db:
        import smi_hub
        candidate_extra=smi_hub.read_snapshot('output/smi')
    datasets, records=verify(read,candidate_extra)
    label='candidato' if args.candidate_db else 'público'
    print(f'SQL {label} verificado: {datasets} conjuntos, {records} registros')
