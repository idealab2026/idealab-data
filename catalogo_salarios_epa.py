"""Contrato privado de la captura EPA; cualquier cambio exige revisión."""
import csv
import hashlib
import io
import json
from decimal import Decimal, InvalidOperation

SCHEMA='idealab.spain.wages.epa2024.capture.v1'
SOURCE='https://www.ine.es/dyngs/Prensa/dsEPA2024.htm'
EXPECTED_SHA='e3bc0637df358c31966e74fd3b71673d66d05eedca01719d7d1fa6f6ab584cc2'
MAX_BYTES=1_000_000
FIELDS={'year','category','subcategory','indicator_id','indicator_name','source','value','source_url','unit','reference_period','frequency','period_type','status','geo_level','geo_name','definition','source_revision_date','notes'}
IDS={
 'salario_mediano_mensual_bruto_epa_Total', 'salario_medio_mensual_bruto_epa_Total',
 'salario_medio_mensual_bruto_epa_formacion_Hasta secundaria 1ª etapa',
 'salario_medio_mensual_bruto_epa_formacion_Secundaria 2ª etapa',
 'salario_medio_mensual_bruto_epa_formacion_Superior, incluido doctorado',
}
NOTE='La fecha corresponde a la nota de esta captura, no a la primera disponibilidad histórica de cada valor. reference_period se conserva como fue declarado por el productor.'

def unique(pairs):
    out={}
    for key,value in pairs:
        if key in out: raise ValueError('Clave JSON duplicada')
        out[key]=value
    return out

def validate(rows):
    if not isinstance(rows,list) or len(rows)!=30: raise ValueError('Número de filas inesperado')
    keys=set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!=FIELDS or any(not isinstance(v,str) or len(v)>1500 for v in row.values()):
            raise ValueError('Estructura incorrecta')
        key=(row['indicator_id'],row['year'],row['geo_name'])
        if (row['indicator_id'] not in IDS or row['year'] not in {str(x) for x in range(2019,2025)}
            or row['geo_name']!='España' or row['unit']!='€ bruto mensual'
            or row['reference_period']!='2025' or row['source']!='INE - Decil de salarios del empleo principal. EPA'
            or row['source_url']!='https://ine.es/dyngs/Prensa/dsEPA2024.htm' or key in keys):
            raise ValueError('Identidad, fuente o periodo rechazados')
        keys.add(key)
        try: value=Decimal(row['value'])
        except InvalidOperation as exc: raise ValueError('Número inválido') from exc
        if not value.is_finite() or value<=0: raise ValueError('Valor inválido')
    if len(keys)!=30 or {k[0] for k in keys}!=IDS: raise ValueError('Series incompletas')
    return rows

def encode_csv(raw):
    if not isinstance(raw,bytes) or len(raw)>MAX_BYTES: raise ValueError('Tamaño inválido')
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig'),newline=''))
    if not reader.fieldnames or set(reader.fieldnames)!=FIELDS or len(reader.fieldnames)!=len(FIELDS):
        raise ValueError('Cabeceras incorrectas')
    rows=validate([r for r in reader if r.get('indicator_id') in IDS])
    rows=sorted(rows,key=lambda x:(x['indicator_id'],x['year']))
    doc={'schema':SCHEMA,'primary_source':SOURCE,'primary_snapshot_published_on':'2025-11-14',
         'historical_availability':None,'temporal_note':NOTE,'records':rows}
    result=(json.dumps(doc,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8')
    if hashlib.sha256(result).hexdigest()!=EXPECTED_SHA: raise ValueError('Captura modificada: requiere revisión')
    return result

def verify(raw):
    if not isinstance(raw,bytes) or len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=EXPECTED_SHA:
        raise ValueError('Huella no admitida')
    doc=json.loads(raw,object_pairs_hook=unique)
    if set(doc)!={'schema','primary_source','primary_snapshot_published_on','historical_availability','temporal_note','records'} or (doc['schema'],doc['primary_source'],doc['primary_snapshot_published_on'],doc['historical_availability'],doc['temporal_note'])!=(SCHEMA,SOURCE,'2025-11-14',None,NOTE):
        raise ValueError('Metadatos no admitidos')
    validate(doc['records'])
    return doc
