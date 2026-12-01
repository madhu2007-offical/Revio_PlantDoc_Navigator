import pytest

from backend import db


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "test.db")
    db.init_schema(c)
    yield c
    c.close()


def test_schema_creates_all_tables(conn):
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    names = {r["name"] for r in rows}
    assert {"jobs", "steps", "gate_events", "logs", "escalations", "ai_calls"} <= names


def test_record_ai_call_minimum_fields(conn):
    rid = db.record_ai_call(
        conn,
        purpose="extract_nameplate",
        model="claude-haiku-5-5",
        status="ok",
        job_id="job-ai-1",
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
        cost=0.0001,
        latency_ms=347,
        cached=False,
        request_id="call-xyz",
    )
    assert rid > 0
    row = conn.execute("SELECT * FROM ai_calls WHERE id = ?", (rid,)).fetchone()
    assert row["purpose"] == "extract_nameplate"
    assert row["cached"] == 0
    assert row["status"] == "ok"
    assert row["error"] is None
    assert row["request_id"] == "call-xyz"


def test_record_ai_call_failed_call_has_minimum_shape(conn):
    rid = db.record_ai_call(
        conn,
        purpose="build_checklist",
        model="claude-haiku-5-5",
        status="transport_error",
        error="ConnectError: name not resolved",
    )
    row = conn.execute("SELECT * FROM ai_calls WHERE id = ?", (rid,)).fetchone()
    assert row["status"] == "transport_error"
    assert row["prompt_tokens"] is None
    assert row["cost"] is None
    assert "ConnectError" in row["error"]


def test_insert_and_get_job(conn):
    db.insert_job(
        conn,
        "job-1",
        model="AX-200",
        build_year=2022,
        serial="SN-001",
        manual_id="ax200_rev_c",
        revision="C",
        state="Locked",
        status="open",
    )
    row = db.get_job(conn, "job-1")
    assert row is not None
    assert row["model"] == "AX-200"
    assert row["build_year"] == 2022
    assert row["revision"] == "C"
    assert row["state"] == "Locked"


def test_update_job_state(conn):
    db.insert_job(
        conn, "job-2", model="AX-200", build_year=2019, serial=None,
        manual_id="ax200_rev_b", revision="B", state="Locked", status="open",
    )
    db.update_job_state(conn, "job-2", "StepsUnlocked", "open")
    row = db.get_job(conn, "job-2")
    assert row["state"] == "StepsUnlocked"


def test_insert_step_and_mark_complete(conn):
    db.insert_job(
        conn, "job-3", model="AX-200", build_year=2019, serial=None,
        manual_id="ax200_rev_b", revision="B", state="StepsUnlocked", status="open",
    )
    step_id = db.insert_step(conn, "job-3", 1, "do the thing", "the technician shall", 2)
    assert step_id > 0
    db.mark_step_complete(conn, step_id)
    row = conn.execute("SELECT completed_at FROM steps WHERE id = ?", (step_id,)).fetchone()
    assert row["completed_at"] is not None


def test_gate_events_roundtrip(conn):
    db.insert_job(
        conn, "job-4", model="AX-200", build_year=2019, serial=None,
        manual_id="ax200_rev_b", revision="B", state="Locked", status="open",
    )
    db.log_gate_event(conn, "job-4", "Locked", "Gate1Isolate")
    db.log_gate_event(conn, "job-4", "Gate1Isolate", "Gate2Release", "disconnect locked")
    events = conn.execute(
        "SELECT from_state, to_state, attestation FROM gate_events WHERE job_id=? ORDER BY id",
        ("job-4",),
    ).fetchall()
    assert len(events) == 2
    assert events[0]["from_state"] == "Locked"
    assert events[1]["attestation"] == "disconnect locked"


def test_escalation_and_resolution(conn):
    db.insert_job(
        conn, "job-5", model="AX-200", build_year=None, serial=None,
        manual_id=None, revision=None, state="Locked", status="escalated",
    )
    eid = db.record_escalation(conn, "job-5", "missing_build_year")
    row = conn.execute("SELECT resolved_at, reason FROM escalations WHERE id=?", (eid,)).fetchone()
    assert row["resolved_at"] is None
    assert row["reason"] == "missing_build_year"
    db.resolve_escalation(conn, eid)
    row = conn.execute("SELECT resolved_at FROM escalations WHERE id=?", (eid,)).fetchone()
    assert row["resolved_at"] is not None


def test_log_is_free_form(conn):
    db.log(conn, "info", "boot ok")
    rows = conn.execute("SELECT kind, message FROM logs").fetchall()
    assert len(rows) == 1
    assert rows[0]["kind"] == "info"
    assert rows[0]["message"] == "boot ok"


def test_foreign_keys_on(conn):
    # jobs insert with FK violation on steps
    with pytest.raises(Exception):
        db.insert_step(conn, "no-such-job", 1, "x", "y", 1)
