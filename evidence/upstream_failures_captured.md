# Evidence — real upstream error bodies from Nexus proxy

Captured during `scripts/probe_vision.py` run on 2026-12-01 against
`https://nexusapi.navigatelabs.ai`. These are real failures from the
underlying providers (Google AI Studio and AWS Bedrock), passed through
the LiteLLM proxy. Full raw response bodies are preserved verbatim
alongside this file:

- [gemini_3.1_flash_lite_402.json](gemini_3.1_flash_lite_402.json)
- [nova_micro_400.json](nova_micro_400.json)

Together with the mocked tests in `backend/tests/test_nexus.py`, they
demonstrate that the production path routes BOTH kinds of real upstream
failure through `NexusHTTPError` and records a row in `ai_calls` with
`status='http_error'` and the error body stored in the `error` column —
no silent fallback, no half-built checklist.

---

## 1. Gemini 402 — upstream Google credits depleted

**Request.** POST `/chat/completions` with model `gemini-3.1-flash-lite`
and a nameplate PNG in an `image_url` content block.

**Response.** HTTP 402. The upstream provider ran out of prepaid credit;
the proxy forwarded the failure untouched. This is NOT a vision-rejection
(we do not know yet whether this model accepts image content via this
proxy) — it is a billing failure at the model provider.

**Body.**

```json
{"error":{"message":"litellm.BadRequestError: GeminiException - {\n  \"error\": {\n    \"code\": 402,\n    \"message\": \"Your prepayment credits are depleted. Please go to AI Studio at https://ai.studio/projects to manage your project and billing. Learn more at https://ai.google.dev/gemini-api/docs/billing#prepay. \",\n    \"status\": \"RESOURCE_EXHAUSTED\"\n  }\n}\n. Received Model Group=gemini-3.1-flash-lite\nAvailable Model Group Fallbacks=None","type":"invalid_request_error","param":null,"code":"402"}}
```

**How `nexus.py` handles it.** `NexusClient._request` sees `status >= 400`,
writes an `ai_calls` row with `status='http_error'`, stores the body
(truncated to 500 chars) in `error`, and raises `NexusHTTPError(402, body)`.
The caller never receives a result.

---

## 2. Nova Micro 400 — model is text-only

**Request.** POST `/chat/completions` with model `nova-micro` and a
nameplate PNG in an `image_url` content block.

**Response.** HTTP 400. Bedrock's response is explicit: the model does not
accept image content blocks. Unlike the Gemini case, this is a
capability-level verdict that justifies permanently keeping `nova-micro`
off the nameplate shortlist.

**Body.**

```json
{"error":{"message":"litellm.BadRequestError: BedrockException - {\"message\":\"This model doesn't support the image content block that you provided. Update the content block and try again.\"}. Received Model Group=nova-micro\nAvailable Model Group Fallbacks=None","type":"invalid_request_error","param":null,"code":"400"}}
```

**How `nexus.py` handles it.** Same path as the 402 — `NexusHTTPError`
with `status_code=400`, one `ai_calls` row with the body in `error`.

---

## Why this is worth more than a mocked test

The mocked tests in `test_nexus.py::test_http_error_raises_and_logs_row`
prove the handler path when WE control the response. These captures prove
the same path handles the shapes real upstream providers actually emit —
LiteLLM-wrapped error strings with embedded JSON from the underlying
provider. A mocked test can drift from reality; a real captured response
cannot.
