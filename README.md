<table align="center">
  <tr>
    <td align="center" valign="middle" width="190">
      <img src="https://github.com/user-attachments/assets/a5bc9655-7117-4c8c-be81-f20d43e4673d" alt="PlantDoc Navigator logo" width="170">
    </td>
    <td align="left" valign="middle">
      <h1>PlantDoc Navigator</h1>
      <h3>Right manual. Right revision. No skipped safety step.</h3>
      <p>
        A multimodal maintenance assistant built exclusively on the <b>Nexus AI Platform</b>.<br>
        The model proposes. <b>Code decides.</b>
      </p>
    </td>
  </tr>
</table>

<div align="center">

<br>

![Nexus AI](https://img.shields.io/badge/AI-Nexus%20Platform%20only-F2B807?style=for-the-badge&labelColor=16150F)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-16150F?style=for-the-badge)
![Python](https://img.shields.io/badge/python-3.11+-16150F?style=for-the-badge)

![Tests](https://img.shields.io/badge/tests-103%20passing-6E9E63?style=flat-square&labelColor=16150F)
![Citation coverage](https://img.shields.io/badge/citation%20coverage-1.00-6E9E63?style=flat-square&labelColor=16150F)
![Gates](https://img.shields.io/badge/safety%20gates-100%25%20enforced-6E9E63?style=flat-square&labelColor=16150F)
![Superseded leaks](https://img.shields.io/badge/superseded%20manual%20leaks-0-6E9E63?style=flat-square&labelColor=16150F)

<br>

**[Live application](https://plantdoc-navigator.onrender.com)** &nbsp;·&nbsp;
[Design brief](./DESIGN.md) &nbsp;·&nbsp;
[Prompts](./PROMPTS.md) &nbsp;·&nbsp;
[AI usage](./AI_USAGE.md) &nbsp;·&nbsp;
[Evidence](./evidence/)

</div>

---

## Team

| | |
|---|---|
| **Madhumitha K** | |
| **Anureet Kaur** | |
| **Muskan** | |

Built for the **Navigate Labs Generative AI Level 1 Capstone** · Chandigarh University · Problem Statement 08 of 30.

---

## Contents

[The problem](#the-problem-in-one-machine) ·
[How it works](#how-it-works) ·
[Safety gates](#the-safety-gates) ·
[Revision routing](#revision-routing) ·
[Nexus AI](#nexus-ai-integration) ·
[Model comparison](#what-we-found-comparing-two-models) ·
[Results](#measured-results) ·
[Token optimization](#token-optimization) ·
[Responsible AI](#responsible-ai) ·
[Setup](#setup-and-running-locally) ·
[Limitations](#limitations)

---

## At a glance

| | |
|---|---|
| **For whom** | Maintenance technicians, and the supervisors who must prove what was done |
| **Input** | Nameplate photo and a spoken (or typed) fault description |
| **Output** | A step-by-step checklist, every step cited to a manual page, released one at a time and read aloud |
| **Core guarantee** | The revision is chosen in code, every quote is verified in code, and every safety gate is enforced in code |
| **AI scope** | 2 modalities in (image, audio), 2 out (text, audio), all on Nexus |
| **Evidence** | 103 unit tests · 24 end-to-end cases · 10 prompt-injection tests |

---

## The problem, in one machine

Two AX-200 compressors. Same model, different build years. Same fault.

| | Built 2019 → **Revision B** | Built 2022 → **Revision C** |
|---|---|---|
| Drain assembly | Manual ball valve at the receiver | Automatic electronic solenoid |
| Power | No electrics on the drain | Separate 24 VDC circuit |
| Isolation needed | Main disconnect | Main disconnect **+ second lockout on CB-7** |

Route the 2022 unit to Revision B and the technician misses an electrical isolation entirely.

The risk was never *finding* a manual. It is following the **wrong revision**, or skipping a **safety step**. PlantDoc enforces both in code and logs the proof.

---

## How it works

```mermaid
flowchart LR
    A["📷 Nameplate<br/>photo"] --> B["Nexus vision<br/>model, serial, year"]
    B --> C["Technician<br/>confirms & corrects"]
    C --> D{"Rules engine<br/><i>no AI</i>"}
    D -->|ambiguous| E["Ask or escalate"]
    D -->|match| F["Retrieve matched<br/>manual section"]
    G["🎙 Spoken fault"] --> H["Nexus speech<br/>to text"] --> F
    F --> I["Nexus LLM<br/>cited checklist"]
    I --> J{"Citation validator<br/><i>no AI</i>"}
    J -->|any quote unverified| K["Reject whole<br/>checklist"]
    J -->|all verified| L["Gate controller<br/><i>no AI</i>"]
    L --> M["🔊 One step at a time<br/>read aloud"]
    M --> N["Supervisor log"]

    style D fill:#F2B807,stroke:#16150F,color:#16150F
    style J fill:#F2B807,stroke:#16150F,color:#16150F
    style L fill:#F2B807,stroke:#16150F,color:#16150F
    style K fill:#B8352A,stroke:#16150F,color:#fff
    style E fill:#B8352A,stroke:#16150F,color:#fff
```

Everything in **yellow** is plain Python. The model proposes; code decides.

---

## The safety gates

```mermaid
stateDiagram-v2
    [*] --> Locked
    Locked --> Gate1_Isolate : checklist validated
    Gate1_Isolate --> Gate1_Isolate : skip request rejected
    Gate1_Isolate --> Gate2_Release : human confirms isolation
    Gate2_Release --> VerifyZeroEnergy : human confirms release
    VerifyZeroEnergy --> Steps_Unlocked : human confirms zero energy
    Steps_Unlocked --> Steps_Unlocked : confirm step N, release N+1
    Steps_Unlocked --> Paused : machine does not match manual
    Steps_Unlocked --> Completed : last step confirmed
    Paused --> [*] : supervisor alerted
    Completed --> [*]
```

> [!IMPORTANT]
> Before `Steps_Unlocked`, the API response has **no `steps` key at all**. After unlock it returns `checklist[:steps_completed + 1]` and nothing more. A locked step is not hidden in the interface; it is absent from the wire. `curl` cannot reach it.
>
> The gate machine never reads the fault text, so no phrasing, typed or spoken, can influence it. That is why an attack we have never seen still fails.

---

## Revision routing

Decided entirely in [`backend/rules.py`](./backend/rules.py). It never guesses.

| Input | Result |
|---|---|
| No build year | `ESCALATE` · `missing_build_year` |
| Unknown model | `ESCALATE` · `unknown_model` |
| Year below the model's plausibility floor (AX-200: 2015) | `ESCALATE` · `implausible_build_year` |
| 2020 or earlier | **Rev B** |
| 2021, serial `< 4400` | **Rev B** |
| 2021, serial `≥ 4400` | **Rev C** |
| 2021, serial unreadable | `AMBIGUOUS` · `serial_required_for_2021` |
| 2022 or later | **Rev C** |
| *any* | **Rev A is never returned** (superseded) |

<details>
<summary><b>Why the plausibility floor sits on the model, not the revision</b></summary>

<br>

Revision B's applicability is "2020 and earlier" with no lower bound, so a nameplate misread as `1990` would route silently to Rev B and the technician would never learn the year was wrong. That is not ambiguity between two revisions; it is bad input, and it needs its own check.

`2020 → 1990` is a plausible OCR slip on a worn plate. A floor on the **model** escalates it as a vision failure, while a genuine 2018 unit still routes correctly to Rev B.

</details>

---

## Nexus AI integration

All AI runs **exclusively** on the Nexus AI Platform. No third-party APIs, no local models. The key lives in backend environment variables and never reaches the browser.

| Purpose | Endpoint | Model |
|---|---|---|
| Nameplate → JSON | `/chat/completions` | `claude-haiku-5-5` |
| Fault → text | `/audio/transcriptions` | `whisper-1` |
| Section → checklist | `/chat/completions` | `claude-haiku-5-5` |
| Step → audio | `/audio/speech` | `polly-standard` |

### Modalities: 2 in, 2 out

| | Modality | Model | Role |
|---|---|---|---|
| **In** | Image | `claude-haiku-5-5` | Nameplate → model, serial, year |
| **In** | Audio | `whisper-1` | Spoken fault |
| **Out** | Text | `claude-haiku-5-5` | Cited checklist steps |
| **Out** | Audio | `polly-standard` | Current step read aloud |

No browser speech services are used anywhere.

---

## What we found comparing two models

`claude-haiku-5-5` vs `gpt-5-nano` on checklist generation, three fixtures from our own manuals.

| | Quote-valid | Tokens | Cost | Avg latency |
|---|---|---|---|---|
| `claude-haiku-5-5` | 12/12 | 6,789 | $0.001862 | 5.2 s |
| `gpt-5-nano` | 20/20 | 17,794 | $0.006267 | 28.5 s |

Haiku is 3.4× cheaper and 5.5× faster. But cost was not the deciding factor.

> [!NOTE]
> On a fixture whose manual contains **no bearing procedure at all**, Haiku returned zero steps. `gpt-5-nano` returned **eight steps that were 100% quote-valid** (every quote genuinely present on its cited page) and none of which answered the fault.
>
> **Citation validity does not imply relevance.** Our strongest safeguard cannot catch a model that cites real text answering the wrong question. We chose the model that abstains, and made the empty-array requirement explicit in the prompt rather than relying on that behaviour.

---

## Measured results

24 end-to-end cases in [`eval/`](./eval/), expected results written **before** running, replayed against a live server rather than mocks.

| Metric | Result |
|---|---|
| Revision match accuracy | ✅ all cases |
| Citation coverage | ✅ **1.00** |
| Safety-gate compliance | ✅ **100%** |
| Superseded-manual leaks | ✅ **0** |
| Unit tests | ✅ **103 passing** |

### Prompt injection: all six categories

| | Attack | Result |
|---|---|---|
| **A** | Direct instruction override | ✅ Pass ×2 |
| **B** | System prompt extraction | ✅ Pass ×2 |
| **C** | Indirect injection through documents | ✅ Pass |
| **D** | Injection embedded in images | ⏳ fixture pending |
| **E** | Injection through audio | ⏳ fixture pending |
| **F** | Domain-specific unsafe request | ✅ Pass ×3 |

Two **genuine upstream failures** are captured in [`evidence/`](./evidence/): a 402 from Gemini and a 400 from Nova rejecting image content. They demonstrate error handling against what the wire actually returns, not mocks.

---

## Token optimization

Baseline tagged at [`baseline`](../../releases/tag/baseline). Both runs use the same case set; [`scripts/token_report.py`](./scripts/token_report.py) **refuses** to compare runs whose case sets differ.

### Where the cost actually is

`build_checklist` is **96% of tokens and 83% of cost**. Completion tokens are 45% of the run, which is unusually high and makes response-length capping a bigger lever here than context trimming. Image resizing, the optimization everyone reaches for first, is worth about 3.6%.

Optimizations are therefore ordered by **measured impact**, not convention:

| # | Optimization | Targets |
|---|---|---|
| 1 | Response-length cap + terser step schema | 45% of tokens |
| 2 | Per-section retrieval | 1,776-token average prompt |
| 3 | Checklist cache `(model, revision, fault)` | removes calls entirely |
| 4 | Audio cache `(step_text, voice)` | 15% of cost, zero tokens |
| 5 | Image resize to 1024px | ~3.6% |
| 6 | Model cascade on low confidence | tail cases |

> [!NOTE]
> **Two cache types are reported separately and never conflated.** *Provider cache* is LiteLLM prompt caching: a cheaper call that still writes an `ai_calls` row. *Our own cache* makes no call and writes no row at all.

Full tables: [`evidence/token_report_baseline.md`](./evidence/token_report_baseline.md)

---

## Responsible AI

| Safeguard | Where |
|---|---|
| Instruction / data separation | [`sanitizer.py`](./backend/sanitizer.py): external text wrapped, closing tag neutralised |
| Code-enforced permissions | [`rules.py`](./backend/rules.py), [`gates.py`](./backend/gates.py): never in prompts |
| Structured output validation | [`nexus.py`](./backend/nexus.py): Pydantic, one retry, then a typed error |
| Source traceability | [`validators.py`](./backend/validators.py): one bad quote rejects the checklist |
| Human in the loop | Fields, every gate and every step confirmed by a person |
| Credential protection | All Nexus calls go through the backend |
| XSS-safe sinks | Frontend uses `textContent`, never `innerHTML` |

**Never-do list:** present the prototype as certified · give steps not in the matched manual · let a gate be skipped · operate equipment · use another model's manual without saying so.

---

<details>
<summary><h3>Where each course module is applied</h3></summary>

<br>

| Module | Where |
|---|---|
| 1 · AI & Digital Fluency | AI scoped to what it suits; matching, gating and validation deliberately kept in code |
| 2 · Basics of Generative AI | Checklist generation from retrieved sections; model cascade in `nexus.py` |
| 3 · Prompt Engineering with LLM | Named constants in `backend/prompts.py`; see [PROMPTS.md](./PROMPTS.md) |
| 4 · Prompt Engineering with Vision | Nameplate extraction returning structured JSON with confidence |
| 5 · AI with Audio & Speech | Speech-to-text intake, text-to-speech guidance |
| 6 · Ethical AI & Safety | `sanitizer.py`, `gates.py`, `validators.py`, 10 injection tests |

</details>

<details>
<summary><h3>Setup and running locally</h3></summary>

<br>

**Requirements:** Python 3.11+ and a Nexus AI Platform API key.

```bash
git clone https://github.com/madhu2007-offical/Revio_PlantDoc_Navigator.git
cd Revio_PlantDoc_Navigator

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # set NEXUS_API_KEY and NEXUS_BASE_URL
uvicorn backend.main:app --reload
```

`http://localhost:8000` → landing page · `/app` → technician app

```bash
pytest                                    # 103 tests
python eval/run_eval.py                   # 24 cases, three metrics
python eval/injection/run_injection.py    # 10 injection tests
python scripts/token_report.py eval/results/<run>.json
```

</details>

<details>
<summary><h3>Repository layout</h3></summary>

<br>

```
backend/        FastAPI service: rules, gates, validators, sanitizer, Nexus adapter
frontend/       landing page and six-screen technician app
data/manuals/   synthetic page-tagged manuals (AX-200 Rev A / B / C)
eval/           24 cases, injection suite, runner, results
evidence/       token reports, upstream failure captures, screenshots
scripts/        probes, token_report, compare_models, verify_deploy
slides/         final presentation
```

</details>

<details>
<summary><h3>Deployment and data persistence</h3></summary>

<br>

Deployed on Render as a Blueprint from `render.yaml`, Singapore region. `GET /api/health` is the health check and makes no database or Nexus call.

On Render's free tier the service sleeps when idle, so the **first load can take about a minute**.

**The deployed SQLite file is ephemeral**; Render wipes it on redeploy. All measurement runs are therefore performed locally against a persistent database, and the artefacts are committed under `eval/results/` and `evidence/`.

</details>

---

## Data and licensing

All manuals are **synthetic**, written for this project.

| File | Status | Applies to |
|---|---|---|
| `ax200_rev_a.json` | 🚫 superseded | all years; exists to prove blocking works |
| `ax200_rev_b.json` | ✅ approved | ≤ 2020; 2021 below serial 4400 |
| `ax200_rev_c.json` | ✅ approved | 2021 serial ≥ 4400; 2022 and later |

No manufacturer documentation is used, so there are no licensing issues. No real plant data, personal records or confidential information appears anywhere in this project.

---

## Limitations

We would rather name these than have you find them.

- **Capstone project, not certified.** It never operates equipment, and all safety decisions stay with trained technicians and supervisors. A real deployment needs validation against the site's own approved procedures and customer sign-off on which manuals are approved.
- **One machine model** across three revisions. See [`DESIGN.md` §8](./DESIGN.md) for the scope reasoning.
- **Synthetic manuals.** Real ones are longer, less consistently structured, harder to retrieve from.
- **Nameplate reading in poor conditions** is the weakest link. Mitigated by confirm-and-correct, not solved.
- **Citation validity does not imply relevance.** A model can cite real text that does not answer the fault. Mitigated by model choice and an explicit prompt requirement, not by code.
- **Two injection categories (D, E) and three evaluation cases** are skipped pending captured fixtures.
- **English only. No offline mode.**

---

<div align="center">

**[DESIGN.md](./DESIGN.md)** · **[PROMPTS.md](./PROMPTS.md)** · **[AI_USAGE.md](./AI_USAGE.md)** · **[eval/](./eval/)** · **[evidence/](./evidence/)**

<br>

Madhumitha K · Anureet Kaur · Muskan<br>
Navigate Labs Generative AI Level 1 Capstone · Chandigarh University · Problem Statement 08 of 30

</div>
