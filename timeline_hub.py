"""Distribución verificable de identificadores y fechas públicas sin textos."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
from urllib.request import HTTPRedirectHandler, Request, build_opener

SOURCE = 'https://idealab2026.github.io/linea-historia/date-index.json'
SCHEMA = 'idealab.timeline.dates.v1'
INITIAL_SHA256 = '4603929a7d8bb13b5d59ea9ba6af0b0e637577481f793ccd72a9e79449c83aac'
ID = re.compile(r'^(?:[a-z]-\d+(?:-\d+)?|[hb]-[A-Z]{1,3}\d+|vaticano-267-leon-xiv|geo-(?:paleozoico|mesozoico|cenozoico)-ics2026)$')
MAX_BYTES = 2_000_000

def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj: raise ValueError('Clave repetida')
        obj[key] = value
    return obj

def load(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES: raise ValueError('Entrada inválida o excesiva')
    return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Número no finito')))

def validate(raw):
    obj = load(raw)
    if (not isinstance(obj, dict) or set(obj) != {'schema','quality','items'} or obj['schema'] != SCHEMA
            or obj['quality'] != 'imported_not_generally_verified' or not isinstance(obj['items'], list) or not obj['items']):
        raise ValueError('Contrato desconocido')
    seen = set()
    for row in obj['items']:
        if (not isinstance(row, dict) or set(row) not in ({'id','y'},{'id','y','e'})
                or not isinstance(row.get('id'), str) or not ID.fullmatch(row['id']) or row['id'] in seen):
            raise ValueError('Identificador o campos no admitidos')
        seen.add(row['id'])
        for key in ('y','e'):
            if key in row and (type(row[key]) not in (int,float) or not math.isfinite(row[key]) or abs(row[key]) > 1e9):
                raise ValueError('Fecha inválida')
        if 'e' in row and row['e'] < row['y']: raise ValueError('Intervalo inválido')
    return obj

def atomic_write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.pending-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)

def read_snapshot(root):
    root = Path(root)
    m = load((root / 'manifest.json').read_bytes())
    digest = m.get('sha256','')
    if (m.get('schema') != 'idealab.dataset.snapshot.v1' or m.get('dataset_id') != 'history.timeline.dates'
            or m.get('owner_project') != 'Línea de la Historia' or m.get('canonical_source') != SOURCE
            or m.get('license','missing') is not None or not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}', digest)
            or m.get('snapshot') != 'snapshots/' + digest + '.json'):
        raise ValueError('Manifiesto inválido')
    raw = (root / m['snapshot']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest: raise ValueError('Instantánea alterada')
    obj = validate(raw)
    if type(m.get('records')) is not int or m['records'] != len(obj['items']): raise ValueError('Recuento incorrecto')
    return m, obj

def ingest(raw, root, retrieved_at, initial_sha=INITIAL_SHA256):
    obj = validate(raw)
    root = Path(root)
    digest = hashlib.sha256(raw).hexdigest()
    manifest_path = root / 'manifest.json'
    if manifest_path.exists():
        previous, old = read_snapshot(root)
        if previous['sha256'] == digest: return previous, False
        fresh = {r['id']:r for r in obj['items']}
        if any(fresh.get(row['id']) != row for row in old['items']):
            raise ValueError('Revisión o retirada requiere revisión humana')
    elif digest != initial_sha:
        raise ValueError('La captura inicial requiere revisión')
    target = root / 'snapshots' / (digest + '.json')
    if target.exists() and target.read_bytes() != raw: raise ValueError('Instantánea histórica alterada')
    if not target.exists(): atomic_write(target, raw)
    manifest = {'schema':'idealab.dataset.snapshot.v1','dataset_id':'history.timeline.dates',
                'owner_project':'Línea de la Historia','canonical_source':SOURCE,'license':None,
                'source_available_at':None,'retrieved_at':retrieved_at,'sha256':digest,
                'snapshot':'snapshots/' + digest + '.json','records':len(obj['items']),
                'quality':'imported_not_generally_verified'}
    atomic_write(manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode())
    return manifest, True

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None

def fetch():
    req = Request(SOURCE, headers={'User-Agent':'IdeaLabDataHub/1.0','Accept':'application/json'})
    with build_opener(NoRedirect()).open(req, timeout=20) as response:
        if response.status != 200 or response.geturl() != SOURCE: raise ValueError('Origen inesperado')
        return response.read(MAX_BYTES + 1)

def main():
    p = argparse.ArgumentParser()
    p.add_argument('output', type=Path)
    args = p.parse_args()
    now = datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
    m, changed = ingest(fetch(), args.output, now)
    atomic_write(args.output / 'health.json', (json.dumps({'checked_at':now,'source_status':'available'},indent=2)+'\n').encode())
    print('Índice cronológico:', m['records'], 'referencias, cambio:', changed)

if __name__ == '__main__': main()
