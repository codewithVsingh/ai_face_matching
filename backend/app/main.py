from typing import Annotated

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import (
    account,
    activity,
    albums,
    assets,
    auth,
    event_exports,
    events,
    grants,
    guest,
    guest_exports,
    people,
    uploads,
)
from app.db import get_db

app = FastAPI(title="AI Face Matching - Event Photo Platform", version="0.3.0")

app.include_router(auth.router)
app.include_router(account.router)
app.include_router(events.router)
app.include_router(albums.router)
app.include_router(assets.router)
app.include_router(uploads.router)
app.include_router(grants.router)
app.include_router(guest.router)
app.include_router(guest_exports.router)
app.include_router(event_exports.router)
app.include_router(people.router)
app.include_router(activity.router)

DbSession = Annotated[Session, Depends(get_db)]


@app.get("/healthz")
def healthz(db: DbSession) -> dict:
    """Liveness + DB + pgvector check."""
    db.execute(text("SELECT 1"))
    has_vector = db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()
    return {"status": "ok", "database": "up", "pgvector": bool(has_vector)}
