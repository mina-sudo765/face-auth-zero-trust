from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from backend.config import AuthConfig

DEFAULT_MIGRATION_PATH = (
    Path(__file__).resolve().parent.parent / "migrations" / "001_init_schema.sql"
)
GENESIS_HASH = "0" * 64


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect_db(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db(
    config: AuthConfig,
    embedding_dim: int,
    migration_path: Path = DEFAULT_MIGRATION_PATH,
    key_uri: str = "env://FACE_AUTH_KEK_B64",
) -> None:
    db_file = Path(config.db_path)
    if db_file.parent and str(db_file.parent) != ".":
        db_file.parent.mkdir(parents=True, exist_ok=True)

    schema_sql = migration_path.read_text(encoding="utf-8")
    now = utc_now_iso()
    stub_digest = hashlib.sha256(
        f"{config.active_model_version}:{embedding_dim}".encode("utf-8")
    ).hexdigest()

    conn = connect_db(config.db_path)
    try:
        conn.executescript(schema_sql)
        conn.execute(
            """
            INSERT OR IGNORE INTO key_versions
                (key_version, kms_key_uri, algorithm, status, created_at)
            VALUES (?, ?, 'AES-256-GCM', 'PRIMARY', ?)
            """,
            (config.active_key_version, key_uri, now),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO model_artifacts
                (model_version, embedding_dim, sha256_digest, signature_ref, status, registered_at)
            VALUES (?, ?, ?, 'scaffold-stub', 'APPROVED', ?)
            """,
            (config.active_model_version, embedding_dim, stub_digest, now),
        )
        conn.commit()
    finally:
        conn.close()


def append_auth_log(
    conn: sqlite3.Connection,
    *,
    event_id: str,
    event_type: str,
    face_id: str | None,
    candidate_score: float | None,
    decision: str,
    reason_code: str,
    model_version: str | None,
    device_id: str,
    origin: str,
    created_at: str | None = None,
) -> str:
    ts = created_at or utc_now_iso()
    origin_hash = hashlib.sha256(origin.encode("utf-8")).hexdigest()
    row = conn.execute(
        "SELECT entry_hash FROM auth_logs ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    prev_hash = row["entry_hash"] if row else GENESIS_HASH

    payload: dict[str, Any] = {
        "event_id": event_id,
        "event_type": event_type,
        "face_id": face_id,
        "candidate_score": candidate_score,
        "decision": decision,
        "reason_code": reason_code,
        "model_version": model_version,
        "device_id": device_id,
        "origin_hash": origin_hash,
        "prev_hash": prev_hash,
        "created_at": ts,
    }
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    entry_hash = hashlib.sha256(serialized).hexdigest()

    conn.execute(
        """
        INSERT INTO auth_logs (
            event_id, event_type, face_id, candidate_score, decision,
            reason_code, model_version, device_id, origin_hash,
            prev_hash, entry_hash, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_id,
            event_type,
            face_id,
            candidate_score,
            decision,
            reason_code,
            model_version,
            device_id,
            origin_hash,
            prev_hash,
            entry_hash,
            ts,
        ),
    )
    return entry_hash
