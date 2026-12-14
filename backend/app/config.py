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

    # guests (Phase 3)
    public_url: str = "http://localhost:5173"  # where guest links point (the portal, not the marketing website)
    guest_session_hours: int = 24
    min_grant_password_length: int = 8
    max_selfie_bytes: int = 10 * 1024 * 1024
    guest_max_searches_per_session: int = 10
    guest_max_searches_per_grant: int = 2000
    search_max_results: int = 300
    # Cosine similarity needed for a photo to count as a match. None = the OpenCV Zoo SFace
    # default (0.363). That is an UNTUNED starting point: tune it on consented data (Phase 1 eval).
    match_threshold: float | None = None

    # uploads
    max_upload_bytes: int = 100 * 1024 * 1024
    thumb_px: int = 480
    preview_px: int = 1920

    # downloads (Phase 5): ZIP exports are built by the worker and expire on their own
    export_ttl_hours: int = 24
    export_max_files: int = 1000
    export_max_bytes: int = 2 * 1024**3
    export_max_active_per_session: int = 3
    # the owners of the photos may take far more at once than a guest
    export_max_files_staff: int = 5000
    export_max_bytes_staff: int = 20 * 1024**3
    # Faces of one event are grouped for the photographer when their cosine similarity to a
    # group's centre is at least this. UNTUNED, like match_threshold: it needs the accuracy test.
    people_threshold: float = 0.45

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
