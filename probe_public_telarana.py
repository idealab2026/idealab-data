#!/usr/bin/env python3
"""Contrasta exclusivamente el catálogo ya público servido por el proyecto."""
import hashlib
import argparse
import json
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener
import telarana_hub

SOURCE = telarana_hub.SOURCE
MARKER = 'window.IDEA_TELARANA_PUBLIC_SOURCES = '
IDENTITY_FIELDS = ('order', 'title', 'duplicateOf', 'type', 'sourceUrl', 'creator', 'participants')
BASELINE_IDENTITY = '8850e2f6d68b121956eaf3a25a8aac65623371552e64c32d8b12ab5094c5566e'
CENTRAL = 'https://idealab2026.github.io/idealab-data/v1/telarana/sources/'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def extract(raw):
    text = raw.decode('utf8')
    if text.count(MARKER) != 1:
        raise ValueError('Catálogo ambiguo')
    before, data = text.split(MARKER, 1)
    if not before.strip().startswith('/* Catálogo público') or not before.strip().endswith('*/'):
        raise ValueError('Cabecera de catálogo inesperada')
    data = data.strip()
    if not data.endswith(';'):
        raise ValueError('Asignación incompleta')
    rows = json.loads(data[:-1])
    identity = [{key: row[key] for key in IDENTITY_FIELDS} for row in rows]
    encoded = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return rows, hashlib.sha256(encoded).hexdigest()


def fetch(url):
    request = Request(url, headers={'User-Agent': 'IdeaLabDataCheck/1.0'})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError('Respuesta inesperada')
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError('Catálogo demasiado grande')
    return raw


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source-only', action='store_true')
    args = parser.parse_args()
    raw = fetch(SOURCE)
    rows, identity = extract(raw)
    if len(rows) != 74 or identity != BASELINE_IDENTITY:
        raise ValueError('Identidades públicas modificadas: requieren revisión antes de centralizar')
    if args.source_only:
        print('Fuente productora de La Telaraña: 74 identidades comprobadas; distribución central pendiente.')
        return
    manifest = json.loads(fetch(CENTRAL + 'manifest.json'))
    digest, source_sha = manifest.get('sha256', ''), manifest.get('source_sha256', '')
    if (manifest.get('dataset_id') != 'telarana.sources.public' or manifest.get('canonical_source') != SOURCE
            or not re.fullmatch(r'[a-f0-9]{64}', digest) or not re.fullmatch(r'[a-f0-9]{64}', source_sha)
            or manifest.get('snapshot') != 'snapshots/' + digest + '.json'):
        raise ValueError('Manifiesto central inválido')
    source_copy = fetch(CENTRAL + 'source-snapshots/' + source_sha + '.js')
    snapshot = fetch(CENTRAL + manifest['snapshot'])
    if (source_copy != raw or hashlib.sha256(source_copy).hexdigest() != source_sha
            or hashlib.sha256(snapshot).hexdigest() != digest or telarana_hub.extract_source(source_copy) != snapshot):
        raise ValueError('La distribución no coincide con la fuente pública fijada')
    status = json.loads(fetch(CENTRAL + 'health.json'))
    if status.get('source_status') != 'verified' or status.get('sha256') != digest or not status.get('checked_at'):
        raise ValueError('Estado central no verificado')
    print('Distribución central de La Telaraña: 74 fichas y ambas huellas comprobadas.')


if __name__ == '__main__':
    main()
