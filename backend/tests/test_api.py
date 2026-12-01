"""API-level tests for backend/main.py. Specifically: proving that the
GET /api/jobs/{id}/state endpoint never exposes a step the state machine
has not released. The frontend is not a security boundary here."""

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import db, main
from backend.gates import GateMachine
from backend.nexus import NexusClient


MANUAL_PAGES = [
    {"page": 1, "text": "AX-200 overview page."},
    {"page": 2, "text": "The technician shall open the upstream disconnect switch at the motor control center."},
    {"page": 3, "text": "The technician shall open the manual blowdown valve and observe zero psig."},
    {"page": 4, "text": "Manual drain procedure."},
]


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Isolate every test to its own DB and clear the in-memory job store so
    # /state assertions are not contaminated by other tests' jobs.
    db_path = tmp_path / "plantdoc.db"
    schema = db.connect(db_path)
    db.init_schema(schema)
    schema.close()

    def _override_db():
        conn = db.connect(db_path)
        try:
            yield conn
        finally:
            conn.close()

    # A sentinel NexusClient — these state-machine tests do not call out,
    # but creating one would fail without env vars. Overriding it with None
    # is enough because no state-machine route touches it.
    def _override_nexus():
        return None  # intentionally unused by routes under test

    main._jobs.clear()
    main.app.dependency_overrides[main.get_db] = _override_db
    main.app.dependency_overrides[main.get_nexus] = _override_nexus
    with TestClient(main.app) as c:
        yield c
    main.app.dependency_overrides.clear()
    main._jobs.clear()


def _install_checklist(job_id: str, steps: int, revision: str = "B", manual_id: str = "ax200_rev_b") -> None:
    """Shortcut: skip /nameplate + /confirm + /fault (which call Nexus) and
    put the job straight into the state the gate machine tests need."""
    ctx = main._jobs[job_id]
    ctx.manual_id = manual_id
    ctx.revision = revision
    ctx.manual_pages = MANUAL_PAGES
    ctx.checklist = [
        {
            "page": 4,
            "quote": "manual drain procedure",
            "text": f"Step {i}",
        }
        for i in range(1, steps + 1)
    ]
    ctx.machine = GateMachine(steps_total=steps)
    ctx.machine.arm()  # Locked → Gate1Isolate


# ---------- /state contract -------------------------------------------------


