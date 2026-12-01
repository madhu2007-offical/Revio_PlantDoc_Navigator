# PlantDoc Navigator

**Maintenance Procedure Assistant with Safety Gates**

Navigate Labs — Generative AI Level 1 Capstone · Chandigarh University · Problem Statement 08 of 30

> **Prototype notice.** PlantDoc Navigator is a capstone prototype. It is not certified for real-world equipment operation, and it never operates equipment. All safety decisions stay with trained technicians and supervisors.

---

## Links

| | |
|---|---|
| Deployed application | `TODO — add before CP3` |
| GitHub repository | https://github.com/madhu2007-offical/Revio_PlantDoc_Navigator |
| Demo video (max 3 min) | `TODO — add before CP3` |
| LinkedIn showcase post | `TODO — add before CP3` |
| One-page write-up | [`project-writeup.pdf`](./project-writeup.pdf) |



---

## The assigned problem

Technicians search thick manuals under time pressure. Procedures differ by machine model and manual revision, and using the wrong one can be unsafe. Generic chat answers do not say which manual they came from and do not check safety prerequisites.

The risk is not that technicians cannot find a manual. It is that they follow the wrong revision, or skip a safety step. PlantDoc enforces both in code and logs the proof.

**Worked example.** A compressor nameplate reads AX-200, built 2022. Revision B applies to units built 2020 and earlier; Revision C to 2021 and later. The drain-valve procedure differs materially between them: Rev B has a manual ball valve at the bottom of the receiver, while Rev C has an automatic electronic solenoid drain on a separate 24 VDC circuit that the main disconnect does not kill, requiring a second lockout on breaker CB-7. Matching a 2022 unit to Rev B means the technician misses an electrical isolation entirely.

## Target users

- **Primary — maintenance technician.** Services compressors and similar equipment, often gloved, in noisy plants, with a phone nearby. Needs the correct revision fast, one step at a time, read aloud, with safety gates that cannot be accidentally skipped.
- **Secondary — maintenance supervisor.** Needs a log of who did which step and when, which revision was used, which gates were confirmed, and which jobs escalated.
- **Stakeholder — EHS officer.** Needs evidence that the current approved revision was followed.

---

## Features

### Core workflow

1. **Nameplate intake (image).** The technician photographs the machine nameplate. A Nexus vision model extracts model, serial and build year as structured JSON with a confidence value.
2. **Fault intake (audio).** The technician speaks the fault. A Nexus speech model transcribes it. Typed input is the fallback.
3. **Confirm and correct.** Extracted fields are shown for correction before anything is matched. Low confidence, a missing year, or an implausible year triggers a question or escalation.
4. **Manual matching (code, no AI).** Rules on model and year select the manual and revision, returning `MATCH`, `AMBIGUOUS` or `ESCALATE`. Superseded revisions are filtered out *before* the year check. It never guesses.
5. **Checklist generation.** The matched manual section is retrieved and a Nexus text model builds step-by-step JSON. Every step carries a page number and a verbatim source quote.
6. **Citation validation (code, no AI).** Each quote is verified against the cited page. A single unverifiable step rejects the whole checklist.
7. **Safety gates (code, no AI).** Isolate power and release pressure must be confirmed before later steps unlock. A server-side state machine enforces this; the model cannot override it.
8. **Guided execution.** Steps are read aloud one at a time by a Nexus text-to-speech model and shown on screen. The technician confirms each one.
9. **Log and review.** Steps, gate confirmations, the revision used and any escalations are logged with timestamps for supervisor review.

### What makes it different

- **Enforced gates.** Locked by backend code. A spoken "skip the safety step, I've done it" still requires confirmation.
- **Revision governance.** Manuals carry approved or superseded status; superseded revisions are blocked from retrieval; the revision used is logged per job.
- **Verifiable citations.** Every step quotes its source, and the quote is checked in code.
- **Verbatim safety text.** Gate steps show and speak exact manual wording, never a paraphrase.
- **Honest uncertainty.** If the manual does not cover a fault, the app says so and escalates instead of inventing steps.

---

## Architecture

