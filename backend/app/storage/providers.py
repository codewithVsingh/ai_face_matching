"""Provider profiles and configuration loading.

Environment (all optional; a provider with missing credentials is simply inactive):

    AFM_STORAGE_DEFAULT_PROVIDER=local            # where NEW objects are written
    AFM_STORAGE_DISABLED_PROVIDERS=               # comma list; disabled providers fail closed
    AFM_STORAGE_<ID>_ENDPOINT / _REGION / _BUCKET / _ACCESS_KEY_ID / _SECRET_ACCESS_KEY
    AFM_STORAGE_<ID>_PUBLIC_ENDPOINT              # what the BROWSER calls (defaults to ENDPOINT)
    AFM_STORAGE_<ID>_ADDRESSING=path|virtual
    AFM_STORAGE_<ID>_DISABLE_CAPS=multipart,...   # config can only REMOVE capabilities

with <ID> one of LOCAL_S3, IDRIVE_E2, B2. TLS certificate checking is always on; plain http is only
accepted for loopback / private-network hosts (local development).
"""

from __future__ import annotations

import ipaddress
import logging
import os
from dataclasses import dataclass
from urllib.parse import urlparse

from dotenv import dotenv_values

from app.config import REPO_ROOT, get_settings
from app.storage.base import Capabilities, ProviderUnavailable
from app.storage.local import LocalDiskStorage
from app.storage.registry import StorageRegistry
from app.storage.s3 import S3Config, S3Storage

log = logging.getLogger("afm.storage")


@dataclass(frozen=True)
class Profile:
    provider_id: str
    env_id: str
    label: str
    capabilities: Capabilities
    default_addressing: str = "path"
    always_versioned: bool = False
    # how far the capability claims have been checked:
    #   local_tested = exercised against the disposable local store by the contract suite
    #   documented   = taken from the provider's documentation; NOT live-tested (needs owner approval)
    evidence: str = "documented"


_S3_COMMON = {
    "multipart": True,
    "presigned_put": True,
    "presigned_get": True,
    "range_get": True,
    "server_side_copy": True,
}

PROFILES: dict[str, Profile] = {
    "local_s3": Profile(
        "local_s3",
        "LOCAL_S3",
        "Local disposable S3-compatible store (MinIO-compatible; NOT upstream MinIO)",
        Capabilities(
            **_S3_COMMON,
            checksum_algorithms=("sha256",),
            versioning=True,  # supported by the server; the contract suite enables it on a test bucket
            cors_management=False,  # CORS is server-wide (env), not per bucket
        ),
        evidence="local_tested",
    ),
    "idrive_e2": Profile(
        "idrive_e2",
        "IDRIVE_E2",
        "IDrive e2 (cloud candidate A)",
        Capabilities(**_S3_COMMON, versioning=True),  # checksums: unverified -> not relied on
    ),
    "b2": Profile(
        "b2",
        "B2",
        "Backblaze B2 via the S3-compatible API (cloud candidate B)",
        # B2 documents: SigV4 only, no POST-policy uploads, no checksums on copies. Lifecycle rules
        # are documented as reachable through the S3 API too, but Phase 6 never relies on provider
        # lifecycle (cleanup is an explicit operator command), so lifecycle_rules stays False here.
        Capabilities(**_S3_COMMON, versioning=True),
        always_versioned=True,
    ),
}

_LOOPBACK_NAMES = {"localhost"}


def _env() -> dict[str, str]:
    """dotenv files first, then the real environment (which wins), read fresh each call."""
    merged: dict[str, str] = {}
    for name in (".env", ".env.local"):
        path = REPO_ROOT / name
        if path.exists():
            merged.update({k: v for k, v in dotenv_values(path).items() if v is not None})
    merged.update(os.environ)
    return merged


def _is_local_host(host: str) -> bool:
    if host in _LOOPBACK_NAMES:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def validate_endpoint(url: str, what: str) -> str:
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ProviderUnavailable(f"{what}: not a valid http(s) URL")
    if u.scheme == "http" and not _is_local_host(u.hostname):
        raise ProviderUnavailable(f"{what}: plain http is only allowed for loopback/private hosts")
    if u.username or u.password or u.query or u.fragment:
        raise ProviderUnavailable(f"{what}: must not contain credentials or a query")
    return url.rstrip("/")


def load_s3_config(profile: Profile, env: dict[str, str]) -> S3Config | None:
    """None when the provider is not configured (inactive). Raises on a half-valid configuration."""
    p = f"AFM_STORAGE_{profile.env_id}_"
    values = {
        k: env.get(p + k, "").strip()
        for k in ("ENDPOINT", "REGION", "BUCKET", "ACCESS_KEY_ID", "SECRET_ACCESS_KEY")
    }
    if not any(values.values()):
        return None
    missing = [k for k, v in values.items() if not v]
    if missing:
        log.warning(
            "storage provider %s is inactive: missing %s", profile.provider_id, ", ".join(missing)
        )
        return None
    settings = get_settings()
    endpoint = validate_endpoint(values["ENDPOINT"], f"{profile.provider_id} endpoint")
    public = env.get(p + "PUBLIC_ENDPOINT", "").strip()
    addressing = (env.get(p + "ADDRESSING", "") or profile.default_addressing).strip()
    if addressing not in ("path", "virtual"):
        raise ProviderUnavailable(f"{profile.provider_id}: addressing must be 'path' or 'virtual'")
    return S3Config(
        provider_id=profile.provider_id,
        endpoint=endpoint,
        region=values["REGION"],
        bucket=values["BUCKET"],
        access_key_id=values["ACCESS_KEY_ID"],
        secret_access_key=values["SECRET_ACCESS_KEY"],
        public_endpoint=validate_endpoint(public, f"{profile.provider_id} public endpoint")
        if public
        else None,
        addressing=addressing,
        timeout_seconds=settings.storage_request_timeout_seconds,
        max_attempts=settings.storage_max_attempts,
        always_versioned=profile.always_versioned,
    )


def build_registry(env: dict[str, str] | None = None) -> StorageRegistry:
    settings = get_settings()
    env = env if env is not None else _env()
    adapters: dict = {"local": LocalDiskStorage(settings.storage_root)}
    for profile in PROFILES.values():
        cfg = load_s3_config(profile, env)
        if cfg is None:
            continue
        disabled_caps = {
            c.strip()
            for c in env.get(f"AFM_STORAGE_{profile.env_id}_DISABLE_CAPS", "").split(",")
            if c.strip()
        }
        adapters[profile.provider_id] = S3Storage(cfg, profile.capabilities.without(disabled_caps))
    disabled = {p.strip() for p in settings.storage_disabled_providers.split(",") if p.strip()}
    return StorageRegistry(adapters, default=settings.storage_default_provider, disabled=disabled)
