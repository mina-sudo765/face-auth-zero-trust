from __future__ import annotations

import base64
import json
import logging
import os
import secrets
from typing import Any
import uuid

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.config import AuthConfig
from backend.db import append_auth_log, connect_db, init_db, utc_now_iso
from backend.embedder import FaceEmbedder, StubEmbedder
from backend.kms_envelope import EnvelopeCrypto
from backend.matcher import CandidateScore, cosine_similarity, evaluate_match

logger = logging.getLogger("face_auth.api")

DEFAULT_CORS_ORIGINS = (
    "https://mina-sudo765.github.io,"
    "http://localhost:8000,"
    "http://127.0.0.1:8000"
)
MAX_FRAME_BYTES = 2 * 1024 * 1024  # 2 MiB
ALLOWED_IMAGE_PREFIX = "image/"


def load_kek_ring(active_key_version: str) -> tuple[dict[str, bytes], bool]:
    """Load the KEK from FACE_AUTH_KEK_B64 or generate an ephemeral dev key.

    In production (FACE_AUTH_ENV=production), missing or invalid keys fail closed.
    """
    env_mode = os.getenv("FACE_AUTH_ENV", "development").strip().lower()
    raw_b64 = os.getenv("FACE_AUTH_KEK_B64", "").strip()

    if raw_b64:
        try:
            key = base64.b64decode(raw_b64, validate=True)
        except Exception as exc:
            raise RuntimeError("FACE_AUTH_KEK_B64 must be valid base64") from exc
        if len(key) != 32:
            raise RuntimeError("FACE_AUTH_KEK_B64 must decode to exactly 32 bytes")
        return {active_key_version: key}, False

    if env_mode == "production":
        raise RuntimeError(
            "FACE_AUTH_KEK_B64 is required when FACE_AUTH_ENV=production"
        )

    logger.warning(
        "FACE_AUTH_KEK_B64 is not set; using an ephemeral in-memory dev key. "
        "Templates encrypted in this process cannot be decrypted after restart."
    )
    return {active_key_version: os.urandom(32)}, True


def parse_cors_origins() -> list[str]:
    raw = os.getenv("FACE_AUTH_CORS_ORIGINS", DEFAULT_CORS_ORIGINS)
    origins = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    return [origin for origin in origins if origin != "*"]


def _parse_face_box(raw_box: str) -> dict[str, float]:
    try:
        parsed = json.loads(raw_box)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400,
            detail={"reason_code": "INVALID_FACE_BOX", "message": "Invalid JSON"},
        ) from exc

    required = ("x", "y", "w", "h")
    if not isinstance(parsed, dict) or not all(k in parsed for k in required):
        raise HTTPException(
            status_code=400,
            detail={
                "reason_code": "INVALID_FACE_BOX",
                "message": "face_box must include numeric x, y, w, h",
            },
        )
    try:
        return {k: float(parsed[k]) for k in required}
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "reason_code": "INVALID_FACE_BOX",
                "message": "face_box coordinates must be numeric",
            },
        ) from exc


async def _read_ephemeral_frame(frame: UploadFile) -> bytes:
    content_type = (frame.content_type or "").lower()
    if not content_type.startswith(ALLOWED_IMAGE_PREFIX):
        raise HTTPException(
            status_code=400,
            detail={
                "reason_code": "UNSUPPORTED_MEDIA_TYPE",
                "message": "frame must be an image upload",
            },
        )
    data = await frame.read(MAX_FRAME_BYTES + 1)
    if not data:
        raise HTTPException(
            status_code=400,
            detail={"reason_code": "EMPTY_FRAME", "message": "frame is empty"},
        )
    if len(data) > MAX_FRAME_BYTES:
        raise HTTPException(
            status_code=413,
            detail={
                "reason_code": "FRAME_TOO_LARGE",
                "message": "frame exceeds 2 MiB limit",
            },
        )
    return data


def _generate_face_id() -> str:
    return f"FAC-{secrets.token_hex(4).upper()}"


def _generate_template_id() -> str:
    return f"TPL-{secrets.token_hex(6).upper()}"


