"""What guest and photographer download endpoints share: the ZIP's public shape and its response."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.assets import CHUNK
from app.models import ExportJob
from app.storage.base import ProviderUnavailable, StorageAdapter
from app.storage.registry import resolve


class ExportOut(BaseModel):
    id: uuid.UUID
    scope: str
    quality: str
    state: str  # queued | running | ready | failed | expired
    photo_count: int  # photos asked for
    file_count: int  # photos in the finished ZIP
    byte_size: int | None
    created_at: datetime
    expires_at: datetime
    error: str | None  # a short message safe to show, never an internal detail
    download_url: str | None


def export_out(e: ExportJob, base: str) -> ExportOut:
    ready = e.state == "ready" and e.expires_at > datetime.now(UTC)
    return ExportOut(
        id=e.id,
        scope=e.scope,
        quality=e.quality,
        state=e.state if e.state != "ready" or ready else "expired",
        photo_count=len(e.asset_ids),
        file_count=e.file_count,
        byte_size=e.byte_size,
        created_at=e.created_at,
        expires_at=e.expires_at,
        error=e.error,
        download_url=f"{base}/{e.id}/download" if ready else None,
    )


def zip_response(storage: StorageAdapter, e: ExportJob, filename: str) -> StreamingResponse:
    """Stream a finished ZIP, or say why not (not ready / ended / file gone)."""
    if e.state == "ready" and e.expires_at <= datetime.now(UTC):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This download has expired")
    if e.state != "ready" or not e.storage_key:
        raise HTTPException(
            status.HTTP_409_CONFLICT
            if e.state in ("queued", "running")
            else status.HTTP_404_NOT_FOUND,
            "This download is not ready" if e.state in ("queued", "running") else "Not available",
        )
    try:
        store = resolve(
            storage, e.storage_backend or "local"
        )  # the provider the ZIP was written to
        present = store.exists(e.storage_key)
    except ProviderUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Storage is unavailable") from None
    if not present:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not available")
    f = store.open(e.storage_key)

    def stream():
        try:
            while chunk := f.read(CHUNK):
                yield chunk
        finally:
            f.close()

    return StreamingResponse(
        stream(),
        media_type="application/zip",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Length": str(e.byte_size),
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
