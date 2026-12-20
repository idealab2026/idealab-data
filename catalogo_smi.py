"""Captura pública acotada del SMI de cierre de 2018–2026 y su procedencia."""
import csv
import hashlib
import io
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

SCHEMA='idealab.spain.minimum-wage.smi.annual.v1'
PROVENANCE_SHA='8138358ca5f0c9a59a2234d5fcb2b7ff60126582e2da158188a4406d0f60e826'
EXPECTED_SHA='79ad109f93e0bdbb70252dce0f0101132bb9859434bf56d329c1400ec8dbb8a8'
MAX_BYTES=1_000_000
PROVENANCE=Path(__file__).with_name('smi_public_provenance.json')
IDS={'smi_anual_14_pagas_Total','smi_mensual_14_pagas_Total'}
YEARS={str(y) for y in range(2018,2027)}
FIELDS={'year','category','subcategory','indicator_id','indicator_name','source','value','source_url','unit','reference_period','frequency','period_type','status','geo_level','geo_name','definition','source_revision_date','notes'}

def unique(pairs):
 out={}
 for key,value in pairs:
  if key in out:raise ValueError('Clave JSON duplicada')
  out[key]=value
 return out

def provenance():
 raw=PROVENANCE.read_bytes()
 if len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=PROVENANCE_SHA:raise ValueError('Procedencia modificada: requiere revisión')
 doc=json.loads(raw,object_pairs_hook=unique)
 if doc.get('schema')!='idealab.spain.minimum-wage.provenance.v1' or doc.get('historical_availability','missing') is not None:
  raise ValueError('Procedencia inválida')
 return doc

def validate(rows):
 if not isinstance(rows,list) or len(rows)!=18:raise ValueError('Recuento inesperado')
 keys=set();values={}
 for row in rows:
  if not isinstance(row,dict) or set(row)!=FIELDS or any(not isinstance(v,str) or len(v)>1500 for v in row.values()):raise ValueError('Estructura incorrecta')
  ident=row['indicator_id'];year=row['year'];key=(ident,year,row['geo_name'])
  if (ident not in IDS or year not in YEARS or row['geo_name']!='España' or row['geo_level']!='country' or
      row['period_type']!='legal_rate' or row['frequency']!='annual' or
      row['reference_period']!=('1900' if int(year)<=2024 else year) or key in keys):raise ValueError('Identidad o periodo incorrecto')
  if year=='2021' and ('septiembre de 2021' not in row['notes'] or '950 euros/mes' not in row['notes']):raise ValueError('Falta contexto de 2021')
  try:value=Decimal(row['value'])
  except InvalidOperation as exc:raise ValueError('Valor no numérico') from exc
  if not value.is_finite() or value<=0:raise ValueError('Valor inválido')
  keys.add(key);values[(ident,year)]=value
 if {(i,y) for i,y,_ in keys}!={(i,y) for i in IDS for y in YEARS}:raise ValueError('Series incompletas')
 for year in YEARS:
  if values[('smi_anual_14_pagas_Total',year)]!=14*values[('smi_mensual_14_pagas_Total',year)]:raise ValueError('Cuantías no concilian')
 return rows

def build(raw):
 if not isinstance(raw,bytes) or len(raw)>MAX_BYTES:raise ValueError('Tamaño inválido')
 reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig'),newline=''))
 if not reader.fieldnames or set(reader.fieldnames)!=FIELDS or len(reader.fieldnames)!=len(FIELDS):raise ValueError('Cabeceras incorrectas')
 rows=validate([row for row in reader if row.get('indicator_id') in IDS]);rows.sort(key=lambda r:(r['indicator_id'],r['year']))
 doc={'schema':SCHEMA,'provenance':provenance(),'records':rows}
 return (json.dumps(doc,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8')

def encode_csv(raw):
 result=build(raw)
 if hashlib.sha256(result).hexdigest()!=EXPECTED_SHA:raise ValueError('Captura modificada: requiere revisión')
 return result

def verify(raw):
 if not isinstance(raw,bytes) or len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=EXPECTED_SHA:raise ValueError('Huella no admitida')
 doc=json.loads(raw,object_pairs_hook=unique)
 if set(doc)!={'schema','provenance','records'} or doc['schema']!=SCHEMA or doc['provenance']!=provenance():raise ValueError('Contexto no admitido')
 validate(doc['records']);return doc

def select(source,central_bytes=None,expected_sha256=None):
 """El origen prevalece salvo coincidencia exacta con una copia central verificada."""
 local=encode_csv(source.encode('utf-8'));doc=verify(local)
 try:
  if not isinstance(central_bytes,bytes) or expected_sha256!=EXPECTED_SHA or central_bytes!=local:raise ValueError('Copia central distinta')
  return 'central_verified',verify(central_bytes)['records']
 except (ValueError,TypeError,KeyError,UnicodeDecodeError):return 'producer_fallback',doc['records']
