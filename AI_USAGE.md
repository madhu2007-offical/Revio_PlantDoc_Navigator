# AI_USAGE.md — PlantDoc Navigator

How AI tools were used to build this project, what was AI-assisted, and three concrete mistakes those tools made or missed that we had to fix. Written for the capstone submission; linked from the top-level README.

---

## 1. Tools used

**For building the project (authoring code, tests and docs)**
- **Claude Code** — Anthropic's CLI agent, invoked inside the Claude desktop app.
- **Model: Claude Opus 4.7** (`claude-opus-4-7`).
- The agent had file-edit, shell, pytest, static-file and browser-pane access throughout. Every change in `git log` carries a `Co-Authored-By: Claude Opus 4.7` trailer.

**At runtime (inside the finished application)**
- **Nexus AI Platform** (`https://nexusapi.navigatelabs.ai`, OpenAI-compatible via LiteLLM) is the only AI source the running app talks to. See [DESIGN.md §3](DESIGN.md).
- Models actually used by the app at runtime: `claude-haiku-5-5` (nameplate vision + checklist), `whisper-1` (fault transcription), `polly-standard` (step read-aloud).

These two layers are kept separate on purpose. Claude Opus 4.7 helped write the code; the deployed app runs on Nexus and never calls Opus.

---

## 2. AI-assisted components