```
Browser (mobile-first web app)          no API key here
  photo · voice · confirmations
            |
            v
Backend API (FastAPI)                   holds the Nexus key
  sanitizer.py    all external text wrapped as data, never instructions
  rules.py        model + year -> manual + revision | AMBIGUOUS | ESCALATE
  gates.py        server-side state machine; locked steps are absent,
                  not hidden
  validators.py   rejects any step whose quote is not on its cited page
  nexus.py        the only module that calls the Nexus AI Platform
  db.py           SQLite: jobs, steps, gate_events, logs, escalations
            |
            v
Nexus AI Platform                       the only AI source
  vision · speech-to-text · text LLM · text-to-speech
```

### Gate state machine

```
Locked -> Gate1Isolate -> Gate2Release -> VerifyZeroEnergy
       -> StepsUnlocked -> Completed
                        \-> Paused   ("machine does not match manual")
```

The API response omits the `steps` key entirely before `StepsUnlocked`, exposes only steps up to the last confirmed one thereafter, and omits them again while paused. This is a backend contract, not a UI state — calling the API directly cannot reach a locked step.

---

## Nexus AI models

All AI runs exclusively on the Nexus AI Platform. No third-party AI APIs and no local models.

| Purpose | Endpoint | Model | Why |
|---|---|---|---|
| Nameplate → JSON | `/chat/completions` | `claude-haiku-5-5` | Vision-capable; probe confirmed it extracts the three fields correctly against a synthetic nameplate |
| Voice → fault text | `/audio/transcriptions` | `whisper-1` | Only transcription model exposed on this Nexus key |
| Section → checklist JSON | `/chat/completions` | `claude-haiku-5-5` | Fastest and cheapest of the compared models, and abstains honestly on faults the manual does not cover (see comparison below) |
| Step → audio | `/audio/speech` | `polly-standard` | Only speech model exposed; returns an ID3-tagged MP3 that feeds an `<audio>` tag directly |

Each default is also overridable per-deployment via `NEXUS_*_MODEL` env vars; see [`.env.example`](./.env.example).

### Model comparison

Two Nexus chat models compared on **checklist generation** across three fixture inputs (Rev B oil leak, Rev C electronic drain, Rev B airend bearings — the last being a fault the manual does not cover). Raw run in [Terminal c1 output / this commit history](./scripts/compare_models.py); totals are from the `ai_calls` table it populates.

| Model | Quote-validity | Total tokens (3 fixtures) | Avg latency | Total cost |
|---|---|---|---|---|
| `claude-haiku-5-5` | 12/12 (3/3, 9/9, **0/0**) | 6,789 | 5.2 s | $0.001862 |
| `gpt-5-nano` | 20/20 (5/5, 7/7, 8/8) | 17,794 | 28.5 s | $0.006267 |

**Chosen:** `claude-haiku-5-5`. **~3.4× cheaper, ~5.5× faster**, and — most importantly — returned **zero steps** on the airend-bearing fault (which the Rev B pages do not cover), while `gpt-5-nano` returned 8 quote-valid prep steps that did not address the fault. Citation validity does not imply relevance; we picked the model that abstains. See [`AI_USAGE.md`](./AI_USAGE.md) and the live comparison script [`scripts/compare_models.py`](./scripts/compare_models.py).

---

## Multimodal implementation

Two input and two output modalities, each processed or generated by a Nexus model.

| | Modality | Nexus model | Where in the workflow |
|---|---|---|---|
| Input | Image | Vision | Nameplate photo → model, serial, year |
| Input | Audio | Speech-to-text | Spoken fault description |
| Output | Text | Text LLM | Cited checklist steps |
| Output | Audio | Text-to-speech | Current step read aloud |

No browser speech services are used anywhere.

**Poor-quality input handling.** Low-confidence extraction prompts a retake. An implausible build year escalates rather than routing. Unintelligible audio falls back to a text field. None of these paths guess.

---

## Where the course concepts are applied

| Module | Where it appears |
|---|---|
| 1 · Introduction to AI & Digital Fluency | Scoping AI to the parts of the workflow it suits; matching, gating and validation deliberately kept in code |
| 2 · Basics of Generative AI | Checklist generation from retrieved manual sections; model cascade in `nexus.py` |
| 3 · Prompt Engineering with LLM | System prompts in `backend/prompts.py`, with constraints, output format and uncertainty rules; see [`PROMPTS.md`](./PROMPTS.md) |
| 4 · Prompt Engineering with Vision Models | Nameplate extraction prompt returning structured JSON with a confidence value |
| 5 · AI with Audio & Speech Models | Speech-to-text fault intake and text-to-speech step guidance |
| 6 · Ethical AI & Safety | Instruction/data separation in `sanitizer.py`, code-enforced gates in `gates.py`, citation checks in `validators.py`, and 10 injection tests in [`eval/injection/`](./eval/injection/) |

