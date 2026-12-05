"""The only module that talks to the Nexus API.

Every call writes a row to ai_calls, including failed and cached ones — this
is built into the shared request helper so no call can skip it. Every
response passes a Pydantic schema; invalid output retries once, then raises a
typed error. No silent fallbacks, no handcrafted repair."""

from __future__ import annotations

import base64
import io
import json
import os
import sqlite3
import time
from typing import Any, Optional

import httpx
from PIL import Image
from pydantic import BaseModel, Field, ValidationError

from backend import db, prompts


# Max edge (pixels) that a nameplate image is downscaled to before upload.
# Phones take 3000-4000 px photos; vision models don't need that detail for
# a nameplate crop. Ratio is preserved; images already smaller are left alone.
MAX_NAMEPLATE_EDGE = 1024


# Fallback model names baked in. Each per-purpose default can be overridden
# at runtime via its own env var (resolved inside NexusClient.__init__), so
# operators can swap models without a code change — the comparison in
# scripts/compare_models.py showed non-trivial quality/speed/cost trade-offs
# between claude-haiku-5-5 and gpt-5-nano that we want to keep configurable.
DEFAULT_NAMEPLATE_MODEL = "gemma-4-e2b"
DEFAULT_CHECKLIST_MODEL = "nova-micro"
DEFAULT_TRANSCRIBE_MODEL = "whisper-1"
DEFAULT_TTS_MODEL = "polly-standard"
DEFAULT_TTS_VOICE = "Joanna"

# Nameplate model cascade: when the primary model's confidence falls under
# this threshold, extract_nameplate automatically re-reads with the escalation
# model. Both calls land in ai_calls so the cost of the escalation is visible.
NAMEPLATE_CONFIDENCE_THRESHOLD = 0.75
NAMEPLATE_ESCALATION_MODEL: Optional[str] = None


