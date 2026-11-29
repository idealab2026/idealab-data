#!/usr/bin/env python3
"""Comprueba por HTTP el manifiesto publicado y su origen público."""
import hashlib
import json
import re
from urllib.request import Request, build_opener
import population_hub as hub

BASE = 'https://idealab2026.github.io/idealab-data/v1/spain/population/'

def get(url):
    request = Request(url, headers={'User-Agent':'IdeaLabPublicProbe/1.0', 'Accept':'application/json'})
    with build_opener(hub.NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError('Respuesta HTTP inesperada')
        raw = response.read(hub.MAX_BYTES + 1)
    if len(raw) > hub.MAX_BYTES:
        raise ValueError('Respuesta demasiado grande')
    return raw

def main():
    manifest = json.loads(get(BASE+'manifest.json'), object_pairs_hook=hub.unique)
    digest = manifest.get('sha256', '')
    if (manifest.get('schema') != 'idealab.dataset.snapshot.v1' or manifest.get('dataset_id') != 'spain.population.public'
            or manifest.get('owner_project') != 'España en Datos' or manifest.get('canonical_source') != hub.SOURCE
            or manifest.get('source_schema') != hub.SCHEMA or manifest.get('license', 'missing') is not None
            or not isinstance(digest, str) or not re.fullmatch(r'[a-f0-9]{64}', digest)
            or manifest.get('snapshot') != 'snapshots/' + digest + '.json'):
        raise ValueError('Manifiesto inválido')
    raw = get(BASE + manifest['snapshot'])
    data = hub.validate(raw)
    if hashlib.sha256(raw).hexdigest() != digest or type(manifest.get('records')) is not int or len(data['records']) != manifest['records']:
        raise ValueError('Huella o conteo inválidos')
    if get(hub.SOURCE) != raw:
        raise ValueError('La fuente y el snapshot publicados no coinciden')
    health = json.loads(get(BASE + 'health.json'), object_pairs_hook=hub.unique)
    if health.get('source_status') != 'available' or not health.get('checked_at'):
        raise ValueError('La consulta más reciente no acredita disponibilidad')
    print('OK:', manifest['records'], 'observaciones públicas; origen y huella coinciden')

if __name__ == '__main__':
    main()
