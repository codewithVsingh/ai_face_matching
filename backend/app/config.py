from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AFM_", env_file=REPO_ROOT / ".env", extra="ignore"
    )

    env: str = "dev"
    database_url: str = "postgresql+psycopg://afm:afm_dev_password@127.0.0.1:54329/afm"
    storage_root: Path = REPO_ROOT / "storage"
    models_dir: Path = REPO_ROOT / "models"
    secret_key: str = "dev-only-change-me"

    # accounts / sessions
    allow_registration: bool = True
    session_ttl_days: int = 14
    min_password_length: int = 10

    # uploads
    max_upload_bytes: int = 100 * 1024 * 1024
    thumb_px: int = 480
    preview_px: int = 1920

    # background jobs
    job_lease_seconds: int = 300
    job_max_attempts: int = 3
    pipeline_version: str = "1"

    @field_validator("storage_root", "models_dir")
    @classmethod
    def _anchor_to_repo_root(cls, v: Path) -> Path:
        # `./models` in .env must mean the repo's models/, not whatever the CWD happens to be
        return v if v.is_absolute() else (REPO_ROOT / v).resolve()

    @property
    def cookie_secure(self) -> bool:
        return self.env != "dev"


@lru_cache
def get_settings() -> Settings:
    return Settings()
