"""Snapshot verificable del catálogo público, sin acceso al registro interno."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

LEGACY_SOURCE = 'https://idealab2026.github.io/la-telarana/source-catalog-public.js'
SOURCE = 'https://idealab2026.github.io/la-telarana/source-catalog-producer.js'
MARKER = 'window.IDEA_TELARANA_PUBLIC_SOURCES = '
SOURCE_COUNT = 99
HEADER = '/* Catálogo público F01–F82 y F92–F108: enlaces, participantes y cobertura textual auditada cuando existe; F83–F91 son libros. Sin transcripciones ni documentos privados. */'
HISTORICAL_HEADERS = {
    '/* Catálogo público F01–F82 y F92–F109: enlaces, participantes y cobertura textual auditada cuando existe; F83–F91 son libros. Sin transcripciones ni documentos privados. */': 100,
    '/* Catálogo público F01–F82 y F92–F103: enlaces, participantes y cobertura textual auditada cuando existe; F83–F91 son libros. Sin transcripciones ni documentos privados. */': 94,
    '/* Catálogo público F01–F82 y F92–F97: enlaces, participantes y cobertura textual auditada cuando existe; F83–F91 son libros. Sin transcripciones ni documentos privados. */': 88,
    '/* Catálogo público F01–F82 y F92–F94: enlaces, participantes y cobertura textual auditada cuando existe; F83–F91 son libros. Sin transcripciones ni documentos privados. */': 85,
    '/* Catálogo público F01–F82 y F92–F93: enlaces, participantes y cobertura textual auditada cuando existe; F83–F91 son libros. Sin transcripciones ni documentos privados. */': 84,
    '/* Catálogo público F01–F82 y F92: enlaces, participantes y cobertura textual auditada cuando existe; F83–F91 son libros. Sin transcripciones ni documentos privados. */': 83,
    '/* Catálogo público F01–F82: enlaces, participantes y cobertura textual auditada cuando existe; sin transcripciones ni documentos privados. */': 82,
    '/* Catálogo público F01–F74: no incluye transcripciones, documentos privados ni URL internas; porcentaje editorial aproximado. */': 74,
    '/* Catálogo público F01–F75: no incluye transcripciones, documentos privados ni URL internas; porcentaje editorial aproximado. */': 75,
}
IDENTITY_FIELDS = ('order', 'title', 'duplicateOf', 'type', 'sourceUrl', 'creator', 'participants')
# F83–F91 corresponden a libros de la Biblioteca; F92–F108 son fuentes
# audiovisuales. Los conjuntos anteriores se aceptan como instantáneas archivadas.
# F104 incluye al presentador Pedro Buerbaum y a ambos invitados.
BASELINE_IDENTITY = '5c94cdd6e2f090f7fc207df4644c5e39693bfd86351d94badf25024bd1681710'
HISTORICAL_IDENTITIES = frozenset({
    '5596a016891eac72c829937bc75d959b359631b8b920cbd346d42905198e82a4',
    '63ac150f964a395ddd30b16b0edcc63e4fb2674098a20d227e5bac91854770a2',
    '01f9fb244456b9bc82f9e8fcdc281ddaab90f7f1e73ce7d192aee11e74f53098',
    'f472ccfd1e9a5bfec17ba26c995d8ee968ba7e80152baebc8cb78a57af46d180',
    '48120e4876a3c2b5ecfaa4ba18e2317e9d59e187d980bbdb24bd0ad370380e55',
    'cb409ffa7ef362db5dc947fda710303fc018f89acf002a8b87ee949afd06e920',
    '097ea11cbf9858ac7944f3c75e1635cb32bba730a1d322063220eaba5362541e',
    'ab473281a4ea6d41d9306a978bed6391d897d1536ba2f90ff19d92b99dce0879',
    '17437174f39b82b87336b03a47830102be69b6080468ccb129ff470c5edb2421',
    '8850e2f6d68b121956eaf3a25a8aac65623371552e64c32d8b12ab5094c5566e',
    '0a1dde7e7fdc92b7516f3444884fcc1716500bedc597624846481de626df5e2a',
})
FIELDS = {'order', 'title', 'duplicateOf', 'type', 'sourceUrl', 'percent', 'percentInherited', 'creator', 'participants', 'progressV2'}
PROGRESS = {'version', 'targetEntities', 'targetStatements', 'targetReferences', 'textCoverage', 'textBasis', 'anchorRecovery', 'closed', 'audioVerified', 'recordedStatements', 'recordedChecks', 'originalUnavailable'}
HOSTS = {'www.youtube.com', 'latramapsoe.es', 'www.whitehouse.gov'}
SENSITIVE = re.compile(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|/Users/|/home/|[A-Za-z]:\\Users\\|gh[pousr]_[A-Za-z0-9]{20,}', re.I)
MAX_BYTES = 2_000_000


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Clave duplicada')
        obj[key] = value
    return obj


def nonfinite(_):
    raise ValueError('Número no finito')


def validate(raw, *, historical=False):
    if len(raw) > MAX_BYTES:
        raise ValueError('Catálogo demasiado grande')
    rows = json.loads(raw, object_pairs_hook=unique, parse_constant=nonfinite)
    allowed_counts = (SOURCE_COUNT, *HISTORICAL_HEADERS.values()) if historical else (SOURCE_COUNT,)
    if not isinstance(rows, list) or len(rows) not in allowed_counts:
        raise ValueError('Número de fuentes requiere revisión')
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != FIELDS:
            raise ValueError('Cambio de contrato de fuente')
        progress = row['progressV2']
        if not isinstance(progress, dict) or set(progress) not in (PROGRESS, PROGRESS | {'strictAudit'}) or progress['version'] != 2:
            raise ValueError('Cambio de contrato de progreso')
        order = row['order']
        if type(order) is not int or order < 1 or order in ids:
            raise ValueError('Identificador duplicado o inválido')
        ids.add(order)
        if any(not isinstance(row[k], str) or not row[k] for k in ('title', 'type')):
            raise ValueError('Texto inválido')
        if row['creator'] is not None and not isinstance(row['creator'], str):
            raise ValueError('Creador inválido')
        if not isinstance(row['participants'], list) or any(not isinstance(p, str) for p in row['participants']):
            raise ValueError('Participantes inválidos')
        strings = [row['title'], row['type'], row['creator'] or '', *row['participants']]
        if any(SENSITIVE.search(s) for s in strings):
            raise ValueError('Posible información privada')
        if row['sourceUrl'] is not None:
            url = urlsplit(row['sourceUrl'])
            if url.scheme != 'https' or url.hostname not in HOSTS or url.username or url.password or url.port:
                raise ValueError('URL de fuente no admitida')
        if type(row['percent']) not in (int, float) or not 0 <= row['percent'] <= 100 or type(row['percentInherited']) is not bool:
            raise ValueError('Avance inválido')
        if row['duplicateOf'] is not None and (type(row['duplicateOf']) is not int or row['duplicateOf'] < 1):
            raise ValueError('Duplicado inválido')
        for name in ('targetEntities', 'targetStatements', 'targetReferences', 'recordedStatements', 'recordedChecks'):
            if type(progress[name]) is not int or progress[name] < 0:
                raise ValueError('Conteo inválido')
        for name in ('closed', 'audioVerified', 'originalUnavailable'):
            if type(progress[name]) is not bool:
                raise ValueError('Estado inválido')
        if progress['textBasis'] not in (None, 'caption_segments', 'characters'):
            raise ValueError('Procedencia textual no admitida')
        if progress['textCoverage'] is not None and (type(progress['textCoverage']) not in (int, float) or not 0 <= progress['textCoverage'] <= 100):
            raise ValueError('Cobertura inválida')
        audit = progress.get('strictAudit')
        if 'strictAudit' in progress:
            keys = {'active', 'reviewedSegments', 'totalSegments', 'complete'}
            if not isinstance(audit, dict) or set(audit) != keys or audit['active'] is not True or type(audit['complete']) is not bool:
                raise ValueError('Auditoría estricta inválida')
            reviewed, total = audit['reviewedSegments'], audit['totalSegments']
            if type(reviewed) is not int or type(total) is not int or total <= 0 or not 0 <= reviewed <= total:
                raise ValueError('Tramos inválidos')
            # Misma regla que JavaScript Math.round, evitando redondeo bancario de Python.
            expected = (20000 * reviewed + total) // (2 * total) / 100
            if progress['textBasis'] != 'caption_segments' or progress['textCoverage'] != expected:
                raise ValueError('Cobertura estricta incoherente')
            if audit['complete'] and not (reviewed == total and progress['closed'] and progress['audioVerified']):
                raise ValueError('Cierre estricto sin audio o cobertura')
        anchor = progress['anchorRecovery']
        if anchor is not None:
            base = {'total', 'unique', 'ambiguous', 'missing'}
            if not isinstance(anchor, dict) or set(anchor) not in (base, base | {'sharedAnchorRecords', 'anchoredRecords'}) or any(type(v) is not int or v < 0 for v in anchor.values()):
                raise ValueError('Anclas inválidas')
            shared = anchor.get('sharedAnchorRecords', 0)
            if anchor['unique'] + shared + anchor['ambiguous'] + anchor['missing'] != anchor['total'] or ('anchoredRecords' in anchor and anchor['anchoredRecords'] != anchor['unique'] + shared):
                raise ValueError('Recuento de anclas incoherente')
    if any(row['duplicateOf'] is not None and (row['duplicateOf'] not in ids or row['duplicateOf'] == row['order']) for row in rows):
        raise ValueError('Referencia duplicada inválida')
    identity = [{key: row[key] for key in IDENTITY_FIELDS} for row in rows]
    encoded = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    digest = hashlib.sha256(encoded).hexdigest()
    if digest != BASELINE_IDENTITY and not (historical and digest in HISTORICAL_IDENTITIES):
        raise ValueError('Las identidades públicas requieren revisión')
    return rows


def snapshot(raw, root, retrieved_at=None, source_raw=None):
    rows = validate(raw)
    digest = hashlib.sha256(raw).hexdigest()
    root = Path(root)
    target = root / 'snapshots' / (digest + '.json')
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.read_bytes() != raw:
        raise ValueError('Snapshot existente alterado')
    if not target.exists():
        atomic_write(target, raw)
    source_sha = hashlib.sha256(source_raw).hexdigest() if source_raw is not None else None
    if source_raw is not None:
        if extract_source(source_raw) != raw:
            raise ValueError('La transformación no corresponde al origen')
        source_path = root / 'source-snapshots' / (source_sha + '.js')
        if source_path.exists() and source_path.read_bytes() != source_raw:
            raise ValueError('Fuente histórica alterada')
        if not source_path.exists():
            atomic_write(source_path, source_raw)
    manifest = {'schema': 'idealab.dataset.snapshot.v1', 'dataset_id': 'telarana.sources.public', 'owner_project': 'La Telaraña', 'license': None, 'canonical_source': SOURCE, 'source_sha256': source_sha, 'source_available_at': None, 'retrieved_at': retrieved_at, 'sha256': digest, 'snapshot': 'snapshots/' + digest + '.json', 'records': len(rows)}
    existing = root / 'manifest.json'
    if existing.exists():
        old, _ = read_snapshot(root)
        if old['sha256'] == digest and old['source_sha256'] == source_sha and old['canonical_source'] == SOURCE:
            return old, False
    atomic_write(existing, (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode())
    return manifest, True


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.pending-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_snapshot(root):
    root = Path(root)
    manifest = json.loads((root / 'manifest.json').read_bytes(), object_pairs_hook=unique, parse_constant=nonfinite)
    digest = manifest.get('sha256', '')
    if (manifest.get('schema') != 'idealab.dataset.snapshot.v1' or manifest.get('dataset_id') != 'telarana.sources.public'
            or manifest.get('owner_project') != 'La Telaraña' or manifest.get('canonical_source') not in {SOURCE, LEGACY_SOURCE}
            or 'license' not in manifest or manifest['license'] is not None
            or not isinstance(digest, str) or not re.fullmatch(r'[a-f0-9]{64}', digest)
            or manifest.get('snapshot') != 'snapshots/' + digest + '.json'):
        raise ValueError('Manifiesto no válido')
    raw = (root / manifest['snapshot']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('Snapshot alterado')
    rows = validate(raw, historical=True)
    source_sha = manifest.get('source_sha256')
    if source_sha is not None:
        if not isinstance(source_sha, str) or not re.fullmatch(r'[a-f0-9]{64}', source_sha):
            raise ValueError('Huella de origen no válida')
        source_raw = (root / 'source-snapshots' / (source_sha + '.js')).read_bytes()
        if hashlib.sha256(source_raw).hexdigest() != source_sha or extract_source(source_raw, historical=True) != raw:
            raise ValueError('Origen histórico alterado')
    if type(manifest.get('records')) is not int or manifest['records'] != len(rows):
        raise ValueError('Conteo no válido')
    return manifest, rows


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def extract_source(raw, *, historical=False):
    if len(raw) > MAX_BYTES:
        raise ValueError('Origen demasiado grande')
    text = raw.decode('utf8')
    if text.count(MARKER) != 1:
        raise ValueError('Asignación ambigua')
    before, data = text.split(MARKER, 1)
    header = before.strip()
    allowed_headers = HISTORICAL_HEADERS if historical else {}
    expected_count = SOURCE_COUNT if header == HEADER else allowed_headers.get(header)
    if expected_count is None:
        raise ValueError('Cabecera de origen no admitida')
    data = data.strip()
    if not data.endswith(';'):
        raise ValueError('Asignación incompleta')
    extracted = (data[:-1].rstrip() + '\n').encode()
    rows = validate(extracted, historical=historical)
    if len(rows) != expected_count:
        raise ValueError('Cabecera y número de fuentes no coinciden')
    return extracted


def fetch():
    request = Request(SOURCE, headers={'User-Agent': 'IdeaLabDataHub/1.0', 'Accept': 'application/json'})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200 or response.geturl() != SOURCE:
            raise ValueError('Respuesta inesperada')
        return response.read(MAX_BYTES + 1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('--input', type=Path)
    args = parser.parse_args()
    source_raw = args.input.read_bytes() if args.input else fetch()
    raw = extract_source(source_raw)
    retrieved_at = None if args.input else datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    manifest, changed = snapshot(raw, args.output, retrieved_at, source_raw)
    if not args.input:
        status = {'checked_at': retrieved_at, 'source_status': 'verified', 'sha256': manifest['sha256']}
        atomic_write(args.output / 'health.json', (json.dumps(status, ensure_ascii=False, indent=2) + '\n').encode())
    print(json.dumps({'changed': changed, 'sha256': manifest['sha256'], 'records': manifest['records']}))
