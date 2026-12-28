from __future__ import annotations

import hashlib
import math
import struct
from typing import Protocol


class FaceEmbedder(Protocol):
    """Protocol for ephemeral frame-to-embedding inference."""

    mode: str
    dim: int

    def extract(self, frame_bytes: bytes) -> list[float]:
        ...


class StubEmbedder:
    """Deterministic scaffold embedder for API flow testing only.

    Do NOT use this in production. Replace with an approved face recognition
    model (e.g. ArcFace/ONNX Runtime) that runs strictly in memory and discards
    the source frame immediately.
    """

    mode = "stub"

    def __init__(self, dim: int = 16) -> None:
        if dim <= 0:
            raise ValueError("Embedding dimension must be positive")
        self.dim = dim

    def extract(self, frame_bytes: bytes) -> list[float]:
        if not frame_bytes:
            raise ValueError("Empty frame bytes")

        values: list[float] = []
        counter = 0
        while len(values) < self.dim:
            digest = hashlib.sha256(
                frame_bytes + struct.pack(">I", counter)
            ).digest()
            for idx in range(0, len(digest), 4):
                if len(values) >= self.dim:
                    break
                raw = struct.unpack(">I", digest[idx : idx + 4])[0]
                values.append((raw / 0xFFFFFFFF) * 2.0 - 1.0)
            counter += 1

        norm = math.sqrt(sum(v * v for v in values)) or 1.0
        return [v / norm for v in values]