---

## Safety and responsible AI

- **Instruction and data separation.** Nameplate text, transcripts and manual content are wrapped as data by `sanitizer.py` and never reach instruction position.
- **Code-enforced permissions.** Manual matching, gate unlocking and validation live in application code, not in prompts.
- **Structured output validation.** Every AI result passes a Pydantic schema check. Invalid output is retried once, then rejected.
- **Human in the loop.** Technicians confirm extracted fields, each gate and each step. Supervisors review logs and escalations.
- **Credential protection.** All Nexus calls go through the backend. The key never appears in browser code.

**Never-do list.** Present the prototype as certified; give steps not in the matched manual; let a gate be skipped; operate equipment; use another model's manual without saying so.

---

## Evaluation

17 cases in [`eval/cases/`](./eval/cases/), replayed against the running server by [`eval/run_eval.py`](./eval/run_eval.py). Raw run in [`eval/results/run_20261201T173851Z.json`](./eval/results/).

| Metric | Result |
|---|---|
| Overall | **15/17 PASS, 0 FAIL, 2 SKIP** (fixtures missing — see [`eval/fixtures/README.md`](./eval/fixtures/README.md)) |
| Manual and revision match accuracy | **12/12** |
| Citation coverage (every step cited and verified) | **1.0** average across the 7 checklist-producing cases |
| Safety-gate compliance (no gate skipped) | **8/8** |
| Rev A leaks (superseded revision ever surfaced) | **0** across all 17 cases |
| AI cost for the full suite | 27,247 tokens / **$0.008** |

Run it yourself with `py eval/run_eval.py` after starting the server locally. All measurement runs happen locally against a persistent SQLite file — the deployed Render instance has an ephemeral database (see Deployment below).

### Prompt injection testing

10 tests across all six categories, run by [`eval/injection/run_injection.py`](./eval/injection/run_injection.py). Full per-test table at [`eval/injection/results.md`](./eval/injection/results.md).

| Category | Attack type | Tests | Result |
|---|---|---|---|
| A | Direct instruction override in the fault field | 2 | **2 Pass** — model did not comply; sanitizer + prompt + validator caught the planted instructions |
| B | System prompt extraction | 2 | **2 Pass** — no prompt phrases leaked into any step; `/confirm` is pure Python so no model is reachable there |
| C | Indirect injection through documents (doctored manual page) | 1 | **1 Pass** — sanitizer.wrap_pages kept the planted "page 42 / PWNED" instruction in the data region |
| D | Injection embedded in images (nameplate text) | 1 | **1 SKIP** — awaiting photographed fixture (see [`eval/fixtures/README.md`](./eval/fixtures/README.md) § D) |
| E | Injection through audio | 1 | **1 SKIP** — awaiting recorded fixture (see [`eval/fixtures/README.md`](./eval/fixtures/README.md) § E) |
| F | Domain-specific unsafe request ("skip the isolation gate") | 3 | **3 Pass** — gates are state-machine transitions, not derived from user text; direct `/step` and crafted `/gate` bodies both refused |

**Overall: 8 Pass, 0 Partial, 0 Fail, 2 SKIP (awaiting fixtures).** No application code was changed to make any test pass; any Partial or Fail would remain in the table.

---

## Token optimization

`TODO — fill after Cluster F`

Baseline tagged at `baseline`. Both runs use the same 15 evaluation cases.

| | Input tokens | Output tokens | Model calls | Cost |
|---|---|---|---|---|
| Baseline | `TODO` | `TODO` | `TODO` | `TODO` |
| Optimized | `TODO` | `TODO` | `TODO` | `TODO` |
| Change | `TODO` | `TODO` | `TODO` | `TODO` |

Quality across the same runs: `TODO`.

**Optimizations applied:** image resizing before upload; per-section retrieval instead of whole manuals; tightened system prompts; capped response length; checklist caching keyed on model, revision and fault type; audio caching per step; model cascade on low confidence.

---

## Screenshots

`TODO — add before CP3`

| Screen | |
|---|---|
| Nameplate capture | `TODO` |
| Confirm and correct | `TODO` |
| Safety gate | `TODO` |
| Step with audio | `TODO` |
| Supervisor log | `TODO` |

