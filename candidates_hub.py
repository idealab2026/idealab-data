"""Snapshot inmutable del registro público de propuestas MIDAS."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener
from population_hub import atomic_write

SOURCE='https://idealab2026.github.io/laboratorio-cuantitativo/data/strategy-candidates.json'
INITIAL_SHA256='74f9b0f3eaf5c869c1b40c459e299e7d271a50780a805d28fd79dd08121e6bcd'
# Reviewed producer update: still proposals only, without attributed NAV or trades.
REVIEWED_SHA256='dfdbd207d93bb22e93b14e68115c6b18a934e83f92f96aa85f592e7feb0bca49'
DATASET='midas.research.candidates'
QUALITY='proposals_without_verified_results'
MAX_BYTES=100_000

def unique(pairs):
    obj={}
    for k,v in pairs:
        if k in obj: raise ValueError('Clave duplicada')
        obj[k]=v
    return obj

def validate(raw):
    versions={INITIAL_SHA256:'2026-11-08',REVIEWED_SHA256:'2026-12-05'}
    if not isinstance(raw,bytes) or len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest() not in versions:
        raise ValueError('El registro requiere revisión')
    digest=hashlib.sha256(raw).hexdigest()
    obj=json.loads(raw,object_pairs_hook=unique)
    if (not isinstance(obj,dict) or obj.get('schema')!='idea_lab_research_candidate_register_v1'
        or obj.get('data_class')!='research_proposals_without_market_results'
        or obj.get('as_of')!=versions[digest] or not isinstance(obj.get('candidates'),list)
        or len(obj['candidates'])!=2):
        raise ValueError('Registro inesperado')
    for i,candidate in enumerate(obj['candidates']):
        if (candidate.get('id') != f'IL-R{i+1:03}' or candidate.get('ordinal') != i+65
            or any(candidate.get(key) is not None for key in ('first_signal_at','last_session','return_pct','day_return_pct','positions'))):
            raise ValueError('Propuesta presentada como resultado')
    return obj

def read_snapshot(root):
    root=Path(root)
    manifest=json.loads((root/'manifest.json').read_bytes(),object_pairs_hook=unique)
    digest=manifest.get('sha256')
    if (manifest.get('schema')!='idealab.dataset.snapshot.v1' or manifest.get('dataset_id')!=DATASET
        or manifest.get('owner_project')!='MIDAS' or manifest.get('canonical_source')!=SOURCE
        or manifest.get('license','missing') is not None or manifest.get('quality')!=QUALITY
        or manifest.get('source_schema')!='idea_lab_research_candidate_register_v1'
        or digest not in (INITIAL_SHA256,REVIEWED_SHA256) or manifest.get('snapshot')!='snapshots/'+digest+'.json'):
        raise ValueError('Manifiesto inválido')
    raw=(root/manifest['snapshot']).read_bytes()
    obj=validate(raw)
    if type(manifest.get('records')) is not int or manifest['records']!=len(obj['candidates']):
        raise ValueError('Recuento incorrecto')
    return manifest,obj

def ingest(raw,root,retrieved_at):
    obj=validate(raw)
    root=Path(root)
    digest=hashlib.sha256(raw).hexdigest()
    if (root/'manifest.json').exists():
        old,_=read_snapshot(root)
        if old['sha256']==digest:
            return old,False
        if old['sha256']!=INITIAL_SHA256 or digest!=REVIEWED_SHA256:
            raise ValueError('Retroceso o transición no revisada')
    target=root/'snapshots'/(digest+'.json')
    if target.exists() and target.read_bytes()!=raw: raise ValueError('Snapshot alterado')
    if not target.exists(): atomic_write(target,raw)
    manifest={'schema':'idealab.dataset.snapshot.v1','dataset_id':DATASET,'owner_project':'MIDAS',
        'license':None,'canonical_source':SOURCE,'source_available_at':None,'retrieved_at':retrieved_at,
        'sha256':digest,'snapshot':'snapshots/'+digest+'.json','records':len(obj['candidates']),
        'source_schema':obj['schema'],'quality':QUALITY}
    atomic_write(root/'manifest.json',(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode())
    return manifest,True

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl): return None

def fetch():
    request=Request(SOURCE,headers={'User-Agent':'IdeaLabDataHub/1.0','Accept':'application/json'})
    with build_opener(NoRedirect()).open(request,timeout=20) as response:
        if response.status!=200 or response.geturl()!=SOURCE: raise ValueError('Origen inesperado')
        return response.read(MAX_BYTES+1)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    now=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
    manifest,changed=ingest(fetch(),args.output,now)
    atomic_write(args.output/'health.json',(json.dumps({'checked_at':now,'source_status':'available'},indent=2)+'\n').encode())
    print('Propuestas MIDAS:',manifest['records'],'cambio:',changed)

if __name__=='__main__': main()
