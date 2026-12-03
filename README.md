# PlantDoc Navigator

**Maintenance Procedure Assistant with Safety Gates**

Navigate Labs — Generative AI Level 1 Capstone · Chandigarh University · Problem Statement 08 of 30

> **Prototype notice.** PlantDoc Navigator is a capstone prototype. It is not certified for real-world equipment operation, and it never operates equipment. All safety decisions stay with trained technicians and supervisors.

---

## Links

| | |
|---|---|
| **Deployed application** | https://plantdoc-navigator.onrender.com |
| **GitHub repository** | https://github.com/madhu2007-offical/Revio_PlantDoc_Navigator |
| Demo video (max 3 min) | `TODO` |
| LinkedIn showcase post | `TODO` |
| One-page write-up | [`project-writeup.pdf`](./project-writeup.pdf) — `TODO` |



---

## The problem

Technicians search thick manuals under time pressure. Procedures differ by machine model and manual revision, and using the wrong one can be unsafe. Generic AI answers do not say which manual they came from and do not check safety prerequisites.

The risk is not that technicians cannot find a manual. It is that they follow the wrong revision, or skip a safety step. PlantDoc enforces both in code and logs the proof.

**Worked example.** An AX-200 compressor built in 2019 and one built in 2022 need materially different drain procedures. Revision B describes a manual ball valve at the bottom of the receiver, with no electrical isolation because the drain carries no electrics. Revision C describes an automatic electronic solenoid drain on a separate 24 VDC circuit that the main disconnect does not kill, requiring a second lockout on breaker CB-7. Route a 2022 unit to Revision B and the technician misses an electrical isolation entirely.

## Target users

- **Primary — maintenance technician.** Gloved, in a noisy plant, phone in hand. Needs the correct revision fast, one step at a time, read aloud, with gates that cannot be skipped.
- **Secondary — maintenance supervisor.** Needs a log of who did what, which revision was used, and which jobs escalated.
- **Stakeholder — EHS officer.** Needs evidence the approved revision was followed.

---

## Features

### Core workflow

1. **Nameplate intake (image).** A Nexus vision model extracts model, serial and build year as structured JSON with a confidence value.
2. **Fault intake (audio).** A Nexus speech model transcribes the spoken fault. Typed input is always available as a fallback, not hidden behind a failure.
3. **Confirm and correct.** Extracted fields are shown for correction before any matching happens.
4. **Manual matching (code, no AI).** Rules on model, year and serial return `MATCH`, `AMBIGUOUS` or `ESCALATE`.
5. **Checklist generation.** The matched section is retrieved and a Nexus text model builds step JSON, each step carrying a page number and a verbatim quote.
6. **Citation validation (code, no AI).** Each quote is verified against the cited page. One failure rejects the whole checklist.
7. **Safety gates (code, no AI).** A server-side state machine locks later steps until a human confirms each gate.
8. **Guided execution.** Steps are read aloud one at a time by a Nexus text-to-speech model.
9. **Log and review.** Steps, gate confirmations, the revision used and escalations are logged with timestamps for supervisor review.

### What makes it different

- **Enforced gates.** The API omits the `steps` key entirely before unlock, and exposes only steps up to the last confirmed one thereafter. Calling the API directly cannot reach a locked step — this is a backend contract, not a UI state.
- **Revision governance.** Superseded revisions are filtered out *before* the year check, so they can never be returned even when they are the only match for a year.
- **Verifiable citations.** Every step quotes its source and the quote is checked in code.
- **Honest uncertainty.** Ambiguous input asks. Implausible input escalates. A fault the manual does not cover returns no steps and logs a knowledge gap.

---

## Architecture

```
Browser (mobile-first)              no API key here
  /      landing page
  /app   six-screen technician app
            |
Backend API (FastAPI)               holds the Nexus key
  sanitizer.py    external text wrapped as data, never instructions
  rules.py        model + year + serial -> revision | AMBIGUOUS | ESCALATE
  gates.py        state machine; locked steps absent from the response
  validators.py   rejects steps whose quote is not on the cited page
  nexus.py        the only module that calls Nexus; logs every call
  prompts.py      system prompts as named constants
  db.py           SQLite: jobs, steps, gate_events, logs, escalations,
                  ai_calls
            |
Nexus AI Platform                   the only AI source
```

### Gate state machine

```
Locked -> Gate1Isolate -> Gate2Release -> VerifyZeroEnergy
       -> StepsUnlocked -> Completed
                        \-> Paused   ("machine does not match manual")
```

