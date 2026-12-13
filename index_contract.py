"""Contrato experimental para un índice de imágenes, sin textos ni imágenes.

El catálogo se usa únicamente para comprobar referencias; nunca se publica aquí.
"""
import hashlib
import json
from pathlib import Path
import re
import os
import tempfile
from datetime import datetime, timezone
from urllib.request import HTTPRedirectHandler, Request, build_opener


SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
VIDEO = re.compile(r"[A-Za-z0-9_-]{11}\Z")
VOLUME = re.compile(r"tomo-[a-z0-9]+(?:-[a-z0-9]+)*\Z")
CAPTION = re.compile(r"[^\x00-\x1f\x7f/@\\]{1,160}\Z")
# Se amplía únicamente tras revisar la identidad y la procedencia del nuevo libro.
REVIEWED_BOOKS = {"conde-montecristo", "sapiens", "esto-no-existe", "libertad-igualdad", "utopia",
                  "la-ola-que-viene", "psicologia-dinero", "1984", "espana-solucion"}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Clave duplicada")
        result[key] = value
    return result


def _load(raw):
    if not isinstance(raw, bytes) or len(raw) > 2_000_000:
        raise ValueError("Entrada demasiado grande o inválida")
    return json.loads(raw, object_pairs_hook=_unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Número no finito")))


def validate(index_raw, catalog_raw):
    index, catalog = _load(index_raw), _load(catalog_raw)
    if not isinstance(index, dict) or set(index) != {"version", "books"} or type(index["version"]) is not int or index["version"] != 1 or not isinstance(index["books"], dict):
        raise ValueError("Índice desconocido")
    if not isinstance(catalog, dict) or catalog.get("version") != 2 or catalog.get("kind") != "idealab-montecristo" or not isinstance(catalog.get("books"), list):
        raise ValueError("Catálogo desconocido")
    books = {}
    all_ids = set()
    for book in catalog["books"]:
        if not isinstance(book, dict) or not isinstance(book.get("slug"), str) or not SLUG.fullmatch(book["slug"]) or book["slug"] in books or not isinstance(book.get("chapters"), list):
            raise ValueError("Libro inválido o duplicado")
        ids = set()
        for chapter in book["chapters"]:
            if not isinstance(chapter, dict) or not isinstance(chapter.get("id"), str) or not VIDEO.fullmatch(chapter["id"]) or chapter["id"] in all_ids:
                raise ValueError("Episodio inválido o duplicado")
            ids.add(chapter["id"])
            all_ids.add(chapter["id"])
        books[book["slug"]] = ids
    paths = set()
    primary_count = 0
    for slug, block in index["books"].items():
        if not isinstance(slug, str) or not SLUG.fullmatch(slug) or slug not in REVIEWED_BOOKS or slug not in books or not isinstance(block, dict) or not set(block) <= {"book", "chapters", "volumes", "revisions", "evidence"}:
            raise ValueError("Libro del índice inválido")
        def add(name, path, versioned=False):
            suffix = r"-[a-f0-9]{12}" if versioned else ""
            if not isinstance(path, str) or not re.fullmatch(re.escape(f"./infografias/{slug}/{name}") + suffix + r"\.png", path) or path in paths:
                raise ValueError("Ruta incorrecta o repetida")
            paths.add(path)
        if "book" in block:
            add("libro", block["book"])
        chapters = block.get("chapters", {})
        if not isinstance(chapters, dict):
            raise ValueError("Capítulos inválidos")
        for video, path in chapters.items():
            if not VIDEO.fullmatch(video) or video not in books[slug]:
                raise ValueError("Vídeo ausente del catálogo")
            add(video, path)
        volumes = block.get("volumes", [])
        if not isinstance(volumes, list):
            raise ValueError("Tomos inválidos")
        for volume in volumes:
            if not isinstance(volume, dict) or set(volume) != {"id", "image"} or not isinstance(volume["id"], str) or not VOLUME.fullmatch(volume["id"]):
                raise ValueError("Tomo inválido")
            add(volume["id"], volume["image"])
        # El manifiesto y SQLite cuentan fichas. Las revisiones y paneles
        # complementan una ficha existente sin crear nuevos registros SQL.
        primary_count += int("book" in block) + len(chapters) + len(volumes)
        revisions = block.get("revisions", {})
        revision_keys = set(chapters) | ({"libro"} if "book" in block else set())
        if not isinstance(revisions, dict) or not set(revisions) <= revision_keys:
            raise ValueError("Revisión sin infografía original")
        for name, path in revisions.items():
            add(name, path, versioned=True)
        evidence = block.get("evidence", [])
        if not isinstance(evidence, list) or ("evidence" in block and (slug != "esto-no-existe" or "book" not in block or not evidence)):
            raise ValueError("Paneles de datos no admitidos")
        evidence_ids = set()
        for item in evidence:
            if not isinstance(item, dict) or set(item) != {"id", "label", "title", "image"}:
                raise ValueError("Panel de datos inválido")
            id = item["id"]
            if not isinstance(id, str) or not SLUG.fullmatch(id) or id in evidence_ids:
                raise ValueError("Identificador de panel inválido")
            if any(not isinstance(item[k], str) or not item[k].strip() or not CAPTION.fullmatch(item[k]) for k in ("label", "title")):
                raise ValueError("Rótulo de panel inválido")
            evidence_ids.add(id)
            add("datos-" + id, item["image"], versioned=True)
    return {"count": primary_count, "sha256": hashlib.sha256(index_raw).hexdigest(),
            "catalog_sha256": hashlib.sha256(catalog_raw).hexdigest()}


def extends(previous_raw, proposed_raw):
    """Las retiradas o sustituciones requieren revisión, no se borran en silencio."""
    previous, proposed = _load(previous_raw), _load(proposed_raw)
    for slug, old in previous["books"].items():
        new = proposed["books"].get(slug, {})
        if "book" in old and new.get("book") != old["book"]:
            return False
        if any(new.get("chapters", {}).get(k) != v for k, v in old.get("chapters", {}).items()):
            return False
        if any(v not in new.get("volumes", []) for v in old.get("volumes", [])):
            return False
        if any(new.get("revisions", {}).get(k) != v for k, v in old.get("revisions", {}).items()):
            return False
        if any(item not in new.get("evidence", []) for item in old.get("evidence", [])):
            return False
    return True


def _synthetic_catalog(index):
    """Solo para verificar estructura de una copia cuya huella ya es confiable."""
    return encode({"version": 2, "kind": "idealab-montecristo", "books": [
        {"slug": slug, "chapters": [{"id": vid} for vid in block.get("chapters", {})]}
        for slug, block in index["books"].items()]})


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


SOURCE = "https://idealab2026.github.io/biblioteca-montecristo/infografias/index.json"
CATALOG = "https://idealab2026.github.io/biblioteca-montecristo/catalogo.json"


def read_snapshot(root):
    root = Path(root)
    manifest = _load((root / "manifest.json").read_bytes())
    digest = manifest.get("sha256", "")
    if (manifest.get("schema") != "idealab.dataset.snapshot.v1" or manifest.get("dataset_id") != "biblioteca.infographics.index"
            or manifest.get("owner_project") != "Biblioteca de Montecristo" or manifest.get("canonical_source") != SOURCE
            or manifest.get("catalog_source") != CATALOG or manifest.get("license", "missing") is not None
            or not isinstance(manifest.get("catalog_sha256"), str) or not re.fullmatch(r"[a-f0-9]{64}", manifest["catalog_sha256"])
            or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
            or manifest.get("snapshot") != "snapshots/" + digest + ".json"):
        raise ValueError("Manifiesto inválido")
    raw = (root / manifest["snapshot"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Huella no coincide")
    index = _load(raw)
    checked = validate(raw, _synthetic_catalog(index))
    if type(manifest.get("records")) is not int or checked["count"] != manifest["records"]:
        raise ValueError("Recuento incorrecto")
    return manifest, raw


def ingest(index_raw, catalog_raw, root, retrieved_at, initial_sha256):
    checked = validate(index_raw, catalog_raw)
    root = Path(root)
    manifest_path = root / "manifest.json"
    if manifest_path.exists():
        previous, old = read_snapshot(root)
        if previous["sha256"] == checked["sha256"]:
            return previous, False
        if not extends(old, index_raw):
            raise ValueError("Retirada o sustitución requiere revisión")
    elif checked["sha256"] != initial_sha256:
        raise ValueError("Primera captura requiere revisión")
    dest = root / "snapshots" / (checked["sha256"] + ".json")
    if dest.exists() and dest.read_bytes() != index_raw:
        raise ValueError("Instantánea histórica alterada")
    if not dest.exists(): _write(dest, index_raw)
    manifest = {"schema": "idealab.dataset.snapshot.v1", "dataset_id": "biblioteca.infographics.index",
                "owner_project": "Biblioteca de Montecristo", "canonical_source": SOURCE,
                "catalog_source": CATALOG, "catalog_sha256": checked["catalog_sha256"],
                "license": None, "source_available_at": None, "retrieved_at": retrieved_at,
                "sha256": checked["sha256"], "snapshot": "snapshots/" + checked["sha256"] + ".json", "records": checked["count"]}
    _write(manifest_path, encode(manifest))
    return manifest, True


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url):
    if url not in {SOURCE, CATALOG}:
        raise ValueError("Origen no admitido")
    request = Request(url, headers={"User-Agent": "IdeaLabDataHub/1.0", "Accept": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError("Origen HTTP inesperado")
        return response.read(2_000_001)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    index_raw = fetch(SOURCE)
    catalog_raw = fetch(CATALOG)
    if index_raw != fetch(SOURCE):
        raise ValueError("Índice cambió durante la lectura")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    manifest, changed = ingest(index_raw, catalog_raw, args.output, now,
                               "0377caf566c121144406abea775377d1e7bf15b2991345d766b1becf198f12ee")
    _write(args.output / "health.json", encode({"checked_at": now, "source_status": "available"}))
    print("Índice de infografías:", manifest["records"], "referencias, cambio:", changed)


if __name__ == "__main__":
    main()