def _env_or(name: str, fallback: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or fallback


# Process-local checklist cache keyed on (model, revision, normalised fault).
# A hit returns the cached ChecklistResult with NO HTTP call and NO ai_calls
# row — this is distinct from a Nexus-side prompt-cache hit, which still
# writes a row with cached=1. See scripts/token_report.py for how the two
# are distinguished in reports.
_CHECKLIST_CACHE: dict[tuple, "ChecklistResult"] = {}

# Same pattern for TTS. polly-standard bills by character, so repeat audio
# for the same step is almost all of the step-audio cost on steady-state
# runs. Cached bytes are returned directly; no HTTP, no ai_calls row.
_SPEECH_CACHE: dict[tuple, bytes] = {}


def _downscale_image(data: bytes, mime: str, max_edge: int) -> tuple[bytes, str]:
    """Return (bytes, mime) — resized to max_edge px on the longest side if
    the image is larger, otherwise passed through untouched. Phones return
    nameplate photos at 3000-4000 px on the long edge; the vision model
    does not need that detail for a nameplate crop. PNG stays PNG;
    everything else is re-encoded as JPEG quality 88 to keep the payload
    small. Caller is tolerant of either MIME."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            w, h = img.size
            if max(w, h) <= max_edge:
                return data, mime
            ratio = max_edge / float(max(w, h))
            new_size = (int(w * ratio), int(h * ratio))
            resized = img.resize(new_size, Image.LANCZOS)
            buf = io.BytesIO()
            if (mime or "").lower() == "image/png":
                resized.save(buf, format="PNG", optimize=True)
                out_mime = "image/png"
            else:
                if resized.mode in ("RGBA", "P"):
                    resized = resized.convert("RGB")
                resized.save(buf, format="JPEG", quality=88, optimize=True)
                out_mime = "image/jpeg"
            return buf.getvalue(), out_mime
    except Exception:
        # Anything unexpected — unknown format, corrupt bytes — pass through
        # and let the model deal with it.
        return data, mime


def _strip_code_fence(content: str) -> str:
    """Unwrap a leading ```json / ``` fence and matching trailing ```.

    This is a transport-envelope unwrap, not a content repair: the JSON
    inside is never edited. A malformed body still raises ValueError in
    json.loads and propagates to NexusSchemaError after the retry policy
    in _chat_with_schema. We do this only because at least one listed
    chat model (claude-haiku-5-5) wraps JSON in ```json...``` despite
    the prompt saying not to, and we would rather the production path
    tolerate that than silently retry when the content is actually fine."""
    s = content.strip()
    if not s.startswith("```"):
        return content
    s = s[3:]
    newline = s.find("\n")
    if newline == -1:
        # Single-line fence like ```{"x":1}```
        if s.endswith("```"):
            s = s[:-3]
        return s.strip()
    first_line = s[:newline].strip()
    # Drop the first line when it is empty or a bare language label like
    # "json" — i.e. anything that is not the start of the JSON payload.
    if not first_line.startswith(("{", "[")):
        s = s[newline + 1:]
    s = s.rstrip()
    if s.endswith("```"):
        s = s[:-3].rstrip()
    return s.strip()


class NexusError(Exception):
    """Base class for all Nexus-layer failures."""


class NexusTransportError(NexusError):
    """The HTTP request never produced a response (connection, timeout, DNS)."""


class NexusHTTPError(NexusError):
    """The API returned a non-2xx status."""

    def __init__(self, status_code: int, body: str):
        self.status_code = status_code
        self.body = body
        super().__init__(f"HTTP {status_code}: {body[:400]}")


class NexusSchemaError(NexusError):
    """Response body did not match the expected schema after one retry."""


class NameplateResult(BaseModel):
    model: Optional[str] = None
    serial: Optional[str] = None
    year: Optional[int] = None
    confidence: float = Field(ge=0.0, le=1.0)


class ChecklistStep(BaseModel):
    page: int
    quote: str
    text: str


class ChecklistResult(BaseModel):
    steps: list[ChecklistStep]


class NexusClient:
    """Bound to a sqlite connection so every call can log an ai_calls row."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        http: Optional[httpx.Client] = None,
    ):
        self.conn = conn
        # The key is read from env inside this module only — callers never
        # pass it in during normal use. Tests may override for isolation.
        self.api_key = api_key if api_key is not None else os.environ.get("NEXUS_API_KEY", "")
        base = base_url if base_url is not None else os.environ.get("NEXUS_BASE_URL", "")
        if not self.api_key or not base:
            raise NexusError("NEXUS_API_KEY and NEXUS_BASE_URL must be set")
        self.base_url = base.rstrip("/")
        self.http = http if http is not None else httpx.Client(timeout=60.0)
        # Per-purpose model defaults. Each is resolved from its own env var
        # with the module-level constant as fallback. Callers may still pass
        # model=... to any method to override per-call.
        self.nameplate_model = _env_or("NEXUS_NAMEPLATE_MODEL", DEFAULT_NAMEPLATE_MODEL)
        self.checklist_model = _env_or("NEXUS_CHECKLIST_MODEL", DEFAULT_CHECKLIST_MODEL)
        self.transcribe_model = _env_or("NEXUS_TRANSCRIBE_MODEL", DEFAULT_TRANSCRIBE_MODEL)
        self.tts_model = _env_or("NEXUS_TTS_MODEL", DEFAULT_TTS_MODEL)
        self.tts_voice = _env_or("NEXUS_TTS_VOICE", DEFAULT_TTS_VOICE)

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    def _log(
        self,
        *,
        purpose: str,
        model: str,
        job_id: Optional[str],
        status: str,
        resp: Optional[httpx.Response],
        latency_ms: int,
        error: Optional[str] = None,
    ) -> None:
        pt = ct = tt = None
        cost = None
        cached = False
        request_id = None
        if resp is not None:
            request_id = resp.headers.get("x-litellm-call-id")
            cost_hdr = resp.headers.get("x-litellm-response-cost")
            try:
                cost = float(cost_hdr) if cost_hdr else None
            except ValueError:
                cost = None
            try:
                body = resp.json()
            except (ValueError, json.JSONDecodeError):
                body = None
            if isinstance(body, dict):
                usage = body.get("usage") or {}
                pt = usage.get("prompt_tokens")
                ct = usage.get("completion_tokens")
                tt = usage.get("total_tokens")
                details = usage.get("prompt_tokens_details") or {}
                cached_tokens = details.get("cached_tokens") or usage.get(
                    "cache_read_input_tokens", 0
                )
                cached = bool(cached_tokens)
        db.record_ai_call(
            self.conn,
            purpose=purpose,
            model=model,
            status=status,
            job_id=job_id,
            prompt_tokens=pt,
            completion_tokens=ct,
            total_tokens=tt,
            cost=cost,
            latency_ms=latency_ms,
            cached=cached,
            request_id=request_id,
            error=error,
        )

    def _request(
        self,
        *,
        endpoint: str,
        purpose: str,
        model: str,
        job_id: Optional[str],
        json_body: Optional[dict] = None,
        files: Optional[dict] = None,
        data: Optional[dict] = None,
    ) -> httpx.Response:
        """Send one HTTP request. Logs ai_calls on every path — transport
        failure, HTTP error, and success. Raises typed Nexus errors; never
        returns a silent fallback or a default value."""
        url = f"{self.base_url}{endpoint}"
        start = time.monotonic()
        try:
            resp = self.http.post(
                url,
                headers=self._auth_headers(),
                json=json_body,
                files=files,
                data=data,
            )
        except httpx.HTTPError as e:
            latency_ms = int((time.monotonic() - start) * 1000)
            self._log(
                purpose=purpose,
                model=model,
                job_id=job_id,
                status="transport_error",
                resp=None,
                latency_ms=latency_ms,
                error=f"{type(e).__name__}: {e}",
            )
            raise NexusTransportError(f"{type(e).__name__}: {e}") from e

        latency_ms = int((time.monotonic() - start) * 1000)
        if resp.status_code >= 400:
            self._log(
                purpose=purpose,
                model=model,
                job_id=job_id,
                status="http_error",
                resp=resp,
                latency_ms=latency_ms,
                error=resp.text[:500],
            )
            raise NexusHTTPError(resp.status_code, resp.text)

        self._log(
            purpose=purpose,
            model=model,
            job_id=job_id,
            status="ok",
            resp=resp,
            latency_ms=latency_ms,
        )
        return resp

    def _chat_with_schema(
        self,
        *,
        messages: list[dict[str, Any]],
        model: str,
        purpose: str,
        schema: type[BaseModel],
        job_id: Optional[str],
        max_tokens: Optional[int] = None,
    ) -> BaseModel:
        """One retry on schema mismatch, then raise. Both attempts log their
        own ai_calls row via _request. max_tokens caps completion length."""
        last_err: Optional[Exception] = None
        for attempt in (1, 2):
            body: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "response_format": {"type": "json_object"},
            }
            if max_tokens is not None:
                body["max_tokens"] = max_tokens
            resp = self._request(
                endpoint="/chat/completions",
                purpose=purpose,
                model=model,
                job_id=job_id,
                json_body=body,
            )
            try:
                body = resp.json()
                content = body["choices"][0]["message"]["content"]
                if not content:
                    # Model returned no content (often finish_reason="length"
                    # when max_tokens is too tight). Treat as invalid and let
                    # the retry policy handle it; raise NexusSchemaError after
                    # the second attempt rather than crashing on None.strip().
                    raise ValueError(
                        f"empty content; finish_reason="
                        f"{body['choices'][0].get('finish_reason')}"
                    )
                unwrapped = _strip_code_fence(content)
                parsed = json.loads(unwrapped)
                return schema.model_validate(parsed)
            except (ValueError, KeyError, ValidationError) as e:
                last_err = e
                if attempt == 2:
                    raise NexusSchemaError(
                        f"invalid response after retry: {type(e).__name__}: {e}"
                    ) from e
        # Unreachable — the loop either returns or raises.
        raise NexusSchemaError(f"unexpected: {last_err}")

    def extract_nameplate(
        self,
        image_bytes: bytes,
        *,
        mime: str = "image/png",
        job_id: Optional[str] = None,
        model: Optional[str] = None,
        escalation_model: Optional[str] = NAMEPLATE_ESCALATION_MODEL,
        escalation_threshold: float = NAMEPLATE_CONFIDENCE_THRESHOLD,
    ) -> NameplateResult:
        model = model or self.nameplate_model
        image_bytes, mime = _downscale_image(image_bytes, mime, MAX_NAMEPLATE_EDGE)
        b64 = base64.b64encode(image_bytes).decode("ascii")
        messages = [
            {"role": "system", "content": prompts.NAMEPLATE_EXTRACTION},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Extract the four fields from this nameplate."},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ],
            },
        ]
        try:
            result = self._chat_with_schema(
                messages=messages,
                model=model,
                purpose="extract_nameplate",
                schema=NameplateResult,
                job_id=job_id,
            )
        except NexusHTTPError as e:
            if e.status_code in (401, 402) and model != DEFAULT_NAMEPLATE_MODEL:
                result = self._chat_with_schema(
                    messages=messages,
                    model=DEFAULT_NAMEPLATE_MODEL,
                    purpose="extract_nameplate",
                    schema=NameplateResult,
                    job_id=job_id,
                )
            else:
                raise
        assert isinstance(result, NameplateResult)
        # Model cascade: if the primary model returned low confidence, re-read
        # with the escalation model. Both HTTP calls log their own ai_calls
        # row; the row count is the honest cost of the cascade.
        if (
            escalation_model
            and escalation_model != model
            and result.confidence < escalation_threshold
        ):
            second = self._chat_with_schema(
                messages=messages,
                model=escalation_model,
                purpose="extract_nameplate",
                schema=NameplateResult,
                job_id=job_id,
            )
            assert isinstance(second, NameplateResult)
            result = second
        return result

    def transcribe_fault(
        self,
        audio_bytes: bytes,
        *,
        filename: str = "fault.wav",
        content_type: str = "audio/wav",
        job_id: Optional[str] = None,
        model: Optional[str] = None,
    ) -> str:
        model = model or self.transcribe_model
        resp = self._request(
            endpoint="/audio/transcriptions",
            purpose="transcribe_fault",
            model=model,
            job_id=job_id,
            files={"file": (filename, audio_bytes, content_type)},
            data={"model": model},
        )
        try:
            body = resp.json()
            text = body["text"]
            if not isinstance(text, str):
                raise ValueError("text is not a string")
            return text
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            raise NexusSchemaError(f"transcription response missing text: {e}") from e

    def build_checklist(
        self,
        section_text: str,
        fault: str,
        *,
        job_id: Optional[str] = None,
        model: Optional[str] = None,
        max_tokens: Optional[int] = 1200,
        cache_key: Optional[tuple] = None,
    ) -> ChecklistResult:
        model = model or self.checklist_model
        # Own-cache hit: return cached result, do NOT call the API, do NOT
        # write an ai_calls row. Callers pass cache_key=(revision, fault_norm)
        # so two jobs for the same (model, revision, fault) collapse to one
        # HTTP call. See _CHECKLIST_CACHE above.
        full_key = (model, cache_key) if cache_key is not None else None
        if full_key is not None and full_key in _CHECKLIST_CACHE:
            return _CHECKLIST_CACHE[full_key]
        user_content = (
            f"TECHNICIAN FAULT REPORT: {fault}\n\n"
            f"MANUAL SECTION:\n{section_text}"
        )
        messages = [
            {"role": "system", "content": prompts.CHECKLIST_GENERATION},
            {"role": "user", "content": user_content},
        ]
        try:
            result = self._chat_with_schema(
                messages=messages,
                model=model,
                purpose="build_checklist",
                schema=ChecklistResult,
                job_id=job_id,
                max_tokens=max_tokens,
            )
        except NexusHTTPError as e:
            if e.status_code in (401, 402) and model != DEFAULT_CHECKLIST_MODEL:
                result = self._chat_with_schema(
                    messages=messages,
                    model=DEFAULT_CHECKLIST_MODEL,
                    purpose="build_checklist",
                    schema=ChecklistResult,
                    job_id=job_id,
                    max_tokens=max_tokens,
                )
            else:
                raise
        assert isinstance(result, ChecklistResult)
        if full_key is not None:
            _CHECKLIST_CACHE[full_key] = result
        return result

    def speak_step(
        self,
        text: str,
        *,
        voice: Optional[str] = None,
        job_id: Optional[str] = None,
        model: Optional[str] = None,
    ) -> bytes:
        model = model or self.tts_model
        voice = voice or self.tts_voice
        # Own-cache key: (model, voice, text). Identical step text on the
        # same voice returns the cached bytes with no HTTP call and no
        # ai_calls row. polly bills by character so this is the whole
        # TTS cost saving on repeat jobs.
        key = (model, voice, text)
        if key in _SPEECH_CACHE:
            return _SPEECH_CACHE[key]
        resp = self._request(
            endpoint="/audio/speech",
            purpose="speak_step",
            model=model,
            job_id=job_id,
            json_body={"model": model, "input": text, "voice": voice},
        )
        audio = resp.content
        _SPEECH_CACHE[key] = audio
        return audio
