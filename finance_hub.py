"""Piloto: custodia inmutable de un productor público de finanzas revisado."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener
from population_hub import atomic_write

SOURCE = 'https://idealab2026.github.io/dashboard-gobierno/data/public-finance-producer.json'
SHA256 = '4a9b7001f3c17739fc775046466df748ce334b9f31e731188d346526778a1a41'
DATASET = 'spain.public-finance.2024'
SCHEMA = 'idealab.spain.public_finance.experimental.v1'
QUALITY = 'source_import_not_independently_verified'
MAX = 1_000_000
COUNTS = {'hechos': 99, 'fuentes': 7, 'figuras': 24}

def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Clave JSON duplicada')
        result[key] = value
    return result

def verified(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX or hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError('Productor modificado: requiere revisión')
    obj = json.loads(raw, object_pairs_hook=unique)
    if (not isinstance(obj, dict) or obj.get('schema') != SCHEMA or
        obj.get('producer') != 'dashboard-gobierno' or obj.get('quality') != QUALITY or
        obj.get('counts') != COUNTS or any(not isinstance(obj.get(k), list) or len(obj[k]) != count
                                           for k, count in COUNTS.items())):
        raise ValueError('Contrato del productor inválido')
    return obj

def read_snapshot(root):
    root = Path(root)
    manifest = json.loads((root / 'manifest.json').read_bytes(), object_pairs_hook=unique)
    if (manifest.get('schema') != 'idealab.dataset.snapshot.v1' or
        manifest.get('dataset_id') != DATASET or manifest.get('owner_project') != 'España en Datos' or
        manifest.get('canonical_source') != SOURCE or manifest.get('source_schema') != SCHEMA or
        manifest.get('license', 'missing') is not None or manifest.get('quality') != QUALITY or
        manifest.get('sha256') != SHA256 or manifest.get('snapshot') != f'snapshots/{SHA256}.json' or
        type(manifest.get('records')) is not int or manifest['records'] != sum(COUNTS.values())):
        raise ValueError('Manifiesto inválido')
    obj = verified((root / manifest['snapshot']).read_bytes())
    return manifest, obj

def ingest(raw, root, retrieved_at):
    verified(raw)
    root = Path(root)
    if (root / 'manifest.json').exists():
        manifest, _ = read_snapshot(root)
        return manifest, False
    target = root / 'snapshots' / (SHA256 + '.json')
    if target.exists() and target.read_bytes() != raw:
        raise ValueError('Snapshot alterado')
    if not target.exists():
        atomic_write(target, raw)
    manifest = {'schema': 'idealab.dataset.snapshot.v1', 'dataset_id': DATASET,
                'owner_project': 'España en Datos', 'license': None, 'canonical_source': SOURCE,
                'source_sha256': SHA256, 'source_available_at': None, 'retrieved_at': retrieved_at,
                'sha256': SHA256, 'snapshot': f'snapshots/{SHA256}.json',
                'records': sum(COUNTS.values()), 'source_schema': SCHEMA, 'quality': QUALITY}
    atomic_write(root / 'manifest.json', (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode())
    return manifest, True

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def fetch():
    request = Request(SOURCE, headers={'User-Agent': 'IdeaLabDataHub/1.0', 'Accept': 'application/json'})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200 or response.geturl() != SOURCE:
            raise ValueError('Origen inesperado')
        return response.read(MAX + 1)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    now = datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    manifest, changed = ingest(fetch(), args.output, now)
    atomic_write(args.output / 'health.json', (json.dumps({'checked_at': now, 'source_status': 'available'}, indent=2) + '\n').encode())
    print('Finanzas públicas:', manifest['records'], 'registros, cambio:', changed)

if __name__ == '__main__': main()
