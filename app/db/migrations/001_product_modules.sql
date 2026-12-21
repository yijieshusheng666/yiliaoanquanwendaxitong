CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS favorites (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,

    UNIQUE(user_id, message_id)
);

CREATE INDEX IF NOT EXISTS idx_favorites_user
ON favorites(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    category TEXT DEFAULT 'medical',
    status TEXT NOT NULL DEFAULT 'active',
    current_version_id TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS document_versions (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    file_path TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    page_count INTEGER DEFAULT 0,
    created_at INTEGER NOT NULL,

    FOREIGN KEY(document_id) REFERENCES documents(id),
    UNIQUE(document_id, version_number)
);

CREATE TABLE IF NOT EXISTS document_chunks (
    id TEXT PRIMARY KEY,
    document_version_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    page_number INTEGER,
    section_name TEXT,
    start_offset INTEGER,
    end_offset INTEGER,
    created_at INTEGER NOT NULL,

    FOREIGN KEY(document_version_id) REFERENCES document_versions(id),
    UNIQUE(document_version_id, chunk_index)
);

CREATE TABLE IF NOT EXISTS evidence_records (
    id TEXT PRIMARY KEY,
    document_version_id TEXT,
    chunk_id TEXT,
    source_name TEXT NOT NULL,
    content_snapshot TEXT NOT NULL,
    page_number INTEGER,
    start_offset INTEGER,
    end_offset INTEGER,
    section_name TEXT,
    created_at INTEGER NOT NULL,

    FOREIGN KEY(document_version_id) REFERENCES document_versions(id)
);

CREATE TABLE IF NOT EXISTS citation_records (
    id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    citation_index INTEGER NOT NULL,
    created_at INTEGER NOT NULL,

    FOREIGN KEY(evidence_id) REFERENCES evidence_records(id),
    UNIQUE(message_id, citation_index)
);

CREATE TABLE IF NOT EXISTS user_preferences (
    user_id TEXT PRIMARY KEY,
    default_mode TEXT NOT NULL DEFAULT 'quick',
    default_model_id TEXT,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS document_tasks (
    id TEXT PRIMARY KEY,
    document_id TEXT,
    task_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    progress INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_document_tasks_status
ON document_tasks(status);
