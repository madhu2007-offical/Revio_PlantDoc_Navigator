"""SQLite persistence for jobs, steps, gate events, logs, and escalations."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id            TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL,
    model         TEXT,
    build_year    INTEGER,
    serial        TEXT,
    manual_id     TEXT,
    revision      TEXT,
    state         TEXT NOT NULL,
    status        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS steps (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id        TEXT NOT NULL REFERENCES jobs(id),
    position      INTEGER NOT NULL,
    text          TEXT NOT NULL,
    quote         TEXT NOT NULL,
    page          INTEGER NOT NULL,
    completed_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_steps_job ON steps(job_id, position);

CREATE TABLE IF NOT EXISTS gate_events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id        TEXT NOT NULL REFERENCES jobs(id),
    at            TEXT NOT NULL,
    from_state    TEXT NOT NULL,
    to_state      TEXT NOT NULL,
    attestation   TEXT
);
CREATE INDEX IF NOT EXISTS idx_gate_events_job ON gate_events(job_id, at);

CREATE TABLE IF NOT EXISTS logs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id        TEXT,
    at            TEXT NOT NULL,
    kind          TEXT NOT NULL,
    message       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS escalations (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id        TEXT NOT NULL REFERENCES jobs(id),
    at            TEXT NOT NULL,
    reason        TEXT NOT NULL,
    resolved_at   TEXT
);

CREATE TABLE IF NOT EXISTS ai_calls (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id             TEXT,
    purpose            TEXT NOT NULL,
    model              TEXT NOT NULL,
    prompt_tokens      INTEGER,
    completion_tokens  INTEGER,
    total_tokens       INTEGER,
    cost               REAL,
    latency_ms         INTEGER,
    cached             INTEGER NOT NULL DEFAULT 0,
    request_id         TEXT,
    created_at         TEXT NOT NULL,
    status             TEXT NOT NULL,
    error              TEXT
);
CREATE INDEX IF NOT EXISTS idx_ai_calls_job ON ai_calls(job_id, created_at);
CREATE INDEX IF NOT EXISTS idx_ai_calls_purpose ON ai_calls(purpose, created_at);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str | Path) -> sqlite3.Connection:
    # check_same_thread=False so a connection can hand off between the
    # thread that opens it (a FastAPI sync dependency) and the thread that
    # uses it (an async route handler running on the event loop). Each
    # request still gets its own connection, so there is no cross-request
    # sharing of a single connection object.
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def insert_job(
    conn: sqlite3.Connection,
    job_id: str,
    *,
    model: Optional[str],
    build_year: Optional[int],
    serial: Optional[str],
    manual_id: Optional[str],
    revision: Optional[str],
    state: str,
    status: str,
) -> None:
    conn.execute(
        "INSERT INTO jobs (id, created_at, model, build_year, serial, manual_id, revision, state, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (job_id, _now(), model, build_year, serial, manual_id, revision, state, status),
    )
    conn.commit()


def update_job_state(conn: sqlite3.Connection, job_id: str, state: str, status: str) -> None:
    conn.execute("UPDATE jobs SET state = ?, status = ? WHERE id = ?", (state, status, job_id))
    conn.commit()


def get_job(conn: sqlite3.Connection, job_id: str) -> Optional[sqlite3.Row]:
    cur = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,))
    return cur.fetchone()


def insert_step(
    conn: sqlite3.Connection,
    job_id: str,
    position: int,
    text: str,
    quote: str,
    page: int,
) -> int:
    cur = conn.execute(
        "INSERT INTO steps (job_id, position, text, quote, page) VALUES (?, ?, ?, ?, ?)",
        (job_id, position, text, quote, page),
    )
    conn.commit()
    return int(cur.lastrowid)


def mark_step_complete(conn: sqlite3.Connection, step_id: int) -> None:
    conn.execute("UPDATE steps SET completed_at = ? WHERE id = ?", (_now(), step_id))
    conn.commit()


def log_gate_event(
    conn: sqlite3.Connection,
    job_id: str,
    from_state: str,
    to_state: str,
    attestation: Optional[str] = None,
) -> None:
    conn.execute(
        "INSERT INTO gate_events (job_id, at, from_state, to_state, attestation) VALUES (?, ?, ?, ?, ?)",
        (job_id, _now(), from_state, to_state, attestation),
    )
    conn.commit()


def log(conn: sqlite3.Connection, kind: str, message: str, job_id: Optional[str] = None) -> None:
    conn.execute(
        "INSERT INTO logs (job_id, at, kind, message) VALUES (?, ?, ?, ?)",
        (job_id, _now(), kind, message),
    )
    conn.commit()


def record_escalation(conn: sqlite3.Connection, job_id: str, reason: str) -> int:
    cur = conn.execute(
        "INSERT INTO escalations (job_id, at, reason) VALUES (?, ?, ?)",
        (job_id, _now(), reason),
    )
    conn.commit()
    return int(cur.lastrowid)


def resolve_escalation(conn: sqlite3.Connection, escalation_id: int) -> None:
    conn.execute("UPDATE escalations SET resolved_at = ? WHERE id = ?", (_now(), escalation_id))
    conn.commit()


def record_ai_call(
    conn: sqlite3.Connection,
    *,
    purpose: str,
    model: str,
    status: str,
    job_id: Optional[str] = None,
    prompt_tokens: Optional[int] = None,
    completion_tokens: Optional[int] = None,
    total_tokens: Optional[int] = None,
    cost: Optional[float] = None,
    latency_ms: Optional[int] = None,
    cached: bool = False,
    request_id: Optional[str] = None,
    error: Optional[str] = None,
) -> int:
    """Insert one row into ai_calls. Called for EVERY Nexus request, including
    failures and cache hits — cost measurement in Cluster F depends on it."""
    cur = conn.execute(
        "INSERT INTO ai_calls (job_id, purpose, model, prompt_tokens, completion_tokens, "
        "total_tokens, cost, latency_ms, cached, request_id, created_at, status, error) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            job_id, purpose, model, prompt_tokens, completion_tokens, total_tokens,
            cost, latency_ms, 1 if cached else 0, request_id, _now(), status, error,
        ),
    )
    conn.commit()
    return int(cur.lastrowid)
