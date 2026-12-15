from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AFM_",
        env_file=(REPO_ROOT / ".env", REPO_ROOT / ".env.local"),  # later file wins; both git-ignored
        extra="ignore",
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
    public_url: str = (
        "http://localhost:5173"  # where guest links point (the portal, not the marketing website)
    )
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
    thumb_quality: int = Field(default=76, ge=1, le=95)
    preview_quality: int = Field(default=82, ge=1, le=95)
    thumb_target_bytes: int = Field(default=60 * 1024, gt=0)
    preview_target_bytes: int = Field(default=400 * 1024, gt=0)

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

    # storage providers (Phase 6). Provider credentials are read by app.storage.providers.
    storage_default_provider: str = "local"  # where NEW objects are written; old ones stay put
    storage_disabled_providers: str = ""  # comma list; a disabled provider fails closed
    storage_request_timeout_seconds: int = Field(default=30, ge=1, le=300)
    storage_max_attempts: int = Field(default=4, ge=1, le=10)

    # direct uploads (Phase 6.2). Conservative defaults, not plan promises.
    upload_session_ttl_minutes: int = Field(default=120, ge=5)
    upload_signed_url_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    upload_multipart_threshold_bytes: int = Field(default=16 * 1024 * 1024, ge=5 * 1024 * 1024)
    upload_part_bytes: int = Field(default=8 * 1024 * 1024, ge=5 * 1024 * 1024)
    upload_max_parts: int = Field(default=10_000, ge=1, le=10_000)
    upload_max_part_urls_per_call: int = Field(default=8, ge=1, le=50)
    upload_max_pending_sessions_per_event: int = Field(default=200, ge=1)
    upload_max_pending_bytes_per_event: int = Field(default=20 * 1024**3, ge=1)
    upload_max_batch_files: int = Field(default=500, ge=1)
    # 0/None = unlimited. The workspace's own `organization.storage_quota_bytes` overrides it.
    default_org_quota_bytes: int | None = None
    # what a quota counts: originals only (documented policy); derivatives are measured separately
    max_decoded_pixels: int = Field(default=120_000_000, ge=1_000_000)
    max_image_frames: int = Field(default=1, ge=1)
    asset_link_ttl_seconds: int = Field(default=120, ge=10, le=3600)
    stale_session_grace_minutes: int = Field(default=60, ge=0)

    # background jobs
    job_lease_seconds: int = 300
    job_max_attempts: int = 3
    # 0 = unlimited (the Phase 2-5 behaviour). N = one workspace may hold at most N live leases.
    job_max_running_per_org: int = Field(default=0, ge=0)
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
