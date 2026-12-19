from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AFM_",
        env_file=(
            REPO_ROOT / ".env",
            REPO_ROOT / ".env.local",
        ),  # later file wins; both git-ignored
        extra="ignore",
    )

    env: str = "dev"
    database_url: str = "postgresql+psycopg://afm:afm_dev_password@127.0.0.1:54329/afm"
    storage_root: Path = REPO_ROOT / "storage"
    models_dir: Path = REPO_ROOT / "models"
    secret_key: str = "dev-only-change-me"
    # Encrypts the secrets kept in the database (one-time-code secrets, studios' payment keys). Never
    # change it once used. In dev and tests it may stay empty (derived from secret_key).
    encryption_key: str = ""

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
    # Cosine similarity needed for a photo to count as a match. None = DEFAULT_MATCH_THRESHOLD
    # (0.40, chosen from the Phase 12 labelled run; the SFace reference value is 0.363).
    match_threshold: float | None = None

    # uploads
    max_upload_bytes: int = 100 * 1024 * 1024
    # Phase 27.1: what a guest may add through a link that allows it
    guest_upload_max_bytes: int = Field(default=25 * 1024 * 1024, ge=1)
    guest_upload_per_event: int = Field(default=500, ge=1)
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

    # ---- Phase 7: web security, rate limits, resource protection ---------------------------
    # Extra browser origins allowed to make cookie-authenticated unsafe requests (besides the
    # request's own origin and `public_url`). Comma separated, exact scheme://host[:port].
    allowed_origins: str = ""
    # Origins that may read API responses cross-origin (CORS). Empty = none (the portal calls the
    # API same-origin through its dev proxy / a reverse proxy). "*" is refused.
    cors_origins: str = ""
    hsts_seconds: int = Field(default=31536000, ge=0)  # sent only when cookies are Secure
    trust_forwarded_for: bool = False  # only behind a proxy that overwrites X-Forwarded-For
    # "name": "max/window_seconds" overrides of app.ratelimit.DEFAULT_LIMITS (JSON in the env var)
    rate_limit_enabled: bool = True
    rate_limit_overrides: dict[str, str] = Field(default_factory=dict)
    # request bodies: JSON/form bodies are small; only the upload routes may be large
    max_json_body_bytes: int = Field(default=1024 * 1024, ge=1024)
    # resource protection
    max_finalizing_per_org: int = Field(default=4, ge=1)  # concurrent upload finalizations
    scratch_min_free_bytes: int = Field(default=512 * 1024 * 1024, ge=0)  # refuse work below this
    export_max_active_per_event: int = Field(default=3, ge=1)
    api_ip_per_minute: int = Field(
        default=6000, ge=0
    )  # coarse per-process, per-IP ceiling; 0 = off

    # Phase 8 team and workspace
    invitation_ttl_days: int = Field(default=7, ge=1, le=60)
    logo_max_bytes: int = Field(default=2 * 1024 * 1024, ge=1024)
    # 22.7: the portal's built index.html; the server writes a portfolio page's own tags into a copy of it
    # (for crawlers and link previews). Empty = not set up here (development serves the app from Vite).
    portal_index_path: str = ""
    # Phase 23: a studio's own domain. The studio points its domain (CNAME or A record) at this host name;
    # we resolve both and only serve, and only ask for a certificate, when they share an address. Empty =
    # not set up: a recorded domain stays "not set up" and nothing is served on it.
    custom_domain_target: str = ""
    # Phase 23: the secret the web server's certificate check (`/internal/domain-ok`) must present. The
    # route is not reachable from outside (the proxy only forwards /api, /p and the page route), this is
    # the second lock.
    internal_token: str = ""
    # Phase 23: monitoring (`afm ops check|watch`). The backup service writes small timestamp files into this
    # folder; empty = the backup check is "skipped". A webhook address receives one JSON message when the
    # installation starts failing and one when it recovers; keep it secret (it is a credential).
    backup_status_dir: str = ""
    backup_offsite_expected: bool = False
    alert_webhook_url: str = ""
    # where the portal's Help page sends people; empty = "not configured" (nothing is pretended)
    support_email: str = ""

    # Phase 14: outgoing e-mail through any standard SMTP server. An empty host means "not
    # configured": nothing is sent and the portal says so plainly. Never log or return the password.
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_security: str = Field(default="starttls", pattern="^(starttls|ssl|none)$")
    smtp_timeout_seconds: int = Field(default=20, ge=3, le=120)
    mail_from_address: str = ""
    mail_from_name: str = "EventLens"
    # 22.3 messaging. `none` = not set up (said on screen); `fake` works only in dev/test.
    mail_provider: str = Field(default="smtp", pattern="^(smtp|brevo)$")
    sms_provider: str = Field(default="none", pattern="^(none|brevo|fake)$")
    whatsapp_provider: str = Field(default="none", pattern="^(none|brevo|fake)$")
    brevo_api_key: str = ""
    brevo_api_url: str = "https://api.brevo.com"
    brevo_webhook_token: str = ""  # Brevo sends it as `Authorization: Bearer ...`
    sms_sender: str = Field(default="", max_length=15)
    whatsapp_sender: str = ""
    whatsapp_templates: dict[str, int] = Field(default_factory=dict)  # purpose -> approved template id
    vapid_private_key: str = ""  # `python -m app.cli messaging vapid`; needed outside dev for push
    vapid_subject: str = "mailto:support@example.com"
    messaging_default_country: str = Field(default="91", pattern="^[1-9][0-9]{0,2}$")
    messaging_utc_offset_minutes: int = Field(default=330, ge=-720, le=840)  # for quiet hours (IST)
    quiet_hours_start: int = Field(default=21, ge=0, le=23)  # no reminders by SMS/WhatsApp from here
    quiet_hours_end: int = Field(default=9, ge=0, le=23)  # ...until here; equal values switch it off
    mail_invitations_per_org_per_day: int = Field(default=20, ge=1)
    guest_alert_max_per_event: int = Field(default=500, ge=1)

    # Phase 9: optional AI text assistance (Groq, free plan only). The key is the only switch: present =
    # the two tools are available, absent = local templates. Never log or return it.
    groq_api_key: str = ""
    ai_model: str = "openai/gpt-oss-20b"
    ai_base_url: str = "https://api.groq.com/openai/v1"
    ai_timeout_seconds: float = Field(default=12.0, ge=1, le=60)
    ai_max_output_tokens: int = Field(default=700, ge=100, le=2000)
    # budgets, deliberately well below the free allowance (per minute / per day)
    # Free-plan allowance for gpt-oss-20b is 10 requests/min, 100/day, 8,000 tokens/min, 200,000/day.
    # The application keeps well under it; the provider's own limit always wins (a 429 pauses all use).
    ai_app_per_minute: int = Field(default=8, ge=1)
    ai_app_per_day: int = Field(default=80, ge=1)
    ai_app_tokens_per_minute: int = Field(default=6000, ge=500)
    ai_app_tokens_per_day: int = Field(default=150_000, ge=500)
    ai_org_per_day: int = Field(default=10, ge=1)
    ai_user_per_minute: int = Field(default=2, ge=1)

    # malware scanning (ClamAV clamd protocol). "off" is NOT antivirus; "required" fails closed.
    malware_scan_mode: str = Field(default="off", pattern="^(off|required)$")
    malware_scan_host: str = "127.0.0.1"
    malware_scan_port: int = Field(default=3310, ge=1, le=65535)
    malware_scan_timeout_seconds: int = Field(default=60, ge=1, le=600)
    malware_scan_max_bytes: int = Field(default=2 * 1024**3, ge=1)

    # Phase 7 deletion/revocation register (D8): lives OUTSIDE the application database
    register_enabled: bool = True
    register_dir: Path = REPO_ROOT / "register"
    register_key: str = ""  # HMAC key; in dev one is generated next to the register if empty
    # Second, independent place for a record the main register could not take (outage, full disk,
    # volume gone). The worker moves them into the register; until then they count as records.
    register_spool_dir: Path = REPO_ROOT / "register_spool"

    # ---- Phase 22: billing -------------------------------------------------------------------
    # Which payment gateway checkout uses. "none" = online payment is not switched on (the portal
    # says so; a platform administrator can record an offline payment). "fake" is a SIMULATED
    # gateway for development and tests and is refused outside env=dev/test. "razorpay" is written to
    # Razorpay's documented API but has never been called (live NOT RUN, owner authorization needed).
    billing_provider: str = Field(default="none", pattern="^(none|fake|razorpay)$")
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""  # never log or return
    razorpay_webhook_secret: str = ""  # never log or return
    fake_gateway_secret: str = "dev-only-fake-gateway-secret"
    # the plan a NEW workspace starts on ("founders" = no limits: used by the general test suite)
    new_workspace_plan: str = "pinhole"
    gst_rate_percent: int = Field(default=18, ge=0, le=40)
    billing_order_ttl_hours: int = Field(default=24, ge=1)

    @field_validator("storage_root", "models_dir", "register_dir", "register_spool_dir")
    @classmethod
    def _anchor_to_repo_root(cls, v: Path) -> Path:
        # `./models` in .env must mean the repo's models/, not whatever the CWD happens to be
        return v if v.is_absolute() else (REPO_ROOT / v).resolve()

    @field_validator("cors_origins", "allowed_origins")
    @classmethod
    def _no_wildcard_origin(cls, v: str) -> str:
        if any(o.strip() == "*" for o in v.split(",")):
            raise ValueError("a wildcard origin is not allowed (cookies are used)")
        return v

    @property
    def cookie_secure(self) -> bool:
        return self.env != "dev"

    def origin_list(self, raw: str) -> list[str]:
        return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
