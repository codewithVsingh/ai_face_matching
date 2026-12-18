"""Integration-test harness: a real PostgreSQL database (`afm_test`) created from the Alembic
migrations, emptied between tests. Needs `docker compose up -d db`; skips otherwise."""

from __future__ import annotations

import io
import itertools
import os
import shutil
import tempfile
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

# Phase 7: the deletion register must never touch the repository's own register directory
os.environ.setdefault("AFM_REGISTER_DIR", tempfile.mkdtemp(prefix="afm-test-register-"))
os.environ.setdefault("AFM_REGISTER_SPOOL_DIR", tempfile.mkdtemp(prefix="afm-test-spool-"))
# Tests must not depend on a developer's own `.env.local`: pin what that file may override to the
# project defaults (the face match threshold the owner chose, 0.40, and malware scanning off - the
# scanning tests switch it on themselves and need no scanner daemon).
os.environ["AFM_MATCH_THRESHOLD"] = "0.40"
os.environ["AFM_MALWARE_SCAN_MODE"] = "off"
# Phase 22: new workspaces start on Pinhole (2 live events, 2,000 Frames). The general suite makes
# many events and photos per workspace, so it runs as a founding workspace (no limits); the billing
# tests switch the plan on themselves. `none`: no payment gateway unless a test asks for the fake one.
os.environ["AFM_NEW_WORKSPACE_PLAN"] = "founders"
os.environ["AFM_BILLING_PROVIDER"] = "none"
# Nor on which storage it uses: `.env.local` may name a cloud bucket as the default and hold its keys.
# The suite must never read or write a hosted bucket, so the default is local disk and the hosted
# providers are unconfigured (an empty value wins over the dotenv files). LOCAL_S3 is left alone: the
# storage tests use the local container.
os.environ["AFM_STORAGE_DEFAULT_PROVIDER"] = "local"
for _provider in ("B2", "IDRIVE_E2"):
    for _key in ("ENDPOINT", "REGION", "BUCKET", "ACCESS_KEY_ID", "SECRET_ACCESS_KEY"):
        os.environ[f"AFM_STORAGE_{_provider}_{_key}"] = ""

from alembic import command
from app.config import get_settings
from app.db import get_db
from app.main import app
from app.ratelimit import reset_all
from app.storage import get_storage
from app.storage.local import LocalDiskStorage

BACKEND = Path(__file__).resolve().parents[1]
# AFM_TEST_DB lets two checkouts (or two runs) use different disposable databases at the same time;
# the default is the name every runbook uses.
TEST_DB = os.environ.get("AFM_TEST_DB", "afm_test")


@pytest.fixture(scope="session")
def test_db_url() -> str:
    base = make_url(get_settings().database_url)
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    except OperationalError:
        pytest.skip("PostgreSQL not reachable - run: docker compose up -d db")
    finally:
        admin.dispose()
    url = base.set(database=TEST_DB).render_as_string(hide_password=False)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")  # also proves the migrations apply to an empty database
    return url


@pytest.fixture(scope="session")
def db_engine(test_db_url):
    engine = create_engine(test_db_url, pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def session_factory(db_engine):
    return sessionmaker(bind=db_engine, autoflush=False, expire_on_commit=False)


def _wipe_register() -> None:
    from app import register, web_security

    d = get_settings().register_dir
    assert "afm-test-register-" in str(d) or os.environ.get("AFM_REGISTER_DIR"), d
    shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(get_settings().register_spool_dir, ignore_errors=True)
    register._invalidate()
    register._verified.clear()
    web_security.ip_ceiling._hits.clear()


@pytest.fixture(autouse=True)
def _clean_db(request):
    """Empty every table before each DB test (only if the test actually uses the database)."""
    if "db_engine" not in request.fixturenames and "client" not in request.fixturenames:
        yield
        return
    engine = request.getfixturevalue("db_engine")
    with engine.begin() as c:
        tables = [
            r[0]
            for r in c.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'"
                )
            )
        ]
        c.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    reset_all()
    _wipe_register()
    yield


@pytest.fixture(autouse=True)
def _never_call_the_ai_provider(monkeypatch):
    """The suite must never spend real provider quota, even when a key is configured locally."""
    from app import ai

    def refuse(*_a, **_k):
        raise AssertionError("a test reached the real AI provider; patch app.ai._post")

    monkeypatch.setattr(ai, "_post", refuse)


