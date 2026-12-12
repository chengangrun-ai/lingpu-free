"""SQLite 数据层。用标准库 sqlite3，不需要额外依赖，零配置。"""
import sqlite3
import json
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

from .config import DB_PATH

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    username    TEXT NOT NULL UNIQUE,
    password    TEXT NOT NULL,
    display     TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL,
    is_admin    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    bpm         REAL NOT NULL DEFAULT 120,
    time_sig    TEXT NOT NULL DEFAULT '4/4',
    key_sig     TEXT NOT NULL DEFAULT 'C',
    data        TEXT NOT NULL,          -- 完整工程 JSON（tracks/notes/chords）
    source      TEXT NOT NULL DEFAULT 'manual',  -- manual|omr|midi|audio|ai
    visibility  TEXT NOT NULL DEFAULT 'private', -- private|public
    license     TEXT NOT NULL DEFAULT '',        -- 曲库授权信息
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_projects_public ON projects(visibility, updated_at DESC);

CREATE TABLE IF NOT EXISTS jobs (
    id          TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    kind        TEXT NOT NULL,          -- omr|audio|ai
    status      TEXT NOT NULL,          -- queued|running|done|failed
    progress    INTEGER NOT NULL DEFAULT 0,
    message     TEXT NOT NULL DEFAULT '',
    result      TEXT,                   -- JSON
    error       TEXT,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_user ON jobs(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS files (
    id          TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    kind        TEXT NOT NULL,          -- audio|image|pdf|midi
    filename    TEXT NOT NULL,
    path        TEXT NOT NULL,
    size        INTEGER NOT NULL,
    mime        TEXT NOT NULL DEFAULT '',
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS favorites (
    user_id     INTEGER NOT NULL,
    project_id  TEXT NOT NULL,
    created_at  REAL NOT NULL,
    PRIMARY KEY (user_id, project_id)
);

CREATE TABLE IF NOT EXISTS comments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  TEXT NOT NULL,
    user_id     INTEGER NOT NULL,
    body        TEXT NOT NULL,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_project ON comments(project_id, created_at);
"""


def init_db() -> None:
    with connect() as con:
        con.executescript(SCHEMA)
        _migrate_columns(con)


def _migrate_columns(con) -> None:
    """给老库补新列（SQLite 没有 ADD COLUMN IF NOT EXISTS，只能自己查）。"""
    wanted = {
        "projects": {
            "lyrics_json": "TEXT",      # 人声谱 + 歌词对齐结果
        },
    }
    for table, cols in wanted.items():
        try:
            have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        except Exception:  # noqa: BLE001
            continue
        for col, ctype in cols.items():
            if col in have:
                continue
            try:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ctype}")
                print(f"[db] added column {table}.{col}", flush=True)
            except Exception as exc:  # noqa: BLE001
                print(f"[db] add {table}.{col} failed: {exc}", flush=True)


@contextmanager
def connect():
    # 抓取器多线程并发写，必须给足锁等待，否则前端请求会被写锁卡到超时
    con = sqlite3.connect(DB_PATH, timeout=60, check_same_thread=False)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA busy_timeout=60000")
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(r) for r in rows]


def jload(s: Any, default=None):
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default


def jdump(o: Any) -> str:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def now() -> float:
    return time.time()
