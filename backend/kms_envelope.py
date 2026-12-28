from __future__ import annotations
import json
import os
import struct
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def build_aad(face_id: str, template_id: str, model_version: str, key_version: str) -> bytes:
    payload = {
        "face_id": face_id,
        "template_id": template_id,
        "model_version": model_version,
        "key_version": key_version,
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


class EnvelopeCrypto:
    """AES-256-GCM envelope encryption for float32 embedding vectors."""

    def __init__(self, kek_ring: dict[str, bytes], active_key_version: str):
        if active_key_version not in kek_ring:
            raise ValueError("Active KEK version not found in key ring")
        self._kek_ring = kek_ring
        self.active_key_version = active_key_version

    def encrypt_embedding(
        self,
        embedding: list[float],
        face_id: str,
        template_id: str,
        model_version: str,
        key_version: str | None = None,
    ) -> dict[str, bytes]:
        kv = key_version or self.active_key_version
        kek = self._kek_ring[kv]
        dek = os.urandom(32)
        nonce = os.urandom(12)
        wrap_nonce = os.urandom(12)

        raw_vec = struct.pack(f"<{len(embedding)}f", *embedding)
        aad = build_aad(face_id, template_id, model_version, kv)

        dek_cipher = AESGCM(kek).encrypt(wrap_nonce, dek, aad)
        wrapped_dek = wrap_nonce + dek_cipher

        ct_and_tag = AESGCM(dek).encrypt(nonce, raw_vec, aad)
        ciphertext, auth_tag = ct_and_tag[:-16], ct_and_tag[-16:]

        return {
            "embedding_cipher": ciphertext,
            "wrapped_dek": wrapped_dek,
            "nonce": nonce,
            "auth_tag": auth_tag,
            "key_version": kv,
        }

    def decrypt_embedding(
        self,
        ciphertext: bytes,
        wrapped_dek: bytes,
        nonce: bytes,
        auth_tag: bytes,
        face_id: str,
        template_id: str,
        model_version: str,
        key_version: str,
    ) -> list[float]:
        if key_version not in self._kek_ring:
            raise KeyError(f"Unknown key_version: {key_version}")
        kek = self._kek_ring[key_version]
        aad = build_aad(face_id, template_id, model_version, key_version)

        wrap_nonce, dek_cipher = wrapped_dek[:12], wrapped_dek[12:]
        dek = AESGCM(kek).decrypt(wrap_nonce, dek_cipher, aad)

        plain_vec = AESGCM(dek).decrypt(nonce, ciphertext + auth_tag, aad)
        count = len(plain_vec) // 4
        return list(struct.unpack(f"<{count}f", plain_vec))