def test_state_on_fresh_job_has_no_steps(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    r = client.get(f"/api/jobs/{job_id}/state")
    assert r.status_code == 200
    data = r.json()
    assert "steps" not in data
    assert data["state"] == "Locked"
    assert data["job_id"] == job_id
    assert data["manual_id"] is None


def test_state_at_each_gate_has_no_steps_but_carries_gate_text(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    _install_checklist(job_id, steps=3)

    data = client.get(f"/api/jobs/{job_id}/state").json()
    assert data["state"] == "Gate1Isolate"
    assert "steps" not in data
    assert data["gate"]["page"] == 2
    assert "upstream disconnect switch" in data["gate"]["text"]

    client.post(f"/api/jobs/{job_id}/gate", json={"attestation": "LOTO done"})
    data = client.get(f"/api/jobs/{job_id}/state").json()
    assert data["state"] == "Gate2Release"
    assert "steps" not in data
    assert data["gate"]["page"] == 3

    client.post(f"/api/jobs/{job_id}/gate", json={"attestation": "blowdown open"})
    data = client.get(f"/api/jobs/{job_id}/state").json()
    assert data["state"] == "VerifyZeroEnergy"
    assert "steps" not in data


def test_steps_appear_one_at_a_time_after_unlock(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    _install_checklist(job_id, steps=3)

    client.post(f"/api/jobs/{job_id}/gate", json={"attestation": "a"})
    client.post(f"/api/jobs/{job_id}/gate", json={"attestation": "b"})
    client.post(f"/api/jobs/{job_id}/gate", json={"attestation": "c"})

    data = client.get(f"/api/jobs/{job_id}/state").json()
    assert data["state"] == "StepsUnlocked"
    assert [s["text"] for s in data["steps"]] == ["Step 1"]
    assert data["steps_completed"] == 0
    assert data["steps_total"] == 3

    client.post(f"/api/jobs/{job_id}/step")
    data = client.get(f"/api/jobs/{job_id}/state").json()
    assert [s["text"] for s in data["steps"]] == ["Step 1", "Step 2"]
    assert data["steps_completed"] == 1

    client.post(f"/api/jobs/{job_id}/step")
    data = client.get(f"/api/jobs/{job_id}/state").json()
    assert [s["text"] for s in data["steps"]] == ["Step 1", "Step 2", "Step 3"]

    client.post(f"/api/jobs/{job_id}/step")
    data = client.get(f"/api/jobs/{job_id}/state").json()
    assert data["state"] == "Completed"


def test_mismatch_pauses_and_hides_steps(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    _install_checklist(job_id, steps=2)

    # Advance to steps unlocked, confirm step 1, then pause.
    for _ in range(3):
        client.post(f"/api/jobs/{job_id}/gate", json={"attestation": "ok"})
    client.post(f"/api/jobs/{job_id}/step")

    data = client.get(f"/api/jobs/{job_id}/state").json()
    assert len(data["steps"]) == 2  # sanity

    client.post(f"/api/jobs/{job_id}/mismatch", json={"reason": "nameplate reads AX-201"})

    data = client.get(f"/api/jobs/{job_id}/state").json()
    assert data["state"] == "Paused"
    assert "steps" not in data
    assert data["paused_from"] == "StepsUnlocked"
    assert "AX-201" in data["pause_reason"]


# ---------- enforcement: can't skip past the state machine -----------------


def test_step_before_gates_returns_409(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    _install_checklist(job_id, steps=2)
    r = client.post(f"/api/jobs/{job_id}/step")
    assert r.status_code == 409


def test_gate_when_not_at_a_gate_returns_409(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    _install_checklist(job_id, steps=1)
    # Confirm all three gates then try /gate again — nothing left to confirm.
    for _ in range(3):
        client.post(f"/api/jobs/{job_id}/gate", json={"attestation": "ok"})
    r = client.post(f"/api/jobs/{job_id}/gate", json={"attestation": "ok"})
    assert r.status_code == 409
    assert "not at a gate" in r.json()["detail"].lower() or "state is stepsunlocked" in r.json()["detail"].lower()


def test_audio_for_unreleased_step_returns_409(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    _install_checklist(job_id, steps=3)

    # Pre-unlock — cannot speak any step.
    r = client.get(f"/api/jobs/{job_id}/audio/1")
    assert r.status_code == 409

    # After unlock but before completing step 1, step 2 is still locked.
    for _ in range(3):
        client.post(f"/api/jobs/{job_id}/gate", json={"attestation": "ok"})
    r = client.get(f"/api/jobs/{job_id}/audio/2")
    assert r.status_code == 409


# ---------- nameplate + rules routing --------------------------------------


def test_confirm_routes_known_year_to_rev_b(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    r = client.post(f"/api/jobs/{job_id}/confirm",
                    json={"model": "AX-200", "serial": "SN-1", "year": 2019})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "MATCH"
    assert body["revision"] == "B"
    assert body["manual_id"] == "ax200_rev_b"


def test_confirm_missing_year_escalates(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    r = client.post(f"/api/jobs/{job_id}/confirm",
                    json={"model": "AX-200", "serial": "SN-1", "year": None})
    body = r.json()
    assert body["status"] == "ESCALATE"
    assert body["reason"] == "missing_build_year"


def test_confirm_implausible_year_escalates(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    r = client.post(f"/api/jobs/{job_id}/confirm",
                    json={"model": "AX-200", "serial": "SN-1", "year": 1990})
    body = r.json()
    assert body["status"] == "ESCALATE"
    assert body["reason"] == "implausible_build_year"


def test_confirm_2021_without_serial_is_ambiguous(client):
    # Running-cut-in boundary: the API must surface AMBIGUOUS, not silently
    # pick a revision. The frontend branches on this value to stop the flow.
    job_id = client.post("/api/jobs").json()["job_id"]
    r = client.post(f"/api/jobs/{job_id}/confirm",
                    json={"model": "AX-200", "serial": None, "year": 2021})
    body = r.json()
    assert body["status"] == "AMBIGUOUS"
    assert body["reason"] == "serial_required_for_2021"
    assert body["manual_id"] is None


def test_confirm_2021_with_serial_routes_cleanly(client):
    job_id_lo = client.post("/api/jobs").json()["job_id"]
    r = client.post(f"/api/jobs/{job_id_lo}/confirm",
                    json={"model": "AX-200", "serial": "SN-4399", "year": 2021})
    assert r.json()["revision"] == "B"

    job_id_hi = client.post("/api/jobs").json()["job_id"]
    r = client.post(f"/api/jobs/{job_id_hi}/confirm",
                    json={"model": "AX-200", "serial": "SN-4471-C", "year": 2021})
    assert r.json()["revision"] == "C"


def test_fault_before_confirm_returns_409(client):
    job_id = client.post("/api/jobs").json()["job_id"]
    r = client.post(f"/api/jobs/{job_id}/fault", data={"text": "leak"})
    assert r.status_code == 409


# ---------- supervisor view ------------------------------------------------


def test_supervisor_lists_jobs_with_gate_and_escalation_counts(client):
    a = client.post("/api/jobs").json()["job_id"]
    b = client.post("/api/jobs").json()["job_id"]
    # Escalate b
    client.post(f"/api/jobs/{b}/confirm",
                json={"model": "AX-200", "serial": "SN-1", "year": None})

    data = client.get("/api/supervisor").json()
    ids = {row["job_id"] for row in data["jobs"]}
    assert a in ids and b in ids
    row_b = next(r for r in data["jobs"] if r["job_id"] == b)
    assert row_b["escalations"] >= 1
    assert row_b["status"] == "escalated"


# ---------- unknown job routes 404 -----------------------------------------


def test_state_for_unknown_job_returns_404(client):
    r = client.get("/api/jobs/does-not-exist/state")
    assert r.status_code == 404


# ---------- platform health probe -----------------------------------------


def test_health_returns_ok_without_db_or_nexus(client):
    # Platform probes (Render, uptime monitors) must never burn a token
    # or depend on the DB. This locks the shape.
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
