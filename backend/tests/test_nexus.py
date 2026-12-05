"""Nexus adapter tests. The HTTP layer is mocked via httpx.MockTransport; no
real API calls are made."""

import io
import json
import sqlite3

import httpx
import pytest
from httpx import MockTransport, Response, Request

from backend import db, nexus


# ---------- helpers ---------------------------------------------------------


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "nexus.db")
    db.init_schema(c)
    yield c
    c.close()


def _make_client(conn, handler):
    transport = MockTransport(handler)
    http = httpx.Client(transport=transport, timeout=5.0)
    return nexus.NexusClient(
        conn,
        api_key="test-key",
        base_url="https://test.example",
        http=http,
    )


def _chat_body(content_json: str | dict, *, cached_tokens: int = 0) -> dict:
    content = content_json if isinstance(content_json, str) else json.dumps(content_json)
    return {
        "id": "chatcmpl-test",
        "model": "claude-haiku-5-5",
        "object": "chat.completion",
        "choices": [{"finish_reason": "stop", "index": 0, "message": {"role": "assistant", "content": content}}],
        "usage": {
            "prompt_tokens": 100,
            "completion_tokens": 20,
            "total_tokens": 120,
            "prompt_tokens_details": {"cached_tokens": cached_tokens, "text_tokens": 100},
        },
    }


def _ai_rows(conn: sqlite3.Connection):
    return conn.execute("SELECT * FROM ai_calls ORDER BY id").fetchall()


# ---------- happy paths -----------------------------------------------------


def test_extract_nameplate_happy_path(conn):
    good = {"model": "AX-200", "serial": "SN-123", "year": 2022, "confidence": 0.92}

    def handler(req: Request) -> Response:
        assert req.url.path == "/chat/completions"
        assert req.headers["authorization"] == "Bearer test-key"
        body = json.loads(req.content)
        # Vision content uses a list of parts including an image_url
        parts = body["messages"][1]["content"]
        assert any(p.get("type") == "image_url" for p in parts)
        return Response(
            200,
            headers={"x-litellm-call-id": "call-1", "x-litellm-response-cost": "0.00042"},
            json=_chat_body(good),
        )

    client = _make_client(conn, handler)
    result = client.extract_nameplate(b"\x89PNG\r\n\x1a\nfake", job_id="job-1")
    assert isinstance(result, nexus.NameplateResult)
    assert result.model == "AX-200"
    assert result.year == 2022
    assert result.confidence == pytest.approx(0.92)

    rows = _ai_rows(conn)
    assert len(rows) == 1
    row = rows[0]
    assert row["purpose"] == "extract_nameplate"
    assert row["status"] == "ok"
    assert row["job_id"] == "job-1"
    assert row["prompt_tokens"] == 100
    assert row["completion_tokens"] == 20
    assert row["total_tokens"] == 120
    assert row["cost"] == pytest.approx(0.00042)
    assert row["request_id"] == "call-1"
    assert row["cached"] == 0
    assert row["error"] is None


def test_build_checklist_happy_path(conn):
    good = {
        "steps": [
            {"page": 2, "quote": "the technician shall open the upstream disconnect switch",
             "text": "LOTO upstream disconnect"},
            {"page": 3, "quote": "the technician shall open the manual blowdown valve",
             "text": "Open blowdown, wait for 0 psig"},
        ]
    }

    def handler(req: Request) -> Response:
        assert req.url.path == "/chat/completions"
        return Response(200, headers={"x-litellm-call-id": "cl"}, json=_chat_body(good))

    client = _make_client(conn, handler)
    result = client.build_checklist("manual text", "compressor leaks oil")
    assert isinstance(result, nexus.ChecklistResult)
    assert len(result.steps) == 2
    assert result.steps[0].page == 2
    assert _ai_rows(conn)[0]["purpose"] == "build_checklist"


def test_transcribe_fault_happy_path(conn):
    def handler(req: Request) -> Response:
        assert req.url.path == "/audio/transcriptions"
        # multipart form, not json
        assert "multipart/form-data" in req.headers.get("content-type", "")
        return Response(200, headers={"x-litellm-call-id": "wh-1"}, json={"text": "unit three is leaking oil"})

    client = _make_client(conn, handler)
    out = client.transcribe_fault(b"RIFF....fake-wav")
    assert out == "unit three is leaking oil"
    rows = _ai_rows(conn)
    assert rows[0]["purpose"] == "transcribe_fault"
    assert rows[0]["status"] == "ok"


