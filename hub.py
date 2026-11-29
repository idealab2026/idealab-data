#!/usr/bin/env python3
"""Piloto local: snapshot inmutable y manifiesto del catálogo público MIDAS."""
import argparse
from collections import Counter
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

SOURCE = "https://raw.githubusercontent.com/idealab2026/laboratorio-cuantitativo/main/data/competition-roster.json"
COMMIT_SOURCE = "https://api.github.com/repos/idealab2026/laboratorio-cuantitativo/commits/main"
PINNED_SOURCE = "https://raw.githubusercontent.com/idealab2026/laboratorio-cuantitativo/{revision}/data/competition-roster.json"
MAX_BYTES = 2_000_000
SCHEMA = "idea_lab_strategy_coverage_v1"
NOTICE = "Functional slots only. No live ledger, trade, prices, inferred returns or imported private research history."
ROW_FIELDS = {"slot", "group", "name", "record_status", "activity", "currency", "first_session", "last_session", "initial_capital", "last_equity", "return_pct", "day_return_pct", "risk", "positions", "pending_orders", "history", "comparison"}
EMPTY_FIELDS = ("currency", "first_session", "last_session", "initial_capital", "last_equity", "return_pct", "day_return_pct", "positions", "pending_orders")
PRIVATE_TEXT = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|/Users/|/home/|[A-Za-z]:\\Users\\|gh[pousr]_[A-Za-z0-9]{20,}", re.IGNORECASE)


class InvalidSource(ValueError):
    pass


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidSource("Clave JSON duplicada")
        result[key] = value
    return result


def _invalid_constant(value):
    raise InvalidSource("Número JSON no finito: " + value)


def validate(raw):
    if len(raw) > MAX_BYTES:
        raise InvalidSource("El catálogo supera el tamaño permitido")
    try:
        obj = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    except (ValueError, UnicodeDecodeError) as exc:
        raise InvalidSource("JSON inválido") from exc
    if (not isinstance(obj, dict) or obj.get("schema") != SCHEMA
            or obj.get("data_class") != "institutional_registry_without_market_results"
            or set(obj) != {"schema", "data_class", "notice", "expected", "entries"}):
        raise InvalidSource("Esquema de origen no admitido")
    if obj.get("notice") != NOTICE or PRIVATE_TEXT.search(obj["notice"]):
        raise InvalidSource("Aviso no válido o con información no admitida")
    rows, expected = obj.get("entries"), obj.get("expected")
    if not isinstance(rows, list) or type(expected) is not int or expected != 64 or len(rows) != 64:
        raise InvalidSource("Número de registros incorrecto")
    ids = set()
    groups = Counter()
    for row in rows:
        if not isinstance(row, dict) or set(row) != ROW_FIELDS:
            raise InvalidSource("Registro no válido")
        slot = row.get("slot")
        if not isinstance(slot, str) or not re.fullmatch(r"IL-\d{3}", slot) or slot in ids:
            raise InvalidSource("Identificador ausente, inválido o duplicado")
        ids.add(slot)
        if any(not isinstance(row.get(k), str) or not row[k].strip() for k in ("name", "group", "record_status", "activity")):
            raise InvalidSource("Faltan campos de catálogo")
        if (not 2 <= len(row["name"]) <= 100 or not 2 <= len(row["group"]) <= 100
                or row["record_status"] != "not_migrated" or row["activity"] != "unavailable"):
            raise InvalidSource("Estado o identidad ajenos al contrato admitido")
        groups[row["group"]] += 1
        if any(PRIVATE_TEXT.search(row[k]) for k in ("name", "group", "record_status", "activity")):
            raise InvalidSource("Posible dato no publicable")
        comparison = row["comparison"]
        if (any(row.get(k) is not None for k in EMPTY_FIELDS) or row["history"] != []
                or row["risk"] != {"volatility_pct": None, "max_drawdown_pct": None, "sharpe_0rf": None}
                or not isinstance(comparison, dict) or set(comparison) != {"eligible", "universe_id"}
                or comparison["eligible"] is not False or comparison["universe_id"] is not None):
            raise InvalidSource("El registro ya no es un catálogo sin resultados; requiere revisión")
    if sorted(groups.values()) != sorted([9, 9, 9, 9, 1, 1, 1, 2, 2, 1, 4, 16]):
        raise InvalidSource("Cobertura por familia incompatible con el consumidor")
    return obj


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def ingest(raw, root, retrieved_at, source_revision=None):
    """Valida antes de publicar; jamás modifica un snapshot existente."""
    obj = validate(raw)
    if source_revision is not None and not re.fullmatch(r"[a-f0-9]{40}", source_revision):
        raise InvalidSource("Revisión Git no válida")
    digest = hashlib.sha256(raw).hexdigest()
    root = Path(root)
    snapshot = root / "snapshots" / f"{digest}.json"
    if snapshot.exists():
        if snapshot.read_bytes() != raw:
            raise InvalidSource("El snapshot existente no coincide con su huella")
    else:
        atomic_write(snapshot, raw)
    manifest_path = root / "manifest.json"
    if manifest_path.exists():
        old, _ = read_snapshot(root)
        if old.get("sha256") == digest:
            return old, False
    manifest = {
        "schema": "idealab.dataset.snapshot.v1",
        "dataset_id": "midas.algorithms.coverage",
        "owner_project": "MIDAS",
        "license": None,
        "canonical_source": SOURCE,
        "source_revision": source_revision,
        "source_available_at": None,
        "retrieved_at": retrieved_at,
        "sha256": digest,
        "snapshot": f"snapshots/{digest}.json",
        "records": len(obj["entries"]),
        "source_schema": SCHEMA,
        "scope": "Catálogo de cobertura; no es una clasificación de rentabilidad ni un diario de operaciones.",
    }
    atomic_write(manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode())
    return manifest, True


