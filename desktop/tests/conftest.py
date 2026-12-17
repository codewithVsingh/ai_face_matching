"""Shared fixtures. Everything is synthetic: images are generated here, nothing real is read."""

from __future__ import annotations

import pytest

from eventlens_desktop import store
from tests.fakeserver import FakeServer


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("EVENTLENS_DESKTOP_HOME", str(tmp_path / "home"))
    store.init()
    return tmp_path / "home"


@pytest.fixture
def server():
    return FakeServer()


@pytest.fixture
def photos(tmp_path):
    d = tmp_path / "photos"
    d.mkdir()
    return d
