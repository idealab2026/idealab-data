"""Conserva una copia verificable del IPC público histórico de base 2021."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener
import catalogo_precios as contract
from population_hub import atomic_write

SOURCE = 'https://idealab2026.github.io/dashboard-gobierno/data/public-prices-base2021.json'
INITIAL_SHA256 = '2bf6f453289c2a3a3b4968c61cad9761fdd7f888aa281701884bc4b392f9fe25'
DATASET = 'spain.prices.base2021.public'
MAX_BYTES = 1_000_000

def validate(raw):
    if len(raw) > MAX_BYTES: raise ValueError('Datos demasiado grandes')
    obj = json.loads(raw, object_pairs_hook=contract.unique)
    if not isinstance(obj, dict) or set(obj) != {'schema','records'} or obj['schema'] != contract.SCHEMA:
        raise ValueError('Contrato inesperado')
    contract.validate(obj['records'])
    return obj

def read_snapshot(root):
    root = Path(root)
    manifest = json.loads((root/'manifest.json').read_bytes(), object_pairs_hook=contract.unique)
    digest = manifest.get('sha256', '')
    if (manifest.get('schema') != 'idealab.dataset.snapshot.v1' or manifest.get('dataset_id') != DATASET
        or manifest.get('owner_project') != 'España en Datos' or manifest.get('canonical_source') != SOURCE
        or manifest.get('license', 'missing') is not None or manifest.get('source_schema') != contract.SCHEMA
        or manifest.get('quality') != 'source_import_not_independently_verified'
        or not isinstance(digest, str) or not re.fullmatch(r'[a-f0-9]{64}', digest)
        or manifest.get('snapshot') != 'snapshots/' + digest + '.json'):
        raise ValueError('Manifiesto inválido')
    raw = (root/manifest['snapshot']).read_bytes()
    obj = validate(raw)
    if hashlib.sha256(raw).hexdigest() != digest or type(manifest.get('records')) is not int or manifest['records'] != len(obj['records']):
        raise ValueError('Snapshot alterado')
    return manifest, obj

def ingest(raw, root, retrieved_at):
    obj = validate(raw)
    root = Path(root)
    digest = hashlib.sha256(raw).hexdigest()
    if (root/'manifest.json').exists():
        old, _ = read_snapshot(root)
        if digest == old['sha256']: return old, False
        raise ValueError('Cambio de serie histórica: requiere revisión')
    if digest != INITIAL_SHA256: raise ValueError('Instantánea inicial no revisada')
    target = root/'snapshots'/(digest+'.json')
    if target.exists() and target.read_bytes() != raw: raise ValueError('Snapshot histórico alterado')
    if not target.exists(): atomic_write(target, raw)
    manifest = {'schema':'idealab.dataset.snapshot.v1','dataset_id':DATASET,'owner_project':'España en Datos',
                'license':None,'canonical_source':SOURCE,'source_available_at':None,'retrieved_at':retrieved_at,
                'sha256':digest,'snapshot':'snapshots/'+digest+'.json','records':len(obj['records']),
                'source_schema':contract.SCHEMA,'quality':'source_import_not_independently_verified'}
    atomic_write(root/'manifest.json',(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode())
    return manifest, True

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None

def fetch():
    req = Request(SOURCE, headers={'User-Agent':'IdeaLabDataHub/1.0','Accept':'application/json'})
    with build_opener(NoRedirect()).open(req,timeout=20) as response:
        if response.status != 200 or response.geturl() != SOURCE: raise ValueError('Origen inesperado')
        return response.read(MAX_BYTES+1)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    now=datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
    manifest, changed=ingest(fetch(),args.output,now)
    atomic_write(args.output/'health.json',(json.dumps({'checked_at':now,'source_status':'available'},indent=2)+'\n').encode())
    print('IPC histórico:', manifest['records'], 'observaciones, cambio:', changed)

if __name__=='__main__': main()