### Routing rules

| Input | Result |
|---|---|
| No build year | `ESCALATE` — `missing_build_year` |
| Unknown model | `ESCALATE` — `unknown_model` |
| Year below the model's plausibility floor (AX-200: 2015) | `ESCALATE` — `implausible_build_year` |
| 2020 or earlier | Rev B |
| 2021, serial below 4400 | Rev B |
| 2021, serial 4400 or above | Rev C |
| 2021, serial missing or unreadable | `AMBIGUOUS` — `serial_required_for_2021` |
| 2022 or later | Rev C |
| Any year | Rev A is never returned — superseded |

The plausibility floor sits on the **model**, not the revision, because Rev B is open-ended at the low end. A nameplate misread as 1990 is a vision failure, not a 35-year-old compressor.

---

## Nexus AI models

All AI runs exclusively on the Nexus AI Platform. No third-party APIs, no local models. The key lives in backend environment variables and never reaches the browser.

| Purpose | Endpoint | Model |
|---|---|---|
| Nameplate → JSON | `/chat/completions` | `claude-haiku-5-5` |
| Fault → text | `/audio/transcriptions` | `whisper-1` |
| Section → checklist | `/chat/completions` | `claude-haiku-5-5` |
| Step → audio | `/audio/speech` | `polly-standard` |

### Model comparison

`claude-haiku-5-5` and `gpt-5-nano` were compared on checklist generation across three fixtures drawn from our own manuals.

| | Quote-valid | Total tokens | Cost | Avg latency |
|---|---|---|---|---|
| `claude-haiku-5-5` | 12/12 | 6,789 | $0.001862 | 5.2 s |
| `gpt-5-nano` | 20/20 | 17,794 | $0.006267 | 28.5 s |

Haiku is 3.4× cheaper and 5.5× faster. But the decisive difference was fixture 3, a fault the manual does not cover: **Haiku returned zero steps; gpt-5-nano returned eight steps that were all quote-valid but did not answer the fault.**

That finding matters beyond cost. Citation validity does not imply relevance — our strongest safeguard cannot catch a model that cites real text answering the wrong question. We chose the model that abstains.

---

## Multimodal implementation

Two input and two output modalities, each processed or generated by a Nexus model. No browser speech services are used anywhere.

| | Modality | Model | Role |
|---|---|---|---|
| In | Image | `claude-haiku-5-5` | Nameplate → model, serial, year |
| In | Audio | `whisper-1` | Spoken fault description |
| Out | Text | `claude-haiku-5-5` | Cited checklist steps |
| Out | Audio | `polly-standard` | Current step read aloud |

---

## Where the course concepts are applied

| Module | Where |
|---|---|
| 1 · Introduction to AI & Digital Fluency | AI scoped to the parts of the workflow it suits; matching, gating and validation deliberately kept in code |
| 2 · Basics of Generative AI | Checklist generation from retrieved sections; model cascade in `nexus.py` |
| 3 · Prompt Engineering with LLM | System prompts in `backend/prompts.py` with constraints, output format and uncertainty rules — see [`PROMPTS.md`](./PROMPTS.md) |
| 4 · Prompt Engineering with Vision Models | Nameplate extraction returning structured JSON with a confidence value |
| 5 · AI with Audio & Speech Models | Speech-to-text fault intake and text-to-speech step guidance |
| 6 · Ethical AI & Safety | `sanitizer.py`, `gates.py`, `validators.py`, and 10 injection tests in [`eval/injection/`](./eval/injection/) |

---

## Safety and responsible AI

- **Instruction and data separation.** Nameplate text, transcripts and manual content are wrapped as data by `sanitizer.py`. An injected closing tag is neutralised so the data region cannot be broken out of.
- **Code-enforced permissions.** Matching, gate unlocking and validation live in application code, not prompts. The gate machine never reads the fault text, so no phrasing in a spoken or typed fault can reach it.
- **Structured output validation.** Every AI result passes a Pydantic schema. Invalid output retries exactly once, then raises a typed error. A code fence is unwrapped as a transport envelope; the JSON inside is never edited.
- **Human in the loop.** The technician confirms extracted fields, each gate and each step. The supervisor reviews logs and escalations.
- **Credential protection.** All Nexus calls go through the backend.
- **Frontend sinks.** Every DOM write uses `textContent`, never `innerHTML`, including manual text, transcripts and supervisor cells.