@pytest.fixture(autouse=True)
def _no_real_mail(monkeypatch):
    """The suite never talks to a real mail server, whatever the local environment says. A test that
    needs e-mail asks for the `mailbox` fixture."""
    from app import mailer, outbox

    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "")
    monkeypatch.setattr(s, "mail_from_address", "")

    def refuse(_msg):
        raise AssertionError("a test tried to send real e-mail; use the `mailbox` fixture")

    monkeypatch.setattr(mailer, "send", refuse)
    outbox.reset_pause()


class Mailbox:
    """A stand-in mail server: collects what the worker would have sent."""

    def __init__(self, session_factory) -> None:
        self.messages: list = []
        self.fail_with = None  # a mailer.MailError raised for every send
        self._sf = session_factory

    def send(self, msg) -> None:
        if self.fail_with is not None:
            raise self.fail_with
        self.messages.append(msg)

    def deliver(self, now=None) -> int:
        from app import outbox

        with self._sf() as s:
            return outbox.deliver_due(s, now=now)

    def to(self, address: str) -> list:
        return [m for m in self.messages if m["To"] == address]

    @staticmethod
    def text(msg) -> str:
        return msg.get_body(("plain",)).get_content()

    @classmethod
    def links(cls, msg) -> list[str]:
        import re

        return re.findall(r"https?://[^\s<>\"']+", cls.text(msg))


@pytest.fixture
def mailbox(monkeypatch, session_factory) -> Mailbox:
    from app import mailer

    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "mail.example.com")
    monkeypatch.setattr(s, "mail_from_address", "noreply@example.com")
    box = Mailbox(session_factory)
    monkeypatch.setattr(mailer, "send", box.send)
    return box


@pytest.fixture
def storage(tmp_path) -> LocalDiskStorage:
    return LocalDiskStorage(tmp_path / "storage")


@pytest.fixture
def db(session_factory):
    with session_factory() as session:
        yield session


@pytest.fixture
def make_client(session_factory, storage):
    """Factory: each client has its own cookie jar, i.e. is a different logged-in browser."""

    def override_db():
        with session_factory() as s:
            yield s

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_storage] = lambda: storage
    clients: list[TestClient] = []

    def factory() -> TestClient:
        c = TestClient(app)
        clients.append(c)
        return c

    yield factory
    for c in clients:
        c.close()
    app.dependency_overrides.clear()


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


@pytest.fixture
def scripted_engine(make_client):
    """A model-free face engine used by the worker pipeline AND the guest search endpoint."""
    from app.faces import service
    from tests.guest_support import ScriptedEngine

    eng = ScriptedEngine()
    app.dependency_overrides[service.engine_provider] = lambda: lambda: eng
    return eng


@pytest.fixture
def process(session_factory, storage, scripted_engine):
    """Run the background worker until the queue is empty (derivatives + face indexing)."""
    from app.worker import Pipeline, run_one

    pipeline = Pipeline(storage, engine_factory=lambda: scripted_engine)

    def drain(limit: int = 200) -> int:
        n = 0
        while n < limit and run_one(session_factory, pipeline, "test-worker"):
            n += 1
        return n

    return drain


@pytest.fixture
def build_exports(session_factory, storage):
    """Run the worker's ZIP builder until nothing is waiting."""
    from app import exports

    def run(limit: int = 20) -> int:
        n = 0
        while n < limit and exports.run_one(session_factory, storage):
            n += 1
        return n

    return run


_counter = itertools.count(1)
PASSWORD = "correct horse battery staple"


def register(client: TestClient, email: str | None = None, **extra) -> dict:
    n = next(_counter)
    body = {
        "email": email or f"user{n}@example.com",
        "password": PASSWORD,
        "display_name": f"User {n}",
        **extra,
    }
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def owner(client):
    """A registered, logged-in owner (their own organization)."""
    return register(client)


def jpeg_bytes(seed: int = 0, size=(64, 48), exif: Image.Exif | None = None) -> bytes:
    """A small valid JPEG that is unique per seed (so every seed has a different SHA-256)."""
    import random

    rnd = random.Random(seed)
    im = Image.new("RGB", size)
    im.putdata(
        [
            (rnd.randrange(256), rnd.randrange(256), rnd.randrange(256))
            for _ in range(size[0] * size[1])
        ]
    )
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90, **({"exif": exif} if exif else {}))
    return buf.getvalue()


def upload(client: TestClient, event_id: str, data: bytes, name: str = "photo.jpg", **form):
    return client.post(
        f"/api/events/{event_id}/assets",
        files={"file": (name, data, "image/jpeg")},
        data={k: str(v) for k, v in form.items() if v is not None},
    )


def new_event(client: TestClient, name: str = "Wedding") -> dict:
    r = client.post("/api/events", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()
