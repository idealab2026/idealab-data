"""Intercambio acotado de las series históricas de IPC, base 2021.

No recalcula ni altera observaciones y no presupone que se haya validado el
contenido frente a una nueva base del INE.
"""
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import re

SCHEMA = 'idealab.spain.prices.base2021.v1'
INDICATORS = {
    'inflacion_alimentos_media_anual': ('%', 'Alimentos', 'Inflación alimentos media anual', 'Variación de la media anual del IPC de alimentos y bebidas no alcohólicas.', 'Base 2021; grupo ECOICOP 01.'),
    'inflacion_ipc_media_anual': ('%', 'IPC', 'Inflación IPC media anual', 'Variación de la media anual del índice general del IPC.', 'Base 2021.'),
    'ipc_indice_general_media_anual': ('índice base 2021=100', 'IPC', 'IPC índice general media anual', 'Media anual del índice general de precios de consumo.', 'Base 2021.'),
}
FIELDS = {'year','category','subcategory','indicator_id','indicator_name','source','value','source_url','unit','reference_period','frequency','period_type','status','geo_level','geo_name','definition','source_revision_date','notes'}
SENSITIVE = re.compile(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|/Users/|/home/|[A-Za-z]:\\Users\\|gh[pousr]_[A-Za-z0-9]{20,}', re.I)
SOURCE_URL = 'https://ine.es/jaxiT3/Tabla.htm?t=50934'

def validate(rows):
    seen = set()
    by_key = {}
    if not isinstance(rows,list) or not rows: raise ValueError('No hay observaciones')
    for row in rows:
        if not isinstance(row,dict) or set(row) != FIELDS or any(not isinstance(v,str) or len(v)>1500 or SENSITIVE.search(v) for v in row.values()):
            raise ValueError('Fila o campos inválidos')
        spec = INDICATORS.get(row['indicator_id'])
        if (spec is None or (row['unit'],row['subcategory'],row['indicator_name'],row['definition'],row['notes']) != spec
                or row['category'] != 'Precios' or row['source'] != 'INE - IPC tabla 50934' or row['source_url'] != SOURCE_URL
                or row['frequency'] != 'Anual' or row['period_type'] != 'media anual' or row['status'] != 'oficial'
                or row['geo_level'] != 'País' or row['geo_name'] != 'España'
                or not re.fullmatch(r'\d{4}',row['year']) or not 2002 <= int(row['year']) <= 2025
                or row['reference_period'] != row['year']):
            raise ValueError('Serie, periodo o procedencia no admitidos')
        try:
            value = Decimal(row['value'])
            if not value.is_finite() or (row['unit']=='%' and not Decimal('-25') <= value <= Decimal('50')) or (row['unit']!='%' and not Decimal('1') <= value <= Decimal('500')):
                raise ValueError('Valor fuera de ámbito')
            date.fromisoformat(row['source_revision_date'])
        except (InvalidOperation, ValueError) as exc:
            raise ValueError('Valor o fecha inválidos') from exc
        key = (row['indicator_id'],row['year'],row['geo_name'])
        if key in seen: raise ValueError('Observación duplicada')
        seen.add(key); by_key[(row['indicator_id'],int(row['year']))] = value
    if {r['indicator_id'] for r in rows} != set(INDICATORS): raise ValueError('Falta algún indicador')
    for year in sorted(int(r['year']) for r in rows if r['indicator_id']=='inflacion_ipc_media_anual'):
        current=by_key.get(('ipc_indice_general_media_anual',year))
        prior=by_key.get(('ipc_indice_general_media_anual',year-1))
        if current is not None and prior is not None:
            implied=(current/prior-1)*100
            if abs(implied-by_key[('inflacion_ipc_media_anual',year)]) > Decimal('0.12'):
                raise ValueError('Índice y variación no concilian')
    return rows

def extract(csv_text):
    reader=csv.DictReader(io.StringIO(csv_text,newline=''))
    if not reader.fieldnames or len(reader.fieldnames)!=len(FIELDS) or set(reader.fieldnames)!=FIELDS:
        raise ValueError('Columnas inesperadas o duplicadas')
    return validate([r for r in reader if r.get('indicator_id') in INDICATORS])

def encode(records):
    validate(records)
    return (json.dumps({'schema':SCHEMA,'records':records},ensure_ascii=False,separators=(',',':'))+'\n').encode('utf8')

def unique(pairs):
    result={}
    for key,value in pairs:
        if key in result: raise ValueError('Clave JSON duplicada')
        result[key]=value
    return result

def select(producer_csv, central_bytes=None, expected_sha256=None):
    local=extract(producer_csv)
    try:
        if not isinstance(central_bytes,bytes) or not isinstance(expected_sha256,str) or hashlib.sha256(central_bytes).hexdigest()!=expected_sha256:
            raise ValueError('Huella no coincide')
        obj=json.loads(central_bytes,object_pairs_hook=unique)
        if not isinstance(obj,dict) or set(obj)!={'schema','records'} or obj['schema']!=SCHEMA or obj['records']!=local:
            raise ValueError('Datos distintos')
        validate(obj['records'])
        return 'central_verified',obj['records']
    except (ValueError,TypeError,KeyError,UnicodeDecodeError):
        return 'producer_fallback',local