def test_speak_step_returns_bytes(conn):
    def handler(req: Request) -> Response:
        assert req.url.path == "/audio/speech"
        return Response(200, headers={"content-type": "audio/mpeg"}, content=b"ID3\x03\x00binary")

    client = _make_client(conn, handler)
    audio = client.speak_step("Open the manual blowdown valve")
    assert audio == b"ID3\x03\x00binary"
    rows = _ai_rows(conn)
    assert rows[0]["purpose"] == "speak_step"
    assert rows[0]["status"] == "ok"


# ---------- caching ---------------------------------------------------------


def test_cached_response_flagged_on_row(conn):
    good = {"model": "AX-200", "serial": "S", "year": 2020, "confidence": 1.0}

    def handler(req: Request) -> Response:
        return Response(200, json=_chat_body(good, cached_tokens=100))

    client = _make_client(conn, handler)
    client.extract_nameplate(b"fake")
    row = _ai_rows(conn)[0]
    assert row["cached"] == 1


# ---------- error paths: proving ai_calls is written on failure -------------


def test_http_error_raises_and_logs_row(conn):
    def handler(req: Request) -> Response:
        return Response(
            500,
            headers={"x-litellm-call-id": "call-err"},
            json={"error": {"message": "upstream down"}},
        )

    client = _make_client(conn, handler)
    with pytest.raises(nexus.NexusHTTPError) as exc:
        client.build_checklist("x", "y")
    assert exc.value.status_code == 500

    rows = _ai_rows(conn)
    assert len(rows) == 1
    assert rows[0]["status"] == "http_error"
    assert rows[0]["purpose"] == "build_checklist"
    assert rows[0]["request_id"] == "call-err"
    assert rows[0]["error"] is not None
    assert "upstream down" in rows[0]["error"]


def test_transport_error_raises_and_logs_row(conn):
    def handler(req: Request) -> Response:
        raise httpx.ConnectError("name not resolved")

    client = _make_client(conn, handler)
    with pytest.raises(nexus.NexusTransportError):
        client.extract_nameplate(b"x")

    rows = _ai_rows(conn)
    assert len(rows) == 1
    assert rows[0]["status"] == "transport_error"
    assert rows[0]["purpose"] == "extract_nameplate"
    assert rows[0]["error"] is not None
    assert "ConnectError" in rows[0]["error"]
    # No response was ever received, so these fields stay NULL.
    assert rows[0]["prompt_tokens"] is None
    assert rows[0]["cost"] is None


# ---------- schema retry: prove no half-built checklist ---------------------


def test_malformed_response_retries_once_then_raises(conn):
    """Two bad HTTP responses in a row → raises NexusSchemaError, never
    returns a half-built checklist. Both HTTP calls still log an ai_calls
    row, so the retry cost is not hidden."""
    calls: list[Request] = []

    def handler(req: Request) -> Response:
        calls.append(req)
        # Valid HTTP 200, but content is not valid JSON per the schema.
        return Response(200, headers={"x-litellm-call-id": f"c{len(calls)}"}, json=_chat_body("not valid json"))

    client = _make_client(conn, handler)
    with pytest.raises(nexus.NexusSchemaError):
        client.extract_nameplate(b"x")

    # Exactly two HTTP attempts, exactly two ai_calls rows.
    assert len(calls) == 2
    rows = _ai_rows(conn)
    assert len(rows) == 2
    assert all(r["status"] == "ok" for r in rows)
    assert all(r["purpose"] == "extract_nameplate" for r in rows)


def test_schema_mismatch_retries_once_then_raises(conn):
    # Valid JSON but missing required confidence field → ValidationError.
    bad = {"model": "AX-200"}  # missing serial, year, confidence

    def handler(req: Request) -> Response:
        return Response(200, json=_chat_body(bad))

    client = _make_client(conn, handler)
    with pytest.raises(nexus.NexusSchemaError):
        client.extract_nameplate(b"x")
    assert len(_ai_rows(conn)) == 2


def test_first_bad_then_good_recovers(conn):
    good = {"model": "AX-200", "serial": "SN-1", "year": 2022, "confidence": 0.8}
    responses = iter([
        Response(200, json=_chat_body("garbage")),
        Response(200, json=_chat_body(good)),
    ])

    def handler(req: Request) -> Response:
        return next(responses)

    client = _make_client(conn, handler)
    result = client.extract_nameplate(b"x")
    assert result.model == "AX-200"
    assert len(_ai_rows(conn)) == 2  # both attempts still logged


# ---------- transcription edge case ----------------------------------------