def _load_active_embeddings(
    conn: Any, crypto: EnvelopeCrypto, model_version: str
) -> list[tuple[str, list[float]]]:
    rows = conn.execute(
        """
        SELECT ft.template_id, ft.face_id, ft.embedding_cipher, ft.wrapped_dek,
               ft.nonce, ft.auth_tag, ft.model_version, ft.key_version
        FROM face_templates ft
        JOIN users u ON u.face_id = ft.face_id
        WHERE ft.is_active = 1
          AND ft.model_version = ?
          AND u.status = 'ACTIVE'
          AND u.deleted_at IS NULL
        """,
        (model_version,),
    ).fetchall()

    results: list[tuple[str, list[float]]] = []
    for row in rows:
        vec = crypto.decrypt_embedding(
            ciphertext=row["embedding_cipher"],
            wrapped_dek=row["wrapped_dek"],
            nonce=row["nonce"],
            auth_tag=row["auth_tag"],
            face_id=row["face_id"],
            template_id=row["template_id"],
            model_version=row["model_version"],
            key_version=row["key_version"],
        )
        results.append((row["face_id"], vec))
    return results


def _score_by_face_id(
    probe: list[float], templates: list[tuple[str, list[float]]]
) -> list[CandidateScore]:
    best: dict[str, float] = {}
    for face_id, candidate_vec in templates:
        score = cosine_similarity(probe, candidate_vec)
        if face_id not in best or score > best[face_id]:
            best[face_id] = score
    return [CandidateScore(face_id=fid, score=sc) for fid, sc in best.items()]