| Component | Human role | AI role |
|---|---|---|
| Problem framing, scope, mentor-approval ask | Author | — |
| [DESIGN.md](DESIGN.md) | Author (verbatim) | Saved to disk only |
| [README.md](https://github.com/madhu2007-offical/Revio_PlantDoc_Navigator/blob/main/README.md) | Author | — |
| Synthetic manuals ([ax200_rev_a/b/c.json](data/manuals/)) | Content spec (Rev A superseded; B manual drain ≤2020; C electronic drain ≥2021; now 2021 serial split) | Drafted the manual-voice text |
| Backend logic — [rules.py](backend/rules.py), [gates.py](backend/gates.py), [validators.py](backend/validators.py), [sanitizer.py](backend/sanitizer.py), [db.py](backend/db.py) | Per-module spec in the capstone prompts | Implementation + tests |
| Nexus adapter — [nexus.py](backend/nexus.py), [prompts.py](backend/prompts.py) | Spec (shared helper, Pydantic schemas, retry policy, env-overridable defaults) | Implementation + 15 mocked tests via httpx MockTransport |
| FastAPI routes — [main.py](backend/main.py) | Route list + enforcement rules | Implementation + 15 API tests via TestClient |
| Frontend — [index.html](frontend/index.html), [style.css](frontend/style.css), [app.js](frontend/app.js) | Screen list, mobile-first, no-framework constraint, textContent-only rule | Implementation + live smoke test in the browser pane |
| Probes — [probe_nexus.py](scripts/probe_nexus.py), [probe_audio.py](scripts/probe_audio.py), [probe_vision.py](scripts/probe_vision.py) | What to check against the real API | Implementation + running against the live proxy |
| Model comparison — [compare_models.py](scripts/compare_models.py) | Spec (same inputs, two models, quality + tokens + latency) | Implementation; **model-choice decision made by the author** after reading its output |
| Evidence files — [evidence/](evidence/) | — | Captured the 402/400 real upstream failures |

**Decisions the author made, not the AI:**
- Scope (one machine model instead of two — mentor-approval question in DESIGN.md §8).
- `claude-haiku-5-5` vs `gpt-5-nano` for checklists (chose "keep both configurable").
- `NEXUS_BASE_URL` resolution (two URLs were in flight; author picked `nexusapi.navigatelabs.ai`).
- Treating the leaked API key as something to rotate (AI flagged it; rotation is the author's job).

---

## 3. Three real mistakes the AI made or missed

These are not "possible mistakes" — they are mistakes that actually happened during this build and are visible in the commit history.

### 3.1 The AI wrote a test that was wrong about the code

**What happened.** While writing the first batch of `rules.match` tests, the AI asserted that `match("AX-200", 1990)` must escalate — on the reasoning that 1990 is "before all approved ranges". It isn't: Rev B's applicability is "2020 and earlier" with **no lower bound**, so 1990 → Rev B is the *correct* routing per the manual. The test failed on first run and the AI's first instinct was to look at the code.

```
FAILED backend/tests/test_rules.py::test_year_before_all_approved_ranges_escalates
assert <RouteStatus.MATCH: 'MATCH'> is <RouteStatus.ESCALATE: 'ESCALATE'>
```

**How it was caught.** Reading the manual-page text again instead of changing the code. Rev B explicitly said "2020 and earlier" — no lower bound. The *test* was wrong.

**How it was fixed, and the second-order fix that came out of it.** The test was rewritten against synthetic rules that actually have a lower bound (so the generic `year_out_of_range` branch could be exercised honestly). More importantly, the incident surfaced a real gap in the design: a vision model that misreads "2020" as "1990" on a nameplate would silently route to Rev B, because Rev B really does cover 1990. The fix was a **per-model plausibility floor** (`PLAUSIBILITY_FLOORS = {"AX-200": 2015}`) checked after `unknown_model` and before any revision match. See commits `da9d29e` (sys-path cleanup for that script run) and `662282f` (plausibility floor + probe_nexus.py).

**Takeaway.** A failing test the AI wrote does not always mean the code is wrong. We now treat the first test-vs-code conflict as "which one matches the manual?".

### 3.2 A probe script's forgiving parser hid a production bug

**What happened.** `scripts/probe_vision.py` has a `_summary_fields()` helper that tries to find model/serial/year in each candidate model's reply. To be useful across models that format their answers differently, it tries bare JSON, then a ```` ```json ```` fence, then a plain substring match. All four tested models scored "yes/yes/yes" against `claude-haiku-5-5`. That's what got written to [evidence/](evidence/).

The **production** path (`backend/nexus.py::_chat_with_schema`) did *not* strip fences. Claude Haiku wraps its JSON in ```` ```json ```` despite being told not to. So the probe's "yes" was true of the probe but **false of the real `extract_nameplate` path**, which would have raised `NexusSchemaError` on every Haiku response.

**How it was caught.** The author read the probe output carefully, noticed the specific string `"```json\\n..."` inside Haiku's content, and asked the AI whether that would parse in `_chat_with_schema`. It wouldn't.

**How it was fixed.** A `_strip_code_fence` helper added to `nexus.py`, called between `content = body["choices"][0]["message"]["content"]` and `json.loads(content)`. It is documented in the code as a **transport-envelope unwrap, not a content repair** — a malformed body inside the fence still raises after one retry. Three new tests pin this down: `test_fenced_valid_response_parses`, `test_fenced_malformed_response_still_raises`, `test_strip_code_fence_unit`. The probe docstring now carries a CAVEAT explaining that its summary parser is deliberately more permissive than `NameplateResult` and that a "yes" in the summary is a smoke signal, not proof. Commit `ff9c4df`.

**Takeaway.** A probe that normalises its output to look at is lying about the production path. From now on probes' tolerant parsing lives next to a warning that says so.

### 3.3 The test suite ran green against a bug the real server crashed on

**What happened.** After Cluster D's backend was in with 81/81 pytest passing (via FastAPI's `TestClient`), the first smoke call to the live server (`py -m uvicorn backend.main:app …`) returned a 500 on `POST /api/jobs/{id}/fault`. The server log showed:

```
sqlite3.ProgrammingError: SQLite objects created in a thread can only be used in that same thread.
The object was created in thread id 19396 and this is thread id 20752.
```

The route is `async def`; the `get_db` dependency is sync. FastAPI runs sync dependencies on a threadpool and async handlers on the event loop. The sqlite connection was created on one thread and used on another when `nexus.py::_log` wrote its `ai_calls` row from inside the awaited `build_checklist`.

**Why the tests missed it.** `TestClient` runs the whole ASGI stack **single-threaded** inside a single asyncio loop. The thread-affinity check never fires because there is only one thread.

**How it was fixed.** `backend/db.py::connect` now passes `check_same_thread=False` to `sqlite3.connect`. Each request still gets its own fresh connection via the dependency, so there is no cross-request connection sharing — only a hand-off between threads within one request, which is what the flag is for. Commit `50a6c08`.

**Takeaway.** A green `TestClient` suite is not enough. Every cluster from here forward also smokes the running server before we call it done.

---

## 4. Where this file came from

This file was drafted by Claude Opus 4.7 at the capstone author's request. The three mistakes above are quoted from events visible in `git log` and in the development transcripts; the author reviewed and edited the write-up before commit.