def test_transcribe_missing_text_raises_schema_error(conn):
    def handler(req: Request) -> Response:
        return Response(200, json={"unrelated": "field"})

    client = _make_client(conn, handler)
    with pytest.raises(nexus.NexusSchemaError):
        client.transcribe_fault(b"wav")
    # The HTTP call succeeded, so ai_calls shows it as ok (one row).
    rows = _ai_rows(conn)
    assert len(rows) == 1
    assert rows[0]["status"] == "ok"


# ---------- construction ----------------------------------------------------


def test_missing_credentials_raises_at_construction(tmp_path, monkeypatch):
    monkeypatch.delenv("NEXUS_API_KEY", raising=False)
    monkeypatch.delenv("NEXUS_BASE_URL", raising=False)
    c = db.connect(tmp_path / "x.db")
    db.init_schema(c)
    with pytest.raises(nexus.NexusError):
        nexus.NexusClient(c)
    c.close()


# ---------- model defaults are env-configurable -----------------------------


def test_env_override_picks_different_default_model(conn, monkeypatch):
    monkeypatch.setenv("NEXUS_CHECKLIST_MODEL", "gpt-5-nano")
    seen: list[str] = []

    def handler(req: Request) -> Response:
        body = json.loads(req.content)
        seen.append(body["model"])
        return Response(200, json=_chat_body({"steps": []}))

    client = _make_client(conn, handler)
    client.build_checklist("section", "fault")
    assert seen == ["gpt-5-nano"]
    # ai_calls records the actual model used, not the module default.
    row = _ai_rows(conn)[0]
    assert row["model"] == "gpt-5-nano"


# ---------- fence-stripping ------------------------------------------------


def test_fenced_valid_response_parses(conn):
    """The transport-envelope ```json fence must not cause a retry when the
    JSON inside is actually valid."""
    fenced = "```json\n" + json.dumps({"model": "AX-200", "serial": "SN-1", "year": 2022, "confidence": 0.9}) + "\n```"
    calls = 0

    def handler(req: Request) -> Response:
        nonlocal calls
        calls += 1
        return Response(200, json=_chat_body(fenced))

    client = _make_client(conn, handler)
    result = client.extract_nameplate(b"x")
    assert result.model == "AX-200"
    assert result.year == 2022
    # Fence-stripping is transport-level; no retry should have fired.
    assert calls == 1
    assert len(_ai_rows(conn)) == 1


def test_fenced_malformed_response_still_raises(conn):
    """Fence-stripping unwraps the envelope but never edits the content.
    Malformed JSON inside the fence still raises after one retry."""
    fenced_bad = "```json\n{not valid json inside the fence}\n```"
    calls = 0

    def handler(req: Request) -> Response:
        nonlocal calls
        calls += 1
        return Response(200, json=_chat_body(fenced_bad))

    client = _make_client(conn, handler)
    with pytest.raises(nexus.NexusSchemaError):
        client.extract_nameplate(b"x")
    assert calls == 2
    assert len(_ai_rows(conn)) == 2


def test_strip_code_fence_unit():
    """The unwrapper by itself: does what it says, never repairs content."""
    # Fenced with language label and newlines.
    assert nexus._strip_code_fence('```json\n{"a": 1}\n```') == '{"a": 1}'
    # Fenced without language label.
    assert nexus._strip_code_fence('```\n{"a": 1}\n```') == '{"a": 1}'
    # Single-line fence.
    assert nexus._strip_code_fence('```{"a": 1}```') == '{"a": 1}'
    # No fence at all is passed through unchanged.
    assert nexus._strip_code_fence('{"a": 1}') == '{"a": 1}'
    # Content that looks fenced but isn't JSON is NOT repaired, just unwrapped.
    assert nexus._strip_code_fence("```json\nnot json\n```") == "not json"


# ---------- own-cache (checklist) ------------------------------------------


def test_build_checklist_cache_hit_skips_http_and_row(conn, monkeypatch):
    """A cache_key match must return the cached ChecklistResult without any
    HTTP call and without writing an ai_calls row — the defining property of
    an "own-cache" hit vs a provider cache hit."""
    # Clear module cache so this test is hermetic.
    nexus._CHECKLIST_CACHE.clear()
    good = {
        "steps": [
            {"page": 3, "quote": "the technician shall open the manual blowdown valve and observe zero psig",
             "text": "Open blowdown, wait for 0 psig"}
        ]
    }
    calls: list[Request] = []

    def handler(req: Request) -> Response:
        calls.append(req)
        return Response(200, json=_chat_body(good))

    client = _make_client(conn, handler)
    key = ("B", "oil leak from receiver")

    r1 = client.build_checklist("section", "oil leak from receiver", cache_key=key)
    r2 = client.build_checklist("section", "oil leak from receiver", cache_key=key)

    # Only ONE HTTP call happened.
    assert len(calls) == 1
    # Only ONE ai_calls row was written. The second call was served from
    # our own cache and never hit the wire.
    rows = _ai_rows(conn)
    assert len(rows) == 1
    # Both callers got equivalent results.
    assert r1.steps[0].quote == r2.steps[0].quote


