from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import (
    account,
    account_mail,
    account_security,
    account_settings,
    activity,
    admin,
    ai,
    ai_delivery,
    albums,
    assets,
    auth,
    billing,
    collections,
    crm_core,
    crm_docs,
    crm_ops,
    crm_public,
    crm_reports,
    dashboard,
    design,
    drive,
    email_status,
    event_exports,
    event_review,
    event_team,
    events,
    favourite_lists,
    grants,
    guest,
    guest_corporate,
    guest_exports,
    guest_extras,
    guest_preview,
    guest_proofing,
    guest_uploads,
    highlights,
    invitation_guests,
    invitations,
    invite_public,
    lead_public,
    messaging,
    notifications,
    people,
    proofing,
    removal_requests,
    studio_payments,
    uploads,
    workspace_safety,
    workspaces,
)
from app.api import analytics as analytics_api
from app.api import design_templates as design_templates_api
from app.api import device as device_api
from app.api import gallery_access as gallery_access_api
from app.api import leads as leads_api
from app.api import photo_interest as photo_interest_api
from app.api import portfolio as portfolio_api
from app.api import privacy as privacy_api
from app.api import sponsors as sponsors_api
from app.api import watermark_presets as watermark_presets_api
from app.billing.entitlements import PlanLimit
from app.config import get_settings
from app.db import get_db
from app.ratelimit import RateLimited
from app.register import RegisterError
from app.web_security import SecurityMiddleware, validate_runtime_config

validate_runtime_config()
_settings = get_settings()
_dev = _settings.env == "dev"


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """Tell the administrators when the background worker goes silent (22.7). Not run under the tests."""
    import sys
    import threading

    stop = threading.Event()
    if "pytest" not in sys.modules:
        from app import ops_health

        threading.Thread(target=ops_health.watch, args=(stop,), name="worker-watch", daemon=True).start()
    yield
    stop.set()


app = FastAPI(
    lifespan=_lifespan,
    title="AI Face Matching - Event Photo Platform",
    version="0.3.0",
    # the interactive API docs are a development tool: not served outside development
    docs_url="/docs" if _dev else None,
    redoc_url="/redoc" if _dev else None,
    openapi_url="/openapi.json" if _dev else None,
)
if _settings.origin_list(_settings.cors_origins):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_settings.origin_list(_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
app.add_middleware(SecurityMiddleware)  # added last = outermost: it sees every request first


@app.exception_handler(RegisterError)
async def _register_unavailable(_request: Request, _exc: RegisterError) -> JSONResponse:
    # a deletion that cannot be recorded durably is not performed (the transaction never commits)
    return JSONResponse(
        status_code=503,
        content={
            "detail": "The deletion could not be recorded safely, so nothing was deleted. Try later.",
            "code": "register_unavailable",
        },
    )


@app.exception_handler(PlanLimit)
def plan_limit_handler(_request: Request, exc: PlanLimit) -> JSONResponse:
    """22.5: endpoints raise a plan refusal; the answer has the same shape as the older explicit ones."""
    err = exc.http()
    return JSONResponse(status_code=err.status_code, content={"detail": err.detail})


@app.exception_handler(RateLimited)
async def _rate_limited(_request: Request, exc: RateLimited) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={
            "detail": exc.detail,
            "code": "rate_limited",
            "retry_after_seconds": exc.retry_after,
        },
        headers={"Retry-After": str(exc.retry_after)},
    )


app.include_router(auth.router)
app.include_router(account.router)
app.include_router(account_security.router)
app.include_router(workspace_safety.router)
app.include_router(privacy_api.guest_router)
app.include_router(privacy_api.public_router)
app.include_router(privacy_api.router)
app.include_router(events.router)
app.include_router(event_team.router)
app.include_router(event_team.bulk_router)
app.include_router(dashboard.router)
app.include_router(ai.router)
app.include_router(albums.router)
app.include_router(drive.router)
app.include_router(assets.router)
app.include_router(uploads.router)
app.include_router(grants.router)
app.include_router(highlights.router)
app.include_router(design.router)
app.include_router(collections.router)
app.include_router(guest_preview.router)
app.include_router(guest.router)
app.include_router(guest_extras.router)
app.include_router(guest_uploads.router)
app.include_router(favourite_lists.guest_router)
app.include_router(favourite_lists.public_router)
app.include_router(favourite_lists.staff_router)
app.include_router(gallery_access_api.router)
app.include_router(guest_proofing.router)
app.include_router(invitations.router)
app.include_router(invitation_guests.router)
app.include_router(invite_public.router)
app.include_router(analytics_api.router)
app.include_router(analytics_api.public_router)
app.include_router(photo_interest_api.router)
app.include_router(sponsors_api.router)
app.include_router(design_templates_api.router)
app.include_router(watermark_presets_api.router)
app.include_router(leads_api.router)
app.include_router(crm_core.router)
app.include_router(crm_core.events_router)
app.include_router(crm_ops.router)
app.include_router(crm_ops.events_router)
app.include_router(crm_docs.router)
app.include_router(crm_reports.router)
app.include_router(crm_public.router)
app.include_router(studio_payments.router)
app.include_router(studio_payments.public_router)
app.include_router(portfolio_api.router)
app.include_router(portfolio_api.public_router)
app.include_router(portfolio_api.pages_router)
app.include_router(portfolio_api.internal_router)
app.include_router(device_api.router)
app.include_router(guest_corporate.router)
app.include_router(lead_public.router)
app.include_router(proofing.router)
app.include_router(guest_exports.router)
app.include_router(event_exports.router)
app.include_router(people.router)
app.include_router(removal_requests.router)
app.include_router(ai_delivery.router)
app.include_router(activity.router)
app.include_router(workspaces.router)
app.include_router(workspaces.public_router)
app.include_router(notifications.router)
app.include_router(account_settings.router)
app.include_router(email_status.router)
app.include_router(event_review.router)
app.include_router(billing.router)
app.include_router(billing.webhook_router)
app.include_router(messaging.account_router)
app.include_router(messaging.public_router)
app.include_router(messaging.router)
app.include_router(account_mail.router)
app.include_router(admin.router)

DbSession = Annotated[Session, Depends(get_db)]


@app.get("/healthz")
def healthz(db: DbSession) -> dict:
    """Liveness + DB + pgvector check."""
    db.execute(text("SELECT 1"))
    has_vector = db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()
    return {"status": "ok", "database": "up", "pgvector": bool(has_vector)}