def create_app(
    config: AuthConfig | None = None,
    kek_ring: dict[str, bytes] | None = None,
    embedder: FaceEmbedder | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    cfg = config or AuthConfig()
    emb = embedder or StubEmbedder()
    if kek_ring is None:
        ring, ephemeral_dev_key = load_kek_ring(cfg.active_key_version)
    else:
        ring, ephemeral_dev_key = kek_ring, False

    crypto = EnvelopeCrypto(ring, cfg.active_key_version)
    key_uri = "memory://ephemeral-dev-key" if ephemeral_dev_key else "env://FACE_AUTH_KEK_B64"
    init_db(cfg, embedding_dim=emb.dim, key_uri=key_uri)

    app = FastAPI(
        title="Face Auth Zero-Trust API (Scaffold)",
        version="0.1.0",
    )

    allowed_origins = cors_origins if cors_origins is not None else parse_cors_origins()
    if allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["*"],
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "reason_code" in exc.detail:
            return JSONResponse(status_code=exc.status_code, content=exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={"reason_code": f"HTTP_{exc.status_code}", "message": str(exc.detail)},
        )

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "model_version": cfg.active_model_version,
            "key_version": cfg.active_key_version,
            "embedder_mode": emb.mode,
            "embedding_dim": emb.dim,
            "ephemeral_dev_key": ephemeral_dev_key,
            "notice": (
                "Starter API scaffold only. Replace StubEmbedder and set "
                "FACE_AUTH_KEK_B64 before production use."
            ),
        }

    @app.post("/v1/face/enroll")
    async def enroll(
        request: Request,
        frame: UploadFile = File(...),
        device_id: str = Form("unknown-device"),
        face_box: str = Form("{}"),
        external_user_id: str | None = Form(None),
        mode: str = Form("enroll"),
    ) -> JSONResponse:
        _ = mode
        _parse_face_box(face_box)
        frame_bytes = await _read_ephemeral_frame(frame)
        try:
            embedding = emb.extract(frame_bytes)
        finally:
            # Drop reference to raw frame bytes immediately after inference.
            del frame_bytes

        origin = request.headers.get("origin", "")
        safe_device_id = device_id[:64]
        ext_id = external_user_id.strip() if external_user_id else None
        now = utc_now_iso()

        conn = connect_db(cfg.db_path)
        try:
            existing_templates = _load_active_embeddings(
                conn, crypto, cfg.active_model_version
            )
            candidates = _score_by_face_id(embedding, existing_templates)
            if candidates:
                top = max(candidates, key=lambda c: c.score)
                if top.score >= cfg.duplicate_threshold:
                    append_auth_log(
                        conn,
                        event_id=str(uuid.uuid4()),
                        event_type="ENROLL",
                        face_id=top.face_id,
                        candidate_score=top.score,
                        decision="DUPLICATE_CONFLICT",
                        reason_code="DUPLICATE_FACE_DETECTED",
                        model_version=cfg.active_model_version,
                        device_id=safe_device_id,
                        origin=origin,
                        created_at=now,
                    )
                    conn.commit()
                    return JSONResponse(
                        status_code=409,
                        content={
                            "decision": "DUPLICATE_CONFLICT",
                            "reason_code": "DUPLICATE_FACE_DETECTED",
                            "face_id": top.face_id,
                            "score": round(top.score, 6),
                        },
                    )

            face_id = _generate_face_id()
            template_id = _generate_template_id()
            encrypted = crypto.encrypt_embedding(
                embedding=embedding,
                face_id=face_id,
                template_id=template_id,
                model_version=cfg.active_model_version,
                key_version=cfg.active_key_version,
            )

            conn.execute(
                """
                INSERT INTO users (face_id, status, created_at, updated_at)
                VALUES (?, 'ACTIVE', ?, ?)
                """,
                (face_id, now, now),
            )
            if ext_id:
                conn.execute(
                    """
                    INSERT INTO external_id_map
                        (external_system, external_user_id, face_id, status, bound_at)
                    VALUES ('default', ?, ?, 'ACTIVE', ?)
                    """,
                    (ext_id, face_id, now),
                )

            conn.execute(
                """
                INSERT INTO face_templates (
                    template_id, face_id, embedding_cipher, wrapped_dek, nonce,
                    auth_tag, embedding_dim, model_version, key_version,
                    protect_version, quality_score, source_tag, is_active, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    template_id,
                    face_id,
                    encrypted["embedding_cipher"],
                    encrypted["wrapped_dek"],
                    encrypted["nonce"],
                    encrypted["auth_tag"],
                    len(embedding),
                    cfg.active_model_version,
                    encrypted["key_version"],
                    cfg.protect_version,
                    1.0,
                    f"api-{emb.mode}",
                    now,
                ),
            )
            append_auth_log(
                conn,
                event_id=str(uuid.uuid4()),
                event_type="ENROLL",
                face_id=face_id,
                candidate_score=None,
                decision="ENROLLED",
                reason_code="OK",
                model_version=cfg.active_model_version,
                device_id=safe_device_id,
                origin=origin,
                created_at=now,
            )
            conn.commit()
            return JSONResponse(
                status_code=201,
                content={
                    "decision": "ENROLLED",
                    "reason_code": "OK",
                    "face_id": face_id,
                    "template_id": template_id,
                    "score": None,
                },
            )
        finally:
            conn.close()

    @app.post("/v1/face/verify")
    async def verify(
        request: Request,
        frame: UploadFile = File(...),
        device_id: str = Form("unknown-device"),
        face_box: str = Form("{}"),
        external_user_id: str | None = Form(None),
        mode: str = Form("verify"),
    ) -> JSONResponse:
        _ = mode
        _ = external_user_id
        _parse_face_box(face_box)
        frame_bytes = await _read_ephemeral_frame(frame)
        try:
            probe = emb.extract(frame_bytes)
        finally:
            del frame_bytes

        origin = request.headers.get("origin", "")
        safe_device_id = device_id[:64]
        now = utc_now_iso()

        conn = connect_db(cfg.db_path)
        try:
            existing_templates = _load_active_embeddings(
                conn, crypto, cfg.active_model_version
            )
            candidates = _score_by_face_id(probe, existing_templates)
            result = evaluate_match(
                candidates,
                accept_threshold=cfg.accept_threshold,
                gray_zone_low=cfg.gray_zone_low,
                margin_threshold=cfg.margin_threshold,
            )

            if result.decision == "MATCH_ACCEPTED" and result.face_id:
                conn.execute(
                    """
                    UPDATE face_templates
                    SET last_matched_at = ?
                    WHERE face_id = ? AND is_active = 1 AND model_version = ?
                    """,
                    (now, result.face_id, cfg.active_model_version),
                )

            append_auth_log(
                conn,
                event_id=str(uuid.uuid4()),
                event_type="VERIFY",
                face_id=result.face_id,
                candidate_score=result.score,
                decision=result.decision,
                reason_code=result.reason_code,
                model_version=cfg.active_model_version,
                device_id=safe_device_id,
                origin=origin,
                created_at=now,
            )
            conn.commit()
            return JSONResponse(
                status_code=200,
                content={
                    "decision": result.decision,
                    "reason_code": result.reason_code,
                    "face_id": result.face_id,
                    "score": round(result.score, 6) if result.score is not None else None,
                },
            )
        finally:
            conn.close()

    return app


app = create_app()
