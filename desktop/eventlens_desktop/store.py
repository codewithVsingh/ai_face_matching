"""The desktop app's own database (SQLite, WAL). It holds settings, watched folders, the upload
queue, the history and the culling results. It never holds a selfie, a face embedding or a token:
the device token lives in secrets.py.

Connections are short-lived (one per call) so the upload thread, the culling thread and the local
web server never share one."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from eventlens_desktop import paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS setting (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS folder (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT NOT NULL UNIQUE,
  event_id TEXT NOT NULL,
  event_name TEXT NOT NULL DEFAULT '',
  album_id TEXT,
  keep_subfolders INTEGER NOT NULL DEFAULT 1,
  auto_upload INTEGER NOT NULL DEFAULT 1,
  created_at REAL NOT NULL,
  last_scan_at REAL
);
CREATE TABLE IF NOT EXISTS seen (
  folder_id INTEGER NOT NULL,
  path TEXT NOT NULL,
  size INTEGER NOT NULL,
  mtime REAL NOT NULL,
  first_seen REAL NOT NULL,
  queued INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (folder_id, path)
);
CREATE TABLE IF NOT EXISTS job (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  folder_id INTEGER,
  path TEXT NOT NULL,
  event_id TEXT NOT NULL,
  album_id TEXT,
  relative_path TEXT,
  state TEXT NOT NULL DEFAULT 'queued',
  size INTEGER NOT NULL DEFAULT 0,
  sent INTEGER NOT NULL DEFAULT 0,
  sha256 TEXT,
  upload_id TEXT,
  idem_key TEXT NOT NULL,
  note TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  asset_id TEXT,
  converted_from TEXT,
  src_mtime REAL,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL,
  UNIQUE (path, event_id)
);
CREATE INDEX IF NOT EXISTS ix_job_state ON job (state, id);
CREATE TABLE IF NOT EXISTS history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at REAL NOT NULL,
  path TEXT NOT NULL,
  event_id TEXT NOT NULL,
  event_name TEXT NOT NULL DEFAULT '',
  outcome TEXT NOT NULL,
  size INTEGER NOT NULL DEFAULT 0,
  note TEXT
);
CREATE TABLE IF NOT EXISTS hashcache (
  path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL, sha256 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cull_set (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'scanning',
  total INTEGER NOT NULL DEFAULT 0,
  done INTEGER NOT NULL DEFAULT 0,
  prefs TEXT NOT NULL DEFAULT '{}',
  note TEXT,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS cull_item (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  set_id INTEGER NOT NULL,
  path TEXT NOT NULL,
  rel TEXT NOT NULL,
  size INTEGER NOT NULL,
  mtime REAL NOT NULL,
  taken REAL,
  sha256 TEXT,
  phash TEXT,
  width INTEGER,
  height INTEGER,
  sharp REAL,
  face_sharp REAL,
  dark REAL,
  bright REAL,
  mean_luma REAL,
  faces INTEGER,
  eye_open REAL,
  eyes_note TEXT,
  group_id INTEGER,
  group_best INTEGER NOT NULL DEFAULT 0,
  exact_of INTEGER,
  error TEXT,
  override TEXT,
  UNIQUE (set_id, path)
);
CREATE INDEX IF NOT EXISTS ix_cull_item_set ON cull_item (set_id);
"""


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(paths.state_db(), timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    con = connect()
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init() -> None:
    with db() as c:
        c.executescript(SCHEMA)


def get_setting(key: str, default=None):
    with db() as c:
        row = c.execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key: str, value) -> None:
    with db() as c:
        c.execute(
            "INSERT INTO setting (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )


def now() -> float:
    return time.time()


def rows(sql: str, args: tuple = ()) -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def one(sql: str, args: tuple = ()) -> dict | None:
    with db() as c:
        r = c.execute(sql, args).fetchone()
    return dict(r) if r else None


def path_key(p: str | Path) -> str:
    """The form in which a path is stored (absolute, forward slashes)."""
    return str(Path(p).resolve()).replace("\\", "/")
