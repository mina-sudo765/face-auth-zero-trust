from dataclasses import dataclass
import os


@dataclass(frozen=True)
class AuthConfig:
    accept_threshold: float = 0.72
    gray_zone_low: float = 0.58
    margin_threshold: float = 0.06
    duplicate_threshold: float = 0.85
    max_templates_per_user: int = 8
    active_model_version: str = "arcface-r100-v1"
    active_key_version: str = "kek-v1"
    protect_version: str = "proj-v1"
    db_path: str = os.getenv("FACE_AUTH_DB_PATH", "face_auth.sqlite3")