def test_downscale_image_resizes_only_when_needed():
    from PIL import Image
    big = Image.new("RGB", (2400, 1600), "white")
    buf = io.BytesIO(); big.save(buf, format="JPEG", quality=90)
    out, mime = nexus._downscale_image(buf.getvalue(), "image/jpeg", 1024)
    with Image.open(io.BytesIO(out)) as img:
        assert max(img.size) == 1024
    assert mime == "image/jpeg"

    small = Image.new("RGB", (400, 200), "white")
    buf2 = io.BytesIO(); small.save(buf2, format="PNG")
    out2, mime2 = nexus._downscale_image(buf2.getvalue(), "image/png", 1024)
    assert out2 == buf2.getvalue()  # pass-through when already small
    assert mime2 == "image/png"


def test_nameplate_cascade_escalates_on_low_confidence(conn):
    """Primary model returns low confidence -> second model is called.
    Both calls appear in ai_calls so the escalation cost is visible."""
    low = {"model": "AX-200", "serial": "SN-?", "year": None, "confidence": 0.4}
    high = {"model": "AX-200", "serial": "SN-4471-C", "year": 2022, "confidence": 0.95}
    seen_models: list[str] = []

    def handler(req: Request) -> Response:
        body = json.loads(req.content)
        seen_models.append(body["model"])
        payload = high if body["model"] == "gpt-6-luna" else low
        return Response(200, json=_chat_body(payload))

    client = _make_client(conn, handler)
    r = client.extract_nameplate(
        b"\x89PNG\r\n\x1a\nfake",
        model="claude-haiku-5-5",
        escalation_model="gpt-6-luna",
    )
    assert r.confidence == pytest.approx(0.95)  # escalation model won
    assert seen_models == ["claude-haiku-5-5", "gpt-6-luna"]
    assert len(_ai_rows(conn)) == 2  # both calls recorded


def test_nameplate_cascade_skipped_on_high_confidence(conn):
    """High confidence on the primary -> no escalation, one row."""
    high = {"model": "AX-200", "serial": "SN-1", "year": 2022, "confidence": 0.9}

    def handler(req: Request) -> Response:
        return Response(200, json=_chat_body(high))

    client = _make_client(conn, handler)
    client.extract_nameplate(b"\x89PNG\r\n\x1a\nfake")
    assert len(_ai_rows(conn)) == 1


def test_downscale_image_tolerates_junk_bytes():
    out, mime = nexus._downscale_image(b"not an image", "image/png", 1024)
    assert out == b"not an image"  # pass through unchanged


def test_speak_step_cache_hit_skips_http_and_row(conn):
    """Same (model, voice, text) returns cached bytes with no HTTP call
    and no ai_calls row — mirrors the checklist cache for TTS."""
    nexus._SPEECH_CACHE.clear()
    calls: list[Request] = []

    def handler(req: Request) -> Response:
        calls.append(req)
        return Response(200, headers={"content-type": "audio/mpeg"}, content=b"\x01\x02\x03")

    client = _make_client(conn, handler)
    a = client.speak_step("Open the blowdown valve")
    b = client.speak_step("Open the blowdown valve")
    assert a == b == b"\x01\x02\x03"
    assert len(calls) == 1
    assert len(_ai_rows(conn)) == 1


def test_build_checklist_without_cache_key_bypasses_cache(conn):
    """Callers that pass cache_key=None (the default) must not see
    cross-request bleed from earlier cached entries."""
    nexus._CHECKLIST_CACHE.clear()
    good = {"steps": []}
    calls: list[Request] = []

    def handler(req: Request) -> Response:
        calls.append(req)
        return Response(200, json=_chat_body(good))

    client = _make_client(conn, handler)
    client.build_checklist("section", "fault")
    client.build_checklist("section", "fault")
    assert len(calls) == 2  # no cache key -> every call hits the wire


def test_explicit_model_arg_overrides_instance_default(conn):
    seen: list[str] = []

    def handler(req: Request) -> Response:
        body = json.loads(req.content)
        seen.append(body["model"])
        return Response(200, json=_chat_body({"steps": []}))

    client = _make_client(conn, handler)
    client.build_checklist("section", "fault", model="gpt-5-nano")
    assert seen == ["gpt-5-nano"]
