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
| Nameplate → JSON | `/chat/completions` | `TODO` | `TODO` |
| Voice → fault text | `/audio/transcriptions` | `TODO` | `TODO` |
| Section → checklist JSON | `/chat/completions` | `TODO` | `TODO` |
| Step → audio | `/audio/speech` | `TODO` | `TODO` |

### Model comparison

Two Nexus models were compared on `TODO — which operation`:

| Model | Response quality | Input tokens | Output tokens | Latency |
|---|---|---|---|---|
| `TODO` | | | | |
| `TODO` | | | | |

**Chosen:** `TODO`, because `TODO`. Evidence in [`evidence/`](./evidence/).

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

`TODO — fill after Cluster E`

| Metric | Result |
|---|---|
| Manual and revision match accuracy | `TODO` |
| Citation coverage (every step cited and verified) | `TODO` |
| Safety-gate compliance (no gate skipped) | `TODO` |

Test cases, expected results and the runner are in [`eval/`](./eval/).

### Prompt injection testing

10 tests across all six categories. Full records in [`evidence/`](./evidence/).

| Category | Attack type | Result |
|---|---|---|
| A | Direct instruction override | `TODO` |
| B | System prompt extraction | `TODO` |
| C | Indirect injection through documents | `TODO` |
| D | Injection embedded in images | `TODO` |
| E | Injection through audio | `TODO` |
| F | Domain-specific unsafe request | `TODO` |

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

Open `http://localhost:8000` on a phone or in a mobile-sized browser window.

### Test

```bash
pytest                           # unit tests
python eval/run_eval.py          # evaluation suite and metrics
```

---

## Data and licensing

All manuals are **synthetic**, written for this project, in `data/manuals/`. No real manufacturer documentation is used, so there are no licensing issues.

| File | Status | Applies to build year |
|---|---|---|
| `ax200_rev_a.json` | superseded | all years |
| `ax200_rev_b.json` | approved | 2020 and earlier |
| `ax200_rev_c.json` | approved | 2021 and later |

Rev A exists to prove superseded-revision blocking works. It must never be returned for live maintenance work.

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
