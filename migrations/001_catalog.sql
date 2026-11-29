PRAGMA foreign_keys = ON;
CREATE TABLE projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL
) STRICT;
CREATE TABLE datasets (
    id TEXT PRIMARY KEY,
    owner_project_id TEXT NOT NULL REFERENCES projects(id),
    title TEXT NOT NULL,
    canonical_source TEXT NOT NULL,
    license TEXT
) STRICT;
CREATE TABLE snapshots (
    sha256 TEXT PRIMARY KEY CHECK(length(sha256) = 64),
    dataset_id TEXT NOT NULL REFERENCES datasets(id),
    source_revision TEXT,
    source_available_at TEXT,
    retrieved_at TEXT,
    record_count INTEGER NOT NULL CHECK(record_count >= 0)
) STRICT;
CREATE TABLE algorithms (
    id TEXT PRIMARY KEY,
    snapshot_sha256 TEXT NOT NULL REFERENCES snapshots(sha256),
    name TEXT NOT NULL,
    group_name TEXT NOT NULL,
    record_status TEXT NOT NULL,
    activity TEXT NOT NULL
) STRICT;
CREATE INDEX algorithms_group_name ON algorithms(group_name, id);
PRAGMA user_version = 1;
