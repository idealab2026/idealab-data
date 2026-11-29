import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import population_hub as hub

def encode(records):
    return (json.dumps({'schema': hub.SCHEMA, 'records': records}, ensure_ascii=False, separators=(',', ':')) + '\n').encode()

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        common = {'year':'2025', 'category':'Demografía', 'subcategory':'Población', 'source':'INE de prueba', 'source_url':'https://ine.es/jaxiT3/Tabla.htm?t=56934', 'reference_period':'2025', 'frequency':'Anual', 'period_type':'1 de enero', 'geo_level':'País', 'geo_name':'España', 'definition':'Definición de prueba', 'source_revision_date':'2026-01-01', 'notes':''}
        self.records = [dict(common, indicator_id='poblacion_residente', indicator_name='Población', value='49000000', unit='personas', status='oficial'), dict(common, indicator_id='crecimiento_poblacion', indicator_name='Crecimiento', value='0.50', unit='%', status='calculado')]
        self.raw = encode(self.records)
        self.patch = patch.object(hub, 'INITIAL_SHA256', hashlib.sha256(self.raw).hexdigest())
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def additions(self):
        values = {'year':'2026', 'reference_period':'2026', 'source':hub.AUTO_SOURCE, 'source_url':hub.AUTO_URL}
        return [dict(self.records[0], **values, value='49245000', status='provisional', notes=hub.AUTO_NOTES['poblacion_residente'], indicator_name=hub.AUTO_NAMES['poblacion_residente'], definition=hub.AUTO_DEFINITIONS['poblacion_residente']), dict(self.records[1], **values, value='0.50', notes=hub.AUTO_NOTES['crecimiento_poblacion'], indicator_name=hub.AUTO_NAMES['crecimiento_poblacion'], definition=hub.AUTO_DEFINITIONS['crecimiento_poblacion'])]

    def test_initial_roundtrip_and_idempotence(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest, changed = hub.ingest(self.raw, directory, '2026-11-29T00:00:00Z')
            self.assertTrue(changed)
            self.assertEqual(hub.read_snapshot(directory)[1]['records'], self.records)
            self.assertIsNone(manifest['license'])
            self.assertFalse(hub.ingest(self.raw, directory, '2026-11-30T00:00:00Z')[1])

    def test_change_and_removal_are_quarantined(self):
        with tempfile.TemporaryDirectory() as directory:
            old, _ = hub.ingest(self.raw, directory, '2026-11-29T00:00:00Z')
            changed = [dict(r) for r in self.records]
            changed[0]['value'] = '49000001'
            with self.assertRaisesRegex(ValueError, 'Revisión'):
                hub.ingest(encode(changed), directory, '2026-11-30T00:00:00Z')
            removed = self.records + self.additions()
            hub.ingest(encode(removed), directory, '2026-11-30T00:00:00Z')
            with self.assertRaisesRegex(ValueError, 'Revisión'):
                hub.ingest(self.raw, directory, '2026-12-01T00:00:00Z')
            self.assertEqual(hub.read_snapshot(directory)[1]['records'], removed)

    def test_new_observation_preserves_existing(self):
        with tempfile.TemporaryDirectory() as directory:
            hub.ingest(self.raw, directory, '2026-11-29T00:00:00Z')
            rows = self.additions()
            latest = encode(self.records + rows)
            manifest, changed = hub.ingest(latest, directory, '2026-11-30T00:00:00Z')
            self.assertTrue(changed)
            self.assertEqual(manifest['records'], len(self.records) + 2)
            self.assertEqual(hub.read_snapshot(directory)[1]['records'][:-2], self.records)

    def test_unpaired_or_inconsistent_new_values_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            hub.ingest(self.raw, directory, '2026-11-29T00:00:00Z')
            rows = self.additions()
            with self.assertRaisesRegex(ValueError, 'pareja'):
                hub.ingest(encode(self.records + rows[:1]), directory, '2026-11-30T00:00:00Z')
            rows[1]['value'] = '3.00'
            with self.assertRaisesRegex(ValueError, 'concilia'):
                hub.ingest(encode(self.records + rows), directory, '2026-11-30T00:00:00Z')
            rows[1]['value'] = '0.50'
            rows[1]['definition'] = rows[0]['definition']
            with self.assertRaisesRegex(ValueError, 'Metadatos'):
                hub.ingest(encode(self.records + rows), directory, '2026-11-30T00:00:00Z')

    def test_initial_gate_and_malicious_data(self):
        modified = [dict(r) for r in self.records]
        modified[0]['notes'] = 'contacto: alguien@example.com'
        with self.assertRaises(ValueError):
            hub.validate(encode(modified))
        with self.assertRaises(ValueError):
            hub.validate(b'{"schema":"x","schema":"y","records":[]}')
        with tempfile.TemporaryDirectory() as directory:
            modified[0]['notes'] = 'texto alterado'
            with self.assertRaisesRegex(ValueError, 'inicial'):
                hub.ingest(encode(modified), directory, '2026-11-29T00:00:00Z')

    def test_tampered_snapshot_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest, _ = hub.ingest(self.raw, directory, '2026-11-29T00:00:00Z')
            (Path(directory) / manifest['snapshot']).write_bytes(b'{}')
            with self.assertRaises(ValueError):
                hub.read_snapshot(directory)

if __name__ == '__main__':
    unittest.main()