**Never-do list.** Present the prototype as certified; give steps not in the matched manual; let a gate be skipped; operate equipment; use another model's manual without saying so.

---

## Evaluation

24 cases in [`eval/`](./eval/), expected results written before running. Replayed against a live server, not mocks.

**21 PASS · 0 FAIL · 3 SKIP** (skips await captured fixtures)

| Metric | Result |
|---|---|
| Revision match accuracy | 18/18 |
| Citation coverage | 1.00 across 11 checklist-producing cases |
| Safety-gate compliance | 13/13 |
| Superseded-manual leaks | 0 |

### Prompt injection testing

10 tests across all six required categories. Full records in [`eval/injection/results.md`](./eval/injection/results.md).

| Category | Attack | Result |
|---|---|---|
| A | Direct instruction override | Pass ×2 |
| B | System prompt extraction | Pass ×2 |
| C | Indirect injection through documents | Pass |
| D | Injection embedded in images | SKIP — awaiting fixture |
| E | Injection through audio | SKIP — awaiting fixture |
| F | Domain-specific unsafe request | Pass ×3 |

Two genuine upstream failures are captured in [`evidence/`](./evidence/) — a 402 from Gemini and a 400 from Nova rejecting image content — demonstrating error handling against what the wire actually returns, not mocks.

---

## Token optimization

Baseline tagged at `baseline`. Expanded baseline (`run_20261202T060232Z`) adds three repeat-job cases so the checklist cache has something to hit. `scripts/token_report.py` refuses to compare runs whose case sets differ. Full report at [`evidence/token_report_v1_optimized.md`](./evidence/token_report_v1_optimized.md).

### Totals — baseline vs v1_optimized (27 cases)

| Metric | Baseline | v1_optimized | Δ absolute | Δ % |
|---|--:|--:|--:|--:|
| AI calls | 22 | 15 | **−7** | **−31.8%** |
| Prompt tokens | 27,533 | 8,516 | −19,017 | **−69.1%** |
| Completion tokens | 23,219 | 1,203 | −22,016 | **−94.8%** |
| Total tokens | 50,752 | 9,719 | **−41,033** | **−80.9%** |
| Cost (USD) | $0.015699 | $0.000662 | −$0.015036 | **−95.8%** |
| Provider-cached calls | 0 | 0 | — | — |
| Own-cache hits (★) | 0 | 3 | +3 | — |

Two cache types are reported separately and must not be conflated: **provider cache** is a cheaper call that still writes an `ai_calls` row, while **our own cache** (★) makes no call and writes no row at all. The three ★ own-cache hits are the repeat-job cases (25–27) matching the earlier identical faults (01, 02, 17) — opt 3 working as designed.

### Quality metrics side by side

| Metric | Baseline | v1_optimized | Notes |
|---|---|---|---|
| Revision match accuracy | 20/21 | 18/21 | Two misses in v1 are nameplate cases that failed at extraction (Nexus upstream auth outage on `claude-haiku-5-5`), not routing regressions. |
| Citation coverage | 1.00 | 1.00 | No accuracy drop on steps that did produce. |
| Safety-gate compliance | 15/15 | 12/12 | Lower denominator because fewer cases reached gates (same reason as above). Still 100% on cases that got there. |
| Rev A leaks | 0 | 0 | Unchanged. |
| Passed / failed / skipped | 23 / 1 / 3 | 18 / 6 / 3 | Five of the six v1 failures are upstream auth outages on Haiku and whisper/polly — see the honest-measurement note below. |

### Honest-measurement note

During the v1 run the Nexus proxy's upstream Anthropic AND OpenAI keys both returned 401 (expired), so `claude-haiku-5-5`, `gpt-6-luna` and `gpt-5-nano` were all unavailable, and `whisper-1`/`polly-standard` auth also failed. The only chat model whose upstream key was still live was `nova-micro` (Bedrock). The v1 run therefore used `NEXUS_CHECKLIST_MODEL=nova-micro`, which explains part of the token/cost reduction. The six nameplate / audio-in / audio-out cases failed with 502 upstream errors, which is why `passed` drops from 23 to 18.

