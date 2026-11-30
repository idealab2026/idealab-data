"""Copia acotada de metadatos de libros y vídeos de Biblioteca."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener
from population_hub import atomic_write

SOURCE='https://idealab2026.github.io/biblioteca-montecristo/catalogo.json'
SOURCE_SHA256='eb7bcf98e7f1dca9ab545fb980353492835ac068d16cf87698fd393ba4e21df8'
SNAPSHOT_SHA256='1987de6cfaa51ab5005c95125e2ea106b246a57ee2e8e6632b3402c6ec9e5f34'
DATASET='biblioteca.catalog.metadata'
SCHEMA='idealab.biblioteca.metadata.v1'
QUALITY='metadata_only_without_descriptions'
MAX=2_000_000
SENSITIVE=re.compile(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|/Users/|/home/|[A-Za-z]:\\Users\\|gh[pousr]_[A-Za-z0-9]{20,}',re.I)
VIDEO=re.compile(r'[A-Za-z0-9_-]{11}\Z')
SLUG=re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*\Z')

def unique(pairs):
    obj={}
    for key,value in pairs:
        if key in obj: raise ValueError('Clave duplicada')
        obj[key]=value
    return obj

def project(raw):
    if not isinstance(raw,bytes) or len(raw)>MAX or hashlib.sha256(raw).hexdigest()!=SOURCE_SHA256:
        raise ValueError('Catálogo productor requiere revisión')
    source=json.loads(raw,object_pairs_hook=unique)
    if source.get('version')!=2 or source.get('kind')!='idealab-montecristo' or not isinstance(source.get('books'),list):
        raise ValueError('Catálogo desconocido')
    books=[]
    for book in source['books']:
        item={key:book[key] for key in ('slug','title','author','topic')}
        item['chapters']=[{key:chapter[key] for key in ('id','number','title','date','duration','url')} for chapter in book['chapters']]
        books.append(item)
    obj={'schema':SCHEMA,'books':books}
    validate(obj)
    return obj

def validate(obj):
    if not isinstance(obj,dict) or set(obj)!={'schema','books'} or obj['schema']!=SCHEMA or not isinstance(obj['books'],list) or not obj['books']:
        raise ValueError('Esquema de metadatos inválido')
    slugs=set(); ids=set()
    for book in obj['books']:
        if not isinstance(book,dict) or set(book)!={'slug','title','author','topic','chapters'}:
            raise ValueError('Libro inválido')
        if not isinstance(book['slug'],str) or not SLUG.fullmatch(book['slug']) or book['slug'] in slugs:
            raise ValueError('Libro duplicado o inválido')
        slugs.add(book['slug'])
        if any(not isinstance(book[k],str) or not book[k] or len(book[k])>300 or SENSITIVE.search(book[k]) for k in ('title','author','topic')):
            raise ValueError('Metadatos no admitidos')
        if not isinstance(book['chapters'],list): raise ValueError('Capítulos inválidos')
        for c in book['chapters']:
            if not isinstance(c,dict) or set(c)!={'id','number','title','date','duration','url'}:
                raise ValueError('Capítulo inválido')
            if (not isinstance(c['id'],str) or not VIDEO.fullmatch(c['id']) or c['id'] in ids
                or c['url']!='https://www.youtube.com/watch?v='+c['id']
                or (c['number'] is not None and (type(c['number']) is not int or c['number']<1))
                or not isinstance(c['title'],str) or not c['title'] or len(c['title'])>300 or SENSITIVE.search(c['title'])
                or not isinstance(c['date'],str) or len(c['date'])>40
                or (c['duration'] is not None and (not isinstance(c['duration'],str) or len(c['duration'])>40))):
                raise ValueError('Identidad o campos del vídeo inválidos')
            ids.add(c['id'])
    return obj

def encode(obj):
    validate(obj)
    return (json.dumps(obj,ensure_ascii=False,separators=(',',':'))+'\n').encode()

def count(obj):
    return len(obj['books'])+sum(len(b['chapters']) for b in obj['books'])

def read_snapshot(root):
    root=Path(root)
    manifest=json.loads((root/'manifest.json').read_bytes(),object_pairs_hook=unique)
    digest=manifest.get('sha256','')
    if (manifest.get('schema')!='idealab.dataset.snapshot.v1' or manifest.get('dataset_id')!=DATASET
        or manifest.get('owner_project')!='Biblioteca de Montecristo' or manifest.get('canonical_source')!=SOURCE
        or manifest.get('source_sha256')!=SOURCE_SHA256 or manifest.get('source_schema')!=SCHEMA
        or manifest.get('license','missing') is not None or manifest.get('quality')!=QUALITY
        or digest!=SNAPSHOT_SHA256
        or manifest.get('snapshot')!='snapshots/'+digest+'.json'):
        raise ValueError('Manifiesto inválido')
    raw=(root/manifest['snapshot']).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=digest: raise ValueError('Snapshot alterado')
    obj=validate(json.loads(raw,object_pairs_hook=unique))
    if type(manifest.get('records')) is not int or manifest['records']!=count(obj): raise ValueError('Recuento incorrecto')
    return manifest,obj

def ingest(raw,root,retrieved_at):
    obj=project(raw)
    snapshot=encode(obj)
    digest=hashlib.sha256(snapshot).hexdigest()
    if digest!=SNAPSHOT_SHA256: raise ValueError('Proyección requiere revisión')
    root=Path(root)
    if (root/'manifest.json').exists():
        old,_=read_snapshot(root)
        if old['sha256']==digest:return old,False
        raise ValueError('Metadatos modificados: requieren revisión')
    target=root/'snapshots'/(digest+'.json')
    if target.exists() and target.read_bytes()!=snapshot: raise ValueError('Snapshot alterado')
    if not target.exists(): atomic_write(target,snapshot)
    manifest={'schema':'idealab.dataset.snapshot.v1','dataset_id':DATASET,'owner_project':'Biblioteca de Montecristo',
      'license':None,'canonical_source':SOURCE,'source_sha256':SOURCE_SHA256,'source_available_at':None,
      'retrieved_at':retrieved_at,'sha256':digest,'snapshot':'snapshots/'+digest+'.json','records':count(obj),
      'source_schema':SCHEMA,'quality':QUALITY}
    atomic_write(root/'manifest.json',(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode())
    return manifest,True

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl): return None

def fetch():
    request=Request(SOURCE,headers={'User-Agent':'IdeaLabDataHub/1.0','Accept':'application/json'})
    with build_opener(NoRedirect()).open(request,timeout=20) as response:
        if response.status!=200 or response.geturl()!=SOURCE: raise ValueError('Origen inesperado')
        return response.read(MAX+1)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('output',type=Path);args=parser.parse_args()
    now=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
    manifest,changed=ingest(fetch(),args.output,now)
    atomic_write(args.output/'health.json',(json.dumps({'checked_at':now,'source_status':'available'},indent=2)+'\n').encode())
    print('Biblioteca:',manifest['records'],'libros y vídeos, cambio:',changed)

if __name__=='__main__': main()
