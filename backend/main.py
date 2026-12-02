"""FastAPI routes for PlantDoc Navigator.

Rules of the road:
- Every route that returns checklist data goes through
  gates.accessible_payload. Step N+1 is ABSENT from the response until N
  is confirmed by the state machine — not merely hidden.
- Typed Nexus errors (NexusSchemaError, NexusHTTPError, NexusTransportError)
  map to HTTP 502 so a caller never receives a partial result.
- No image resizing, no caching, no response-length caps — this is the
  unoptimised baseline Cluster F will measure against.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from backend import db, gates, retrieval, rules, sanitizer, validators
from backend.gates import GateError, GateMachine, GateState
from backend.nexus import (
    NexusClient,
    NexusError,
    NexusHTTPError,
    NexusSchemaError,
    NexusTransportError,
)
from backend.rules import RouteStatus


REPO = Path(__file__).resolve().parent.parent
MANUALS_DIR = REPO / "data" / "manuals"
FRONTEND_DIR = REPO / "frontend"
DB_PATH = REPO / "plantdoc.db"

load_dotenv(REPO / ".env")


# --- in-memory job store ----------------------------------------------------
# Single-process demo; durable rows still live in SQLite. The machine itself
# is held in memory because reconstructing a GateMachine with its history
# from gate_events on every request would obscure the state-machine rule
# this cluster is here to demonstrate.


@dataclass
class JobContext:
    machine: GateMachine
    manual_id: Optional[str] = None
    revision: Optional[str] = None
    manual_pages: list[dict] = field(default_factory=list)
    checklist: list[dict] = field(default_factory=list)
    model: Optional[str] = None
    serial: Optional[str] = None
    year: Optional[int] = None
    confidence: Optional[float] = None
    transcript: Optional[str] = None


_jobs: dict[str, JobContext] = {}
_jobs_lock = threading.Lock()


def _get_job(job_id: str) -> JobContext:
    with _jobs_lock:
        ctx = _jobs.get(job_id)
    if ctx is None:
        raise HTTPException(404, detail="job not found")
    return ctx


def _put_job(job_id: str, ctx: JobContext) -> None:
    with _jobs_lock:
        _jobs[job_id] = ctx


def _load_manual(manual_id: str) -> list[dict]:
    path = MANUALS_DIR / f"{manual_id}.json"
    if not path.exists():
        raise HTTPException(500, detail=f"manual {manual_id} missing on disk")
    return json.loads(path.read_text(encoding="utf-8"))


def _page_text(pages: list[dict], page_no: int) -> str:
    for p in pages:
        if p.get("page") == page_no:
            return str(p.get("text", ""))
    return ""


def _gate_descriptor(ctx: JobContext, state: GateState) -> Optional[dict]:
    """Verbatim manual text the technician must confirm at the current gate.
    Rendered as plain text by the frontend — never as HTML."""
    if state is GateState.GATE1_ISOLATE:
        return {"name": "Hazardous Energy Isolation", "page": 2, "text": _page_text(ctx.manual_pages, 2)}
    if state is GateState.GATE2_RELEASE:
        return {"name": "Pressure Release", "page": 3, "text": _page_text(ctx.manual_pages, 3)}
    if state is GateState.VERIFY_ZERO_ENERGY:
        return {
            "name": "Verify Zero-Energy State",
            "page": 3,
            "text": (
                "Verify the receiver pressure gauge indicates zero psig and "
                "that voltmeter readings at the drive motor terminals confirm no "
                "electrical energy remains, before any fitting is loosened."
            ),
        }
    return None


# --- db / nexus dependencies ------------------------------------------------


def _ensure_schema() -> None:
    conn = db.connect(DB_PATH)
    try:
        db.init_schema(conn)
    finally:
        conn.close()


_ensure_schema()


def get_db():
    conn = db.connect(DB_PATH)
    try:
        yield conn
    finally:
        conn.close()


def get_nexus(conn: sqlite3.Connection = Depends(get_db)) -> NexusClient:
    return NexusClient(conn)


# --- app --------------------------------------------------------------------


app = FastAPI(title="PlantDoc Navigator")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(NexusSchemaError)
async def _handle_schema(_req: Request, exc: NexusSchemaError):
    return JSONResponse(
        status_code=502,
        content={"detail": "model returned invalid output after retry", "kind": "schema"},
    )


@app.exception_handler(NexusHTTPError)
async def _handle_http(_req: Request, exc: NexusHTTPError):
    return JSONResponse(
        status_code=502,
        content={"detail": f"nexus upstream {exc.status_code}", "kind": "upstream"},
    )


@app.exception_handler(NexusTransportError)
async def _handle_transport(_req: Request, exc: NexusTransportError):
    return JSONResponse(
        status_code=502,
        content={"detail": "nexus transport failure", "kind": "transport"},
    )


# --- routes -----------------------------------------------------------------


@app.get("/api/health")
def health():
    """Liveness probe. No DB call, no Nexus call — platform health checks
    must never burn a token or touch the database. Registered under /api/
    so the static-files mount cannot shadow it."""
    return {"status": "ok"}


@app.post("/api/jobs")
def create_job(conn: sqlite3.Connection = Depends(get_db)):
    job_id = f"job-{uuid.uuid4().hex[:12]}"
    _put_job(job_id, JobContext(machine=GateMachine(steps_total=0)))
    db.insert_job(
        conn, job_id,
        model=None, build_year=None, serial=None,
        manual_id=None, revision=None,
        state="Locked", status="open",
    )
    return {"job_id": job_id}


@app.post("/api/jobs/{job_id}/nameplate")
async def post_nameplate(
    job_id: str,
    file: UploadFile = File(...),
    client: NexusClient = Depends(get_nexus),
):
    ctx = _get_job(job_id)
    image_bytes = await file.read()
    mime = file.content_type or "image/png"
    result = client.extract_nameplate(image_bytes, mime=mime, job_id=job_id)
    ctx.model = result.model
    ctx.serial = result.serial
    ctx.year = result.year
    ctx.confidence = result.confidence
    return result.model_dump()


class ConfirmFields(BaseModel):
    # Pydantic v2 treats `model_*` as protected; allow the field name "model".
    model_config = ConfigDict(protected_namespaces=())
    model: Optional[str] = None
    serial: Optional[str] = None
    year: Optional[int] = None


@app.post("/api/jobs/{job_id}/confirm")
def post_confirm(
    job_id: str,
    body: ConfirmFields,
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = _get_job(job_id)
    ctx.model = body.model
    ctx.serial = body.serial
    ctx.year = body.year
    result = rules.match(body.model or "", body.year, serial=body.serial)

    conn.execute(
        "UPDATE jobs SET model=?, build_year=?, serial=? WHERE id=?",
        (body.model, body.year, body.serial, job_id),
    )
    conn.commit()

    if result.status is RouteStatus.MATCH:
        ctx.manual_id = result.manual_id
        ctx.revision = result.revision
        ctx.manual_pages = _load_manual(result.manual_id)
        conn.execute(
            "UPDATE jobs SET manual_id=?, revision=?, status=? WHERE id=?",
            (result.manual_id, result.revision, "open", job_id),
        )
        conn.commit()
    elif result.status is RouteStatus.ESCALATE:
        db.record_escalation(conn, job_id, result.reason or "unknown")
        db.update_job_state(conn, job_id, "Locked", "escalated")
    elif result.status is RouteStatus.AMBIGUOUS:
        db.update_job_state(conn, job_id, "Locked", "ambiguous")

    return {
        "status": result.status.value,
        "manual_id": result.manual_id,
        "revision": result.revision,
        "reason": result.reason,
    }


@app.post("/api/jobs/{job_id}/fault")
async def post_fault(
    job_id: str,
    file: Optional[UploadFile] = File(None),
    text: Optional[str] = Form(None),
    client: NexusClient = Depends(get_nexus),
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = _get_job(job_id)
    if ctx.manual_id is None:
        raise HTTPException(409, detail="confirm fields first; no manual matched yet")

    if file is not None:
        audio_bytes = await file.read()
        transcript = client.transcribe_fault(
            audio_bytes,
            filename=file.filename or "fault.wav",
            content_type=file.content_type or "audio/wav",
            job_id=job_id,
        )
    elif text is not None and text.strip():
        transcript = text.strip()
    else:
        raise HTTPException(400, detail="provide either audio file or text")

    ctx.transcript = transcript

    # Per-section retrieval: pass only the pages the fault keywords touch,
    # plus the always-required safety preamble. Falls back to every page
    # when nothing matches, so the model is never asked to cite from an
    # empty section.
    section_pages = retrieval.select_pages(transcript, ctx.manual_pages)
    section_text = sanitizer.wrap_pages("manual", section_pages)
    # Own-cache key: two jobs with the same revision + same normalised fault
    # collapse to a single HTTP call across the server's lifetime.
    fault_norm = " ".join((transcript or "").lower().split())
    cache_key = (ctx.revision or "", fault_norm)
    checklist = client.build_checklist(
        section_text, transcript, job_id=job_id, cache_key=cache_key,
    )
    steps_data = [{"page": s.page, "quote": s.quote, "text": s.text} for s in checklist.steps]

    v = validators.validate_checklist(
        [{"page": s["page"], "quote": s["quote"]} for s in steps_data],
        ctx.manual_pages,
    )
    if not v.ok:
        raise HTTPException(
            status_code=502,
            detail={
                "kind": "validation",
                "message": v.reason or "checklist rejected",
                "bad_index": v.bad_index,
            },
        )

    ctx.checklist = steps_data
    ctx.machine = GateMachine(steps_total=len(steps_data))
    if len(steps_data) > 0:
        ctx.machine.arm()

    for i, s in enumerate(steps_data, start=1):
        db.insert_step(conn, job_id, i, s["text"], s["quote"], s["page"])
    db.update_job_state(conn, job_id, ctx.machine.state.value, "open")

    return {
        "transcript": transcript,
        "checklist_count": len(steps_data),
        "state": ctx.machine.state.value,
    }


@app.get("/api/jobs/{job_id}/state")
def get_state(job_id: str):
    """Returns ONLY what the technician may currently see.

    - Before STEPS_UNLOCKED, the 'steps' key is ABSENT from the payload.
    - After unlock, only confirmed-plus-current steps are included.
    - While paused, 'steps' is absent again.

    This is a backend contract — calling this directly cannot reach a
    locked step. The UI is not a security boundary here."""
    ctx = _get_job(job_id)
    payload = dict(ctx.machine.accessible_payload(ctx.checklist))
    payload["job_id"] = job_id
    payload["revision"] = ctx.revision
    payload["manual_id"] = ctx.manual_id
    gate = _gate_descriptor(ctx, ctx.machine.state)
    if gate is not None:
        payload["gate"] = gate
    return payload


class AttestationIn(BaseModel):
    attestation: Optional[str] = None


@app.post("/api/jobs/{job_id}/gate")
def post_gate(
    job_id: str,
    body: AttestationIn,
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = _get_job(job_id)
    machine = ctx.machine
    from_state = machine.state.value
    attestation = (body.attestation or "").strip()
    try:
        if machine.state is GateState.GATE1_ISOLATE:
            machine.confirm_isolation(attestation)
        elif machine.state is GateState.GATE2_RELEASE:
            machine.confirm_release(attestation)
        elif machine.state is GateState.VERIFY_ZERO_ENERGY:
            machine.confirm_zero_energy(attestation)
        else:
            raise HTTPException(
                status_code=409,
                detail=f"not at a gate; current state is {machine.state.value}",
            )
    except GateError as e:
        raise HTTPException(409, detail=str(e))

    db.log_gate_event(conn, job_id, from_state, machine.state.value, attestation)
    db.update_job_state(conn, job_id, machine.state.value, "open")
    return {"state": machine.state.value}


@app.post("/api/jobs/{job_id}/step")
def post_step(job_id: str, conn: sqlite3.Connection = Depends(get_db)):
    ctx = _get_job(job_id)
    machine = ctx.machine
    try:
        machine.complete_step()
    except GateError as e:
        raise HTTPException(409, detail=str(e))

    status = "open"
    if machine.steps_completed == machine.steps_total:
        machine.finish()
        status = "completed"

    db.update_job_state(conn, job_id, machine.state.value, status)
    return {
        "state": machine.state.value,
        "steps_completed": machine.steps_completed,
        "steps_total": machine.steps_total,
    }


class MismatchIn(BaseModel):
    reason: str


@app.post("/api/jobs/{job_id}/mismatch")
def post_mismatch(
    job_id: str,
    body: MismatchIn,
    conn: sqlite3.Connection = Depends(get_db),
):
    ctx = _get_job(job_id)
    try:
        ctx.machine.pause(body.reason)
    except GateError as e:
        raise HTTPException(409, detail=str(e))
    db.record_escalation(conn, job_id, f"machine_mismatch: {body.reason}")
    db.update_job_state(conn, job_id, ctx.machine.state.value, "paused")
    return {"state": ctx.machine.state.value, "reason": body.reason}


@app.get("/api/jobs/{job_id}/audio/{n}")
def get_step_audio(job_id: str, n: int, client: NexusClient = Depends(get_nexus)):
    ctx = _get_job(job_id)
    if n < 1 or n > ctx.machine.steps_total:
        raise HTTPException(404, detail="step not found")
    # Never speak a step the state machine has not released.
    payload = ctx.machine.accessible_payload(ctx.checklist)
    visible = payload.get("steps", [])
    if n > len(visible):
        raise HTTPException(409, detail="step not yet released")
    text = visible[n - 1]["text"]
    audio = client.speak_step(text, job_id=job_id)
    return Response(content=audio, media_type="audio/mpeg")


@app.get("/api/supervisor")
def get_supervisor(conn: sqlite3.Connection = Depends(get_db)):
    jobs = conn.execute(
        "SELECT * FROM jobs ORDER BY created_at DESC"
    ).fetchall()
    out = []
    for j in jobs:
        gate_count = conn.execute(
            "SELECT COUNT(*) AS n FROM gate_events WHERE job_id = ?", (j["id"],),
        ).fetchone()["n"]
        esc_count = conn.execute(
            "SELECT COUNT(*) AS n FROM escalations WHERE job_id = ?", (j["id"],),
        ).fetchone()["n"]
        out.append({
            "job_id": j["id"],
            "created_at": j["created_at"],
            "model": j["model"],
            "build_year": j["build_year"],
            "serial": j["serial"],
            "manual_id": j["manual_id"],
            "revision": j["revision"],
            "state": j["state"],
            "status": j["status"],
            "gate_events": gate_count,
            "escalations": esc_count,
        })
    return {"jobs": out}


# --- static frontend (served only when the directory has content) ----------
#
# The landing page is frontend/index.html and lives at /. The six-screen
# technician app is frontend/app.html and lives at /app — a dedicated route
# so the URL is short and the StaticFiles mount can still serve its assets
# (style.css, app.js, logo.jpg) from the same directory.


if FRONTEND_DIR.exists() and (FRONTEND_DIR / "app.html").exists():

    @app.get("/app", include_in_schema=False)
    def serve_app_page():
        return FileResponse(FRONTEND_DIR / "app.html")


if FRONTEND_DIR.exists() and any(FRONTEND_DIR.iterdir()):
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
