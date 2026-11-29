#!/usr/bin/env python3
"""Comprueba desde HTTP la distribución publicada y su fuente fijada."""
import hashlib
import json
import re
import sqlite3
import tempfile
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

BASE = 'https://idealab2026.github.io/idealab-data/v1/midas/coverage/'
ORIGIN = 'https://raw.githubusercontent.com/idealab2026/laboratorio-cuantitativo/{}/data/competition-roster.json'
MAX = 3_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def get(url):
    with build_opener(NoRedirect()).open(Request(url, headers={'User-Agent': 'IdeaLabDataCheck/1.0'}), timeout=20) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError('Respuesta HTTP inesperada')
        content = response.read(MAX + 1)
        if len(content) > MAX:
            raise ValueError('Respuesta demasiado grande')
        return content


def main():
    manifest = json.loads(get(BASE + 'manifest.json'))
    digest, revision = manifest['sha256'], manifest['source_revision']
    if (manifest['dataset_id'] != 'midas.algorithms.coverage' or not re.fullmatch(r'[a-f0-9]{64}', digest)
            or not re.fullmatch(r'[a-f0-9]{40}', revision) or manifest['snapshot'] != 'snapshots/' + digest + '.json'):
        raise ValueError('Identidad o ruta del manifiesto inválidas')
    snapshot = get(BASE + manifest['snapshot'])
    if hashlib.sha256(snapshot).hexdigest() != digest or snapshot != get(ORIGIN.format(revision)):
        raise ValueError('El snapshot no coincide con su huella y origen fijado')
    records = json.loads(snapshot)['entries']
    if len(records) != manifest['records']:
        raise ValueError('Conteo divergente')
    status = json.loads(get(BASE + 'health.json'))
    if status['source_status'] != 'verified' or status['sha256'] != digest or not status.get('checked_at'):
        raise ValueError('Estado de actualización inválido')
    with tempfile.TemporaryDirectory() as tmp:
        dbpath = Path(tmp) / 'catalog.sqlite'
        dbpath.write_bytes(get(BASE + 'catalog.sqlite'))
        with sqlite3.connect(dbpath) as db:
            actual = db.execute('SELECT id,name,group_name,record_status,activity FROM algorithms ORDER BY id').fetchall()
            expected = sorted((r['slot'], r['name'], r['group'], r['record_status'], r['activity']) for r in records)
            if actual != expected or db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Índice SQLite no conciliado')
    print(f'HTTP verificado: {len(records)} registros, origen {revision}, SHA-256 {digest}')


if __name__ == '__main__':
    main()