def read_snapshot(root):
    """Lectura determinista, con comprobación de integridad antes de entregar datos."""
    root = Path(root)
    m = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if (not isinstance(m, dict) or m.get("schema") != "idealab.dataset.snapshot.v1"
            or m.get("dataset_id") != "midas.algorithms.coverage" or m.get("owner_project") != "MIDAS"
            or m.get("canonical_source") != SOURCE or m.get("source_schema") != SCHEMA
            or "license" not in m or m["license"] is not None
            or type(m.get("records")) is not int):
        raise InvalidSource("Identidad o procedencia del manifiesto inválida")
    digest = m.get("sha256", "")
    if not re.fullmatch(r"[a-f0-9]{64}", digest) or m.get("snapshot") != f"snapshots/{digest}.json":
        raise InvalidSource("Manifiesto inválido")
    raw = (root / m["snapshot"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise InvalidSource("Snapshot alterado")
    data = validate(raw)
    if m.get("records") != len(data["entries"]):
        raise InvalidSource("Conteo del manifiesto inválido")
    return m, data


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch_fixed(url):
    request = Request(url, headers={"User-Agent": "IdeaLabDataHub/1.0", "Accept": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200 or response.geturl() != url:
            raise InvalidSource("Origen HTTP inesperado")
        return response.read(MAX_BYTES + 1)


def fetch():
    """Fija primero el commit y descarga su contenido, sin resolver main dos veces."""
    raw_commit = _fetch_fixed(COMMIT_SOURCE)
    if len(raw_commit) > MAX_BYTES:
        raise InvalidSource("Metadatos de commit demasiado grandes")
    try:
        obj = json.loads(raw_commit, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
        revision = obj["sha"]
    except (KeyError, TypeError, ValueError, UnicodeDecodeError) as exc:
        raise InvalidSource("Metadatos de commit inválidos") from exc
    if not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise InvalidSource("Revisión Git no válida")
    raw = _fetch_fixed(PINNED_SOURCE.format(revision=revision))
    return raw, revision


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--input", type=Path, help="Fuente local para comparación o ensayo")
    parser.add_argument("--source-revision", help="Commit comprobado de la fuente local")
    args = parser.parse_args()
    if args.source_revision and not args.input:
        parser.error("No se puede afirmar una revisión Git para una descarga de main")
    if args.input:
        raw, revision = args.input.read_bytes(), args.source_revision
    else:
        raw, revision = fetch()
    # La hora de lectura de un archivo local no es la hora de disponibilidad o
    # descarga de la fuente; dejarla desconocida salvo descarga directa.
    timestamp = None if args.input else datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    manifest, changed = ingest(raw, args.output, timestamp, revision)
    if not args.input:
        status = {"checked_at": timestamp, "source_status": "verified", "sha256": manifest["sha256"]}
        atomic_write(args.output / "health.json", (json.dumps(status, ensure_ascii=False, indent=2) + "\n").encode())
    print(json.dumps({"changed": changed, "sha256": manifest["sha256"], "records": manifest["records"]}))


if __name__ == "__main__":
    main()
