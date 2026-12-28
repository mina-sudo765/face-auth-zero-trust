PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    face_id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'SUSPENDED', 'REVOKED')),
    expires_at TEXT,
    deleted_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS external_id_map (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_system TEXT NOT NULL,
    external_user_id TEXT NOT NULL,
    face_id TEXT NOT NULL REFERENCES users(face_id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'REVOKED')),
    bound_at TEXT NOT NULL,
    UNIQUE (external_system, external_user_id, face_id)
);

CREATE TABLE IF NOT EXISTS key_versions (
    key_version TEXT PRIMARY KEY,
    kms_key_uri TEXT NOT NULL,
    algorithm TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('PRIMARY', 'READ_ONLY', 'RETIRED')),
    created_at TEXT NOT NULL,
    retired_at TEXT
);

CREATE TABLE IF NOT EXISTS model_artifacts (
    model_version TEXT PRIMARY KEY,
    embedding_dim INTEGER NOT NULL CHECK (embedding_dim > 0),
    sha256_digest TEXT NOT NULL,
    signature_ref TEXT,
    status TEXT NOT NULL CHECK (status IN ('APPROVED', 'DEPRECATED', 'BLOCKED')),
    registered_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS face_templates (
    template_id TEXT PRIMARY KEY,
    face_id TEXT NOT NULL REFERENCES users(face_id) ON DELETE CASCADE,
    embedding_cipher BLOB NOT NULL,
    wrapped_dek BLOB NOT NULL,
    nonce BLOB NOT NULL,
    auth_tag BLOB NOT NULL,
    embedding_dim INTEGER NOT NULL,
    model_version TEXT NOT NULL REFERENCES model_artifacts(model_version),
    key_version TEXT NOT NULL REFERENCES key_versions(key_version),
    protect_version TEXT NOT NULL,
    quality_score REAL NOT NULL,
    source_tag TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    last_matched_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_face_templates_face_active
    ON face_templates (face_id, is_active, model_version);

CREATE TABLE IF NOT EXISTS rate_limits (
    subject_key TEXT PRIMARY KEY,
    fail_count INTEGER NOT NULL DEFAULT 0,
    window_start TEXT NOT NULL,
    locked_until TEXT
);

CREATE TABLE IF NOT EXISTS pam_stepup_sessions (
    session_id TEXT PRIMARY KEY,
    face_id TEXT NOT NULL REFERENCES users(face_id),
    target_scope TEXT NOT NULL,
    mfa_verified INTEGER NOT NULL DEFAULT 0,
    expires_at TEXT NOT NULL,
    consumed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS break_glass_events (
    event_id TEXT PRIMARY KEY,
    actor_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    approved_by TEXT,
    status TEXT NOT NULL CHECK (status IN ('OPEN', 'CLOSED', 'REVIEWED')),
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    closed_at TEXT
);

CREATE TABLE IF NOT EXISTS sync_state (
    node_id TEXT PRIMARY KEY,
    cursor_seq INTEGER NOT NULL DEFAULT 0,
    last_acked_event_id TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_logs (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    face_id TEXT,
    candidate_score REAL,
    decision TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    model_version TEXT,
    device_id TEXT NOT NULL,
    origin_hash TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
