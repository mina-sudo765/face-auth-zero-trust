import os
import pytest
from cryptography.exceptions import InvalidTag
from backend.kms_envelope import EnvelopeCrypto


def test_encrypt_decrypt_roundtrip():
    kek = os.urandom(32)
    crypto = EnvelopeCrypto({"kek-v1": kek}, "kek-v1")
    vec = [0.1, -0.2, 0.3, 0.4]

    enc = crypto.encrypt_embedding(vec, "FAC-0001", "TPL-0001", "arcface-v1")
    dec = crypto.decrypt_embedding(
        ciphertext=enc["embedding_cipher"],
        wrapped_dek=enc["wrapped_dek"],
        nonce=enc["nonce"],
        auth_tag=enc["auth_tag"],
        face_id="FAC-0001",
        template_id="TPL-0001",
        model_version="arcface-v1",
        key_version="kek-v1",
    )
    assert dec == pytest.approx(vec)


def test_aad_tamper_fails_closed():
    kek = os.urandom(32)
    crypto = EnvelopeCrypto({"kek-v1": kek}, "kek-v1")
    enc = crypto.encrypt_embedding([0.5, 0.5], "FAC-0001", "TPL-0001", "arcface-v1")

    with pytest.raises(InvalidTag):
        crypto.decrypt_embedding(
            ciphertext=enc["embedding_cipher"],
            wrapped_dek=enc["wrapped_dek"],
            nonce=enc["nonce"],
            auth_tag=enc["auth_tag"],
            face_id="FAC-9999",
            template_id="TPL-0001",
            model_version="arcface-v1",
            key_version="kek-v1",
        )