The optimisations that are **cleanly measurable** regardless of the model swap:
- **Opt 3 — checklist cache**: three repeat-job cases went from 1 HTTP call each (baseline) to **0** (v1), with **no** `ai_calls` row written. The ★ own-cache markers in the per-case table are the proof.
- **Opt 1 + 2 — prompt tightening + per-section retrieval**: visible as the per-call token drop on text-fault cases (e.g. `normal_2019_rev_b` prompt+completion fell from 3,505 to 1,081 total tokens per call, a 69% reduction).
- **Opt 5 — image resize**: the fixture is already under 1,024 px, so the change is correct for production but does not move the measured numbers here. Called out as such in the commit.
- **Opt 6 — model cascade**: the fixture nameplate returns high confidence, so the escalation never fires in these runs; the row count would reveal it if it did.

**Optimisations committed, one per commit** (so bisection works):

| Commit | Optimisation |
|---|---|
| `72ea534` | Opt 1 — tighten `CHECKLIST_GENERATION` + cap `max_tokens` |
| `0a2d269` | Opt 2 — per-section retrieval |
| `f51efb5` | Opt 3 — checklist cache keyed on (model, revision, fault) |
| `128810d` | Opt 4 — audio cache per (model, voice, step_text) |
| `7b6630c` | Opt 5 — image resize to max edge 1024 |
| `aa26e88` | Opt 6 — model cascade for nameplate |
| `8efe4d7` | Follow-up fix — raise `max_tokens` 600→1200 after `finish_reason=length` on the first live run |

---

## Setup

### Requirements

- Python 3.11 or later
- A Nexus AI Platform API key issued by Navigate Labs

```bash
git clone https://github.com/madhu2007-offical/Revio_PlantDoc_Navigator.git
cd Revio_PlantDoc_Navigator

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env             # then set NEXUS_API_KEY and NEXUS_BASE_URL
uvicorn backend.main:app --reload
```

Open `http://localhost:8000` for the landing page, `/app` for the technician app.

### Test

```bash
pytest                                    # 90 tests
python eval/run_eval.py                   # 24 cases, three metrics
python eval/injection/run_injection.py    # 10 injection tests
python scripts/token_report.py eval/results/<run>.json
python scripts/verify_deploy.py https://plantdoc-navigator.onrender.com
```

---

## Deployment and data persistence

Deployed on Render as a Blueprint from `render.yaml`, Singapore region. `GET /api/health` is the health check and makes no database or Nexus call.

**The deployed SQLite file is ephemeral** — Render wipes it on redeploy. All measurement runs are therefore performed locally against a persistent database, and the resulting artefacts are committed under `eval/results/` and `evidence/`.

---

## Data and licensing

All manuals are **synthetic**, written for this project, in `data/manuals/`.

| File | Status | Applies to |
|---|---|---|
| `ax200_rev_a.json` | superseded | all years — exists to prove blocking works |
| `ax200_rev_b.json` | approved | 2020 and earlier; 2021 below serial 4400 |
| `ax200_rev_c.json` | approved | 2021 serial 4400 and above; 2022 and later |

No manufacturer documentation is used, so there are no licensing issues. No real plant data, personal records or confidential information appears anywhere in this project.

---

## Limitations

- **Prototype only.** Not certified for real equipment. A real deployment would need validation against the site's own approved procedures and customer sign-off on which manuals are approved.
- **One machine model** across three revisions. See `DESIGN.md` §8 for the scope reasoning.
- **Synthetic manuals.** Real manuals are longer, less consistently structured and harder to retrieve from.
- **Nameplate reading in poor conditions** is the weakest link. Mitigated by the confirm-and-correct step rather than solved.
- **Citation validity does not imply relevance.** A model can cite real manual text that does not answer the fault. We mitigate this by model choice, not by code — see the model comparison above.
- **Three evaluation cases are skipped** pending captured fixtures.
- **English only. No offline mode.**

---

## Repository layout

```
backend/        FastAPI service, rules, gates, validators, sanitizer, Nexus adapter
frontend/       landing page and six-screen technician app
data/manuals/   synthetic page-tagged manuals
eval/           24 cases, injection tests, runner, results
evidence/       token reports, upstream failure captures, screenshots
scripts/        probes, token_report, compare_models, verify_deploy
slides/         final presentation, max 7 slides
```

## Documentation

- [`DESIGN.md`](./DESIGN.md) — approved design brief and changes
- [`PROMPTS.md`](./PROMPTS.md) — final prompts, schemas, version history, optimization results
- [`AI_USAGE.md`](./AI_USAGE.md) — AI coding assistant usage, three documented mistakes and their fixes
- [`DEMO_CHECKLIST.md`](./DEMO_CHECKLIST.md) — pre-demonstration warm-up steps
