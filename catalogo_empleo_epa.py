"""Proyección pública acotada de cuatro series anuales EPA del observatorio."""
import csv
import hashlib
import io
import json
from decimal import Decimal, InvalidOperation

SCHEMA='idealab.spain.labour.epa.annual.v1'
EXPECTED_SHA='abbb4f1504005b8f6daef523ab39e3cc78e648355265aa679e0100c617c0501f'
MAX_BYTES=1_000_000
FIELDS={'year','category','subcategory','indicator_id','indicator_name','source','value','source_url','unit','reference_period','frequency','period_type','status','geo_level','geo_name','definition','source_revision_date','notes'}
SOURCES={
 'tasa_actividad':'https://ine.es/jaxiT3/Tabla.htm?t=72978',
 'tasa_empleo':'https://ine.es/jaxiT3/Tabla.htm?t=66031',
 'tasa_desempleo':'https://ine.es/jaxiT3/Tabla.htm?t=66055',
 'tasa_paro_juvenil':'https://ine.es/jaxiT3/Tabla.htm?t=66055',
}
NOTE='Cifras cotejadas con las tablas INE capturadas el 1 de diciembre de 2026. La primera disponibilidad histórica de cada valor no está acreditada.'

def unique(pairs):
 out={}
 for key,value in pairs:
  if key in out:raise ValueError('Clave JSON duplicada')
  out[key]=value
 return out

def validate(rows):
 if not isinstance(rows,list) or len(rows)!=32:raise ValueError('Recuento inesperado')
 keys=set();values={}
 for r in rows:
  if not isinstance(r,dict) or set(r)!=FIELDS or any(not isinstance(v,str) or len(v)>1500 for v in r.values()):raise ValueError('Estructura incorrecta')
  ident=r['indicator_id'];year=r['year'];key=(ident,year,r['geo_name'])
  if (ident not in SOURCES or year not in {str(x) for x in range(2018,2026)} or r['source_url']!=SOURCES.get(ident)
   or r['unit']!='%' or r['reference_period']!=year or r['geo_name']!='España' or r['period_type']!='media anual' or key in keys):
   raise ValueError('Identidad, fuente, periodo o ámbito incompatibles')
  keys.add(key)
  try:value=Decimal(r['value'])
  except InvalidOperation as exc:raise ValueError('Valor no numérico') from exc
  if not value.is_finite() or not 0<=value<=100:raise ValueError('Valor fuera de límites')
  values[(ident,year)]=value
 if len(keys)!=32 or {x[0] for x in keys}!=set(SOURCES):raise ValueError('Faltan series')
 for y in map(str,range(2018,2026)):
  activity=values[('tasa_actividad',y)];employment=values[('tasa_empleo',y)];unemployment=values[('tasa_desempleo',y)]
  if abs(employment-activity*(1-unemployment/100))>Decimal('0.03'):raise ValueError('Tasas no concilian')
 return rows

def encode_csv(raw):
 if not isinstance(raw,bytes) or len(raw)>MAX_BYTES:raise ValueError('Tamaño inválido')
 reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig'),newline=''))
 if not reader.fieldnames or set(reader.fieldnames)!=FIELDS or len(reader.fieldnames)!=len(FIELDS):raise ValueError('Cabeceras incorrectas')
 rows=validate([x for x in reader if x.get('indicator_id') in SOURCES])
 rows.sort(key=lambda x:(x['indicator_id'],x['year']))
 doc={'schema':SCHEMA,'primary_snapshot_checked_on':'2026-12-01','historical_availability':None,'temporal_note':NOTE,'records':rows}
 result=(json.dumps(doc,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8')
 if hashlib.sha256(result).hexdigest()!=EXPECTED_SHA:raise ValueError('Captura modificada: requiere revisión')
 return result

def verify(raw):
 if not isinstance(raw,bytes) or len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=EXPECTED_SHA:raise ValueError('Huella no admitida')
 doc=json.loads(raw,object_pairs_hook=unique)
 if (set(doc)!={'schema','primary_snapshot_checked_on','historical_availability','temporal_note','records'}
  or doc['schema']!=SCHEMA or doc['primary_snapshot_checked_on']!='2026-12-01'
  or doc['historical_availability'] is not None or doc['temporal_note']!=NOTE):raise ValueError('Metadatos no admitidos')
 validate(doc['records']);return doc
