#!/usr/bin/env python3
"""Reconstruye un índice SQLite local a partir de un snapshot ya verificado."""
import argparse
import os
import sqlite3
import tempfile
from pathlib import Path

from hub import read_snapshot

MIGRATION = Path(__file__).resolve().parent / "migrations" / "001_catalog.sql"


def build(root, destination):
    manifest, data = read_snapshot(root)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".catalog-", suffix=".sqlite", dir=destination.parent)
    os.close(fd)
    try:
        db = sqlite3.connect(temporary)
        try:
            db.executescript(MIGRATION.read_text(encoding="utf-8"))
            with db:
                db.execute("INSERT INTO projects VALUES (?, ?)", ("midas", "MIDAS"))
                db.execute("INSERT INTO datasets VALUES (?, ?, ?, ?, ?)",
                           (manifest["dataset_id"], "midas", "Catálogo de cobertura de algoritmos", manifest["canonical_source"], manifest["license"]))
                db.execute("INSERT INTO snapshots VALUES (?, ?, ?, ?, ?, ?)",
                           (manifest["sha256"], manifest["dataset_id"], manifest["source_revision"],
                            manifest["source_available_at"], manifest["retrieved_at"], manifest["records"]))
                db.executemany("INSERT INTO algorithms VALUES (?, ?, ?, ?, ?, ?)",
                               [(r["slot"], manifest["sha256"], r["name"], r["group"], r["record_status"], r["activity"])
                                for r in data["entries"]])
                if db.execute("SELECT COUNT(*) FROM algorithms").fetchone()[0] != manifest["records"]:
                    raise ValueError("Número de registros inesperado")
                if db.execute("PRAGMA foreign_key_check").fetchall():
                    raise ValueError("Integridad referencial inválida")
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Integridad SQLite inválida")
        finally:
            db.close()
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return manifest["sha256"], manifest["records"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot_root", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    digest, count = build(args.snapshot_root, args.destination)
    print(f"Índice derivado: {count} registros; snapshot SHA-256 {digest}")


if __name__ == "__main__":
    main()
