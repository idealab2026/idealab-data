#!/usr/bin/env python3
"""Contrasta exclusivamente el catálogo ya público servido por el proyecto."""
import hashlib
import json
from urllib.request import HTTPRedirectHandler, Request, build_opener

SOURCE = 'https://idealab2026.github.io/la-telarana/source-catalog-public.js'
MARKER = 'window.IDEA_TELARANA_PUBLIC_SOURCES = '
IDENTITY_FIELDS = ('order', 'title', 'duplicateOf', 'type', 'sourceUrl', 'creator', 'participants')
BASELINE_IDENTITY = '8850e2f6d68b121956eaf3a25a8aac65623371552e64c32d8b12ab5094c5566e'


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


def main():
    request = Request(SOURCE, headers={'User-Agent': 'IdeaLabDataCheck/1.0'})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200 or response.geturl() != SOURCE:
            raise ValueError('Respuesta inesperada')
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError('Catálogo demasiado grande')
    rows, identity = extract(raw)
    if len(rows) != 74 or identity != BASELINE_IDENTITY:
        raise ValueError('Identidades públicas modificadas: requieren revisión antes de centralizar')
    print('Fuente pública de La Telaraña: 74 identidades coinciden con la referencia capturada.')


if __name__ == '__main__':
    main()
