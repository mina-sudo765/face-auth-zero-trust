from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from backend.app import create_app
from backend.config import AuthConfig
from backend.db import GENESIS_HASH


def _make_client(tmp_path: Path) -> tuple[TestClient, Path]:
    db_path = tmp_path / "test_auth.sqlite3"
    cfg = AuthConfig(db_path=str(db_path))
    kek_ring = {cfg.active_key_version: os.urandom(32)}
    app = create_app(
        config=cfg,
        kek_ring=kek_ring,
        cors_origins=["https://mina-sudo765.github.io", "http://localhost:8000"],
    )
    return TestClient(app), db_path


def _verify_hash_chain(db_path: Path) -> int:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT * FROM auth_logs ORDER BY seq ASC").fetchall()
        expected_prev = GENESIS_HASH
        for row in rows:
            assert row["prev_hash"] == expected_prev
            payload = {
                "event_id": row["event_id"],
                "event_type": row["event_type"],
                "face_id": row["face_id"],
                "candidate_score": row["candidate_score"],
                "decision": row["decision"],
                "reason_code": row["reason_code"],
                "model_version": row["model_version"],
                "device_id": row["device_id"],
                "origin_hash": row["origin_hash"],
                "prev_hash": row["prev_hash"],
                "created_at": row["created_at"],
            }
            digest = hashlib.sha256(
                json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(
                    "utf-8"
                )
            ).hexdigest()
            assert row["entry_hash"] == digest
            expected_prev = row["entry_hash"]
        return len(rows)
    finally:
        conn.close()


def test_health_endpoint(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["embedder_mode"] == "stub"
    assert body["ephemeral_dev_key"] is False


def test_verify_empty_db_rejected(tmp_path: Path) -> None:
    client, db_path = _make_client(tmp_path)
    res = client.post(
        "/v1/face/verify",
        data={"mode": "verify", "device_id": "pytest-dev", "face_box": json.dumps({"x": 0.3, "y": 0.2, "w": 0.4, "h": 0.6})},
        files={"frame": ("ephemeral.jpg", b"\xff\xd8\xff\xe0frame-a", "image/jpeg")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["decision"] == "REJECTED"
    assert body["reason_code"] == "NO_CANDIDATES"
    assert _verify_hash_chain(db_path) == 1


def test_enroll_duplicate_and_verify_flow(tmp_path: Path) -> None:
    client, db_path = _make_client(tmp_path)
    box = json.dumps({"x": 0.29, "y": 0.19, "w": 0.42, "h": 0.62})
    frame_a = b"\xff\xd8\xff\xe0synthetic-person-a"
    frame_b = b"\xff\xd8\xff\xe0synthetic-person-b"

    enroll_res = client.post(
        "/v1/face/enroll",
        data={
            "mode": "enroll",
            "device_id": "pytest-dev",
            "face_box": box,
            "external_user_id": "EMP-00123",
        },
        files={"frame": ("ephemeral.jpg", frame_a, "image/jpeg")},
    )
    assert enroll_res.status_code == 201
    enroll_body = enroll_res.json()
    assert enroll_body["decision"] == "ENROLLED"
    assert enroll_body["face_id"].startswith("FAC-")

    # Duplicate enroll with the same frame fails with 409
    dup_res = client.post(
        "/v1/face/enroll",
        data={"mode": "enroll", "device_id": "pytest-dev", "face_box": box},
        files={"frame": ("ephemeral.jpg", frame_a, "image/jpeg")},
    )
    assert dup_res.status_code == 409
    assert dup_res.json()["decision"] == "DUPLICATE_CONFLICT"

    # Verify with the enrolled frame succeeds
    verify_ok = client.post(
        "/v1/face/verify",
        data={"mode": "verify", "device_id": "pytest-dev", "face_box": box},
        files={"frame": ("ephemeral.jpg", frame_a, "image/jpeg")},
    )
    assert verify_ok.status_code == 200
    assert verify_ok.json()["decision"] == "MATCH_ACCEPTED"
    assert verify_ok.json()["face_id"] == enroll_body["face_id"]

    # Verify with a different frame is rejected
    verify_other = client.post(
        "/v1/face/verify",
        data={"mode": "verify", "device_id": "pytest-dev", "face_box": box},
        files={"frame": ("ephemeral.jpg", frame_b, "image/jpeg")},
    )
    assert verify_other.status_code == 200
    assert verify_other.json()["decision"] == "REJECTED"

    # Confirm hash chain integrity across all 4 events
    assert _verify_hash_chain(db_path) == 4


def test_invalid_inputs_rejected(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)

    bad_box = client.post(
        "/v1/face/verify",
        data={"mode": "verify", "face_box": "not-json"},
        files={"frame": ("ephemeral.jpg", b"\xff\xd8\xff\xe0img", "image/jpeg")},
    )
    assert bad_box.status_code == 400
    assert bad_box.json()["reason_code"] == "INVALID_FACE_BOX"

    bad_mime = client.post(
        "/v1/face/verify",
        data={"mode": "verify", "face_box": json.dumps({"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5})},
        files={"frame": ("note.txt", b"hello", "text/plain")},
    )
    assert bad_mime.status_code == 400
    assert bad_mime.json()["reason_code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_production_requires_kek(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FACE_AUTH_ENV", "production")
    monkeypatch.delenv("FACE_AUTH_KEK_B64", raising=False)
    cfg = AuthConfig(db_path=str(tmp_path / "prod.sqlite3"))
    with pytest.raises(RuntimeError, match="FACE_AUTH_KEK_B64"):
        create_app(config=cfg)


def test_cors_allows_github_pages_origin(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    res = client.options(
        "/v1/face/verify",
        headers={
            "Origin": "https://mina-sudo765.github.io",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == "https://mina-sudo765.github.io"
    assert res.headers.get("access-control-allow-credentials") == "true"
