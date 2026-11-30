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

def verify(read=fetch):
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
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or db.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Integridad SQLite inválida')
            db_ids={row[0] for row in db.execute('SELECT dataset_id FROM datasets')}
            if db_ids != set(published):
                raise ValueError('Catálogo incompleto')
            total=0
            available=0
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
                total+=len(actual)
                available+=1
            if db.execute('SELECT count(*) FROM records').fetchone()[0]!=total:
                raise ValueError('Hay registros adicionales')
            return available,total
        finally:
            db.close()
    finally:
        if os.path.exists(name): os.unlink(name)

if __name__=='__main__':
    datasets, records=verify()
    print(f'SQL público verificado: {datasets} conjuntos, {records} registros')
