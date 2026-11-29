"""Prototipo privado: instantánea verificable de población pública de España."""
import argparse
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SOURCE = 'https://idealab2026.github.io/dashboard-gobierno/data/public-population.json'
INITIAL_SHA256 = 'd2723ac9491355e4cd1b7579ccf3bb2e306fc02b229e11043bfd32cf431678ed'
SCHEMA = 'idealab.spain.population.v1'
FIELDS = {'year', 'category', 'subcategory', 'indicator_id', 'indicator_name', 'source', 'value', 'source_url', 'unit', 'reference_period', 'frequency', 'period_type', 'status', 'geo_level', 'geo_name', 'definition', 'source_revision_date', 'notes'}
SENSITIVE = re.compile(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|/Users/|/home/|[A-Za-z]:\\Users\\|gh[pousr]_[A-Za-z0-9]{20,}', re.I)
MAX_BYTES = 1_000_000
AUTO_SOURCE = 'INE · ECP320 (serie nacional, 1 de enero)'
AUTO_URL = 'https://ine.es/jaxiT3/Tabla.htm?t=56934'
AUTO_NOTES = {'poblacion_residente': 'Valor de 1 de enero obtenido automáticamente del INE. Estado de revisión provisional hasta confirmación explícita del INE.', 'crecimiento_poblacion': 'Variación calculada sobre población de 1 de enero obtenida del INE; el dato base es provisional.'}
AUTO_DEFINITIONS = {'poblacion_residente': 'Población residente total a 1 de enero.', 'crecimiento_poblacion': 'Variación porcentual interanual de población residente a 1 de enero.'}
AUTO_NAMES = {'poblacion_residente': 'Población residente', 'crecimiento_poblacion': 'Crecimiento población'}

def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Clave JSON duplicada')
        result[key] = value
    return result

def validate(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError('Catálogo demasiado grande')
    obj = json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Número no finito')))
    if not isinstance(obj, dict) or set(obj) != {'schema', 'records'} or obj['schema'] != SCHEMA or not isinstance(obj['records'], list):
        raise ValueError('Contrato de origen inválido')
    seen = set()
    for row in obj['records']:
        if not isinstance(row, dict) or set(row) != FIELDS or any(not isinstance(v, str) or len(v) > 1500 or SENSITIVE.search(v) for v in row.values()):
            raise ValueError('Campos o contenido no admitidos')
        indicator = row['indicator_id']
        expected_unit = {'poblacion_residente': 'personas', 'crecimiento_poblacion': '%'}.get(indicator)
        url = urlsplit(row['source_url'])
        if (expected_unit is None or row['unit'] != expected_unit or row['geo_level'] != 'País' or row['geo_name'] != 'España'
                or row['period_type'] != '1 de enero' or row['frequency'] != 'Anual' or not row['year'].isdigit()
                or row['category'] != 'Demografía' or row['subcategory'] != 'Población'
                or row['reference_period'] != row['year'] or row['status'] not in {'oficial', 'provisional', 'calculado'}
                or not 1971 <= int(row['year']) <= datetime.now(timezone.utc).year + 1
                or (indicator == 'crecimiento_poblacion' and row['status'] != 'calculado')
                or (indicator == 'poblacion_residente' and row['status'] not in {'oficial', 'provisional'})
                or not row['source'] or url.scheme != 'https' or url.hostname not in {'ine.es', 'www.ine.es'} or url.username or url.password or url.port
                or url.path not in {'/jaxiT3/Tabla.htm', '/consul/serie.do'}):
            raise ValueError('Identidad, ámbito o procedencia no admitidos')
        try:
            value = Decimal(row['value'])
            if not value.is_finite() or (indicator == 'poblacion_residente' and (not 20_000_000 < value < 80_000_000 or value != value.to_integral_value())) or (indicator == 'crecimiento_poblacion' and not -8 <= value <= 8):
                raise ValueError('Valor inválido')
            date.fromisoformat(row['source_revision_date'])
        except (InvalidOperation, ValueError) as exc:
            raise ValueError('Valor inválido') from exc
        key = (indicator, row['year'], row['geo_name'])
        if key in seen:
            raise ValueError('Observación duplicada')
        seen.add(key)
    if {r['indicator_id'] for r in obj['records']} != {'poblacion_residente', 'crecimiento_poblacion'}:
        raise ValueError('Indicadores incompletos')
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
        if os.path.exists(name):
            os.unlink(name)

def read_snapshot(root):
    root = Path(root)
    manifest = json.loads((root / 'manifest.json').read_bytes(), object_pairs_hook=unique)
    digest = manifest.get('sha256', '')
    if (manifest.get('schema') != 'idealab.dataset.snapshot.v1' or manifest.get('dataset_id') != 'spain.population.public'
            or manifest.get('owner_project') != 'España en Datos' or manifest.get('canonical_source') != SOURCE
            or manifest.get('license', 'missing') is not None or not re.fullmatch(r'[a-f0-9]{64}', digest)
            or manifest.get('snapshot') != 'snapshots/' + digest + '.json'):
        raise ValueError('Manifiesto inválido')
    raw = (root / manifest['snapshot']).read_bytes()
    obj = validate(raw)
    if hashlib.sha256(raw).hexdigest() != digest or type(manifest.get('records')) is not int or manifest['records'] != len(obj['records']):
        raise ValueError('Snapshot alterado')
    return manifest, obj

def ingest(raw, root, retrieved_at):
    obj = validate(raw)
    root = Path(root)
    digest = hashlib.sha256(raw).hexdigest()
    current = root / 'manifest.json'
    if current.exists():
        previous, old = read_snapshot(root)
        if previous['sha256'] == digest:
            return previous, False
        fresh = {(r['indicator_id'], r['year'], r['geo_name']): r for r in obj['records']}
        prior = {(r['indicator_id'], r['year'], r['geo_name']): r for r in old['records']}
        if any(fresh.get(key) != row for key, row in prior.items()):
            raise ValueError('Revisión o retirada de una observación histórica: requiere revisión')
        additions = [row for key, row in fresh.items() if key not in prior]
        years = {int(row['year']) for row in additions}
        last_year = max(int(row['year']) for row in old['records'])
        if years and (len(years) > 3 or sorted(years) != list(range(last_year + 1, max(years) + 1))):
            raise ValueError('Nuevos años discontinuos requieren revisión')
        for row in additions:
            indicator = row['indicator_id']
            if (row['source'] != AUTO_SOURCE or row['source_url'] != AUTO_URL or row['notes'] != AUTO_NOTES[indicator]
                    or row['definition'] != AUTO_DEFINITIONS[indicator] or row['indicator_name'] != AUTO_NAMES[indicator]
                    or (indicator == 'poblacion_residente' and row['status'] != 'provisional')):
                raise ValueError('Metadatos nuevos requieren revisión')
        for year in years:
            new_pop = fresh.get(('poblacion_residente', str(year), 'España'))
            growth = fresh.get(('crecimiento_poblacion', str(year), 'España'))
            prior_pop = fresh.get(('poblacion_residente', str(year - 1), 'España'))
            if not new_pop or not growth or not prior_pop:
                raise ValueError('Falta pareja anual o población precedente')
            calculated = (Decimal(new_pop['value']) / Decimal(prior_pop['value']) - 1) * 100
            if abs(Decimal(growth['value']) - calculated) > Decimal('0.011'):
                raise ValueError('El crecimiento no concilia con la población')
    elif digest != INITIAL_SHA256:
        raise ValueError('La instantánea inicial requiere revisión')
    target = root / 'snapshots' / (digest + '.json')
    if target.exists() and target.read_bytes() != raw:
        raise ValueError('Snapshot histórico alterado')
    if not target.exists():
        atomic_write(target, raw)
    manifest = {'schema': 'idealab.dataset.snapshot.v1', 'dataset_id': 'spain.population.public', 'owner_project': 'España en Datos', 'license': None, 'canonical_source': SOURCE, 'source_available_at': None, 'retrieved_at': retrieved_at, 'sha256': digest, 'snapshot': 'snapshots/' + digest + '.json', 'records': len(obj['records']), 'source_schema': SCHEMA}
    atomic_write(current, (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode())
    return manifest, True

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def fetch():
    request = Request(SOURCE, headers={'User-Agent': 'IdeaLabDataHub/1.0', 'Accept': 'application/json'})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200 or response.geturl() != SOURCE:
            raise ValueError('Origen HTTP inesperado')
        return response.read(MAX_BYTES + 1)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    now = datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    manifest, changed = ingest(fetch(), args.output, now)
    atomic_write(args.output / 'health.json', (json.dumps({'checked_at': now, 'source_status': 'available'}, indent=2) + '\n').encode())
    print('Población pública:', manifest['records'], 'observaciones, cambio:', changed)

if __name__ == '__main__':
    main()
