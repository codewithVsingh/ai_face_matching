from typing import Annotated

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db

app = FastAPI(title="AI Face Matching - Event Photo Platform", version="0.1.0")

DbSession = Annotated[Session, Depends(get_db)]


@app.get("/healthz")
def healthz(db: DbSession) -> dict:
    """Liveness + DB + pgvector check."""
    db.execute(text("SELECT 1"))
    has_vector = db.execute(
        text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
    ).scalar()
    return {"status": "ok", "database": "up", "pgvector": bool(has_vector)}