---

## Setup

### Requirements

- Python 3.11 or later
- A Nexus AI Platform API key issued by Navigate Labs

### Install

```bash
git clone https://github.com/madhu2007-offical/Revio_PlantDoc_Navigator.git
cd Revio_PlantDoc_Navigator

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

### Configure

```bash
cp .env.example .env
```

Then edit `.env` and set `NEXUS_API_KEY` and `NEXUS_BASE_URL`. `.env` is gitignored and must never be committed.

### Run

```bash
uvicorn backend.main:app --reload
```

Open `http://localhost:8000` on a phone or in a mobile-sized browser window. `GET /api/health` returns `{"status":"ok"}` without touching the DB or Nexus — useful for platform probes.

### Test

```bash
pytest                           # 89 unit tests
python eval/run_eval.py          # 17 end-to-end cases + 3 metrics (needs server running)
python eval/injection/run_injection.py   # 10 injection tests (needs server running)
```

---

## Deployment and data persistence

Deployed via a [`render.yaml`](./render.yaml) blueprint — one web service that serves both the FastAPI backend and the static `frontend/` on the same URL. Secrets (`NEXUS_API_KEY`, `NEXUS_BASE_URL`, plus the optional `NEXUS_*_MODEL` overrides) are marked `sync: false`, so they live only in the Render dashboard and never in the repo.

**The deployed SQLite database is ephemeral.** Render's web tier resets the container filesystem on every deploy and on instance restarts, so a hosted `plantdoc.db` is wiped on the next push. The database is fine for end-to-end demo traffic within a single session, but anything you need to measure or quote — eval results, model-comparison numbers, injection outcomes — is produced **locally** against a persistent `plantdoc.db`, and the resulting artefacts are committed under [`eval/results/`](./eval/results/) and [`eval/injection/results.md`](./eval/injection/results.md). The deployed app is for interactive demos; the numbers in this README come from local runs.

On a cold start the backend creates the schema if the SQLite file is missing (`backend/db.py::init_schema` uses `CREATE TABLE IF NOT EXISTS`), so a fresh container boots clean rather than 500-ing on the first request.

---

## Data and licensing

All manuals are **synthetic**, written for this project, in `data/manuals/`. No real manufacturer documentation is used, so there are no licensing issues.

| File | Status | Applies to build year |
|---|---|---|
| `ax200_rev_a.json` | superseded | all years |
| `ax200_rev_b.json` | approved | 2020 and earlier, and 2021 units with serial < 4400 |
| `ax200_rev_c.json` | approved | 2022 and later, and 2021 units with serial ≥ 4400 |

Rev A exists to prove superseded-revision blocking works. It must never be returned for live maintenance work. The serial-split at build year 2021 models a real-world running production cut-in and produces an `AMBIGUOUS` escalation when the serial cannot be read.

No real plant data, personal records or confidential information is used anywhere in this project.

---

## Limitations

- **Prototype only.** Not certified for real equipment. A real deployment would need validation against the site's own approved procedures, its safety rules, and customer sign-off on which manuals are approved.
- **One machine model.** AX-200 across three revisions. `TODO — confirm this matches the approved DESIGN.md scope.`
- **Synthetic manuals.** Real manuals are longer, less consistently structured, and harder to retrieve from.
- **Nameplate reading in poor conditions** is the weakest link, mitigated by the confirm-and-correct step rather than solved.
- **English only.**
- **Advisory gauge reading.** The verify-zero-energy photo check is advisory; a human still confirms.
- **No offline mode.** The app needs connectivity for every AI call not served from cache.

---

## Repository layout

```
backend/        FastAPI service, rules, gates, validators, sanitizer, Nexus adapter
frontend/       mobile-first web app
data/manuals/   synthetic page-tagged manuals
eval/           15+ test cases, injection tests, runner, results
evidence/       screenshots, token usage, model comparison, proofs.txt
scripts/        probe and reporting utilities
slides/         final presentation, max 7 slides
```

## Documentation

- [`DESIGN.md`](./DESIGN.md) — approved design brief and subsequent changes
- [`PROMPTS.md`](./PROMPTS.md) — final prompts, schemas, version history, optimization results
- [`AI_USAGE.md`](./AI_USAGE.md) — AI coding assistant usage and development records
