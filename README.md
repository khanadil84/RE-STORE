<div align="center">

<img src="docs/banner.svg" alt="RE:STORE — Recover. Rebuild. Restore." width="100%"/>

# RE:STORE

### Recover. Rebuild. Restore.

**Autonomous Household Recovery Intelligence**

Help disaster-affected households organize essential document recovery, preserve
evidence, understand recovery requirements, and coordinate their next steps —
through AI-assisted intelligence and **human-controlled** workflows.

![Python 3.14](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![FastAPI 0.168](https://img.shields.io/badge/FastAPI-0.168-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![Vite 8](https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-3-003B57?logo=sqlite&logoColor=white)
![Sarvam AI](https://img.shields.io/badge/Sarvam_AI-STT%20%2F%20LLM%20%2F%20TTS-FF8A32)

![Backend tests](https://img.shields.io/badge/backend_tests-174_passed-2E7D32)
![Frontend tests](https://img.shields.io/badge/frontend_tests-30_passed-2E7D32)
![Build](https://img.shields.io/badge/build-passing-2E7D32)
![Lint](https://img.shields.io/badge/lint-oxlint_exit_0-2E7D32)

</div>

---

## Contents

1. [The Problem](#the-problem)
2. [Our Innovation](#our-innovation)
3. [Product Walkthrough](#product-walkthrough)
4. [Architecture](#architecture)
5. [Autonomous Workflow](#autonomous-workflow)
6. [Security and Trust](#security-and-trust)
7. [API Reference](#api-reference)
8. [Technology Stack](#technology-stack)
9. [Installation and Setup](#installation-and-setup)
10. [Testing and Validation](#testing-and-validation)
11. [Limitations](#limitations)
12. [Future Roadmap](#future-roadmap)
13. [Demo](#demo)
14. [Project Structure](#project-structure)
15. [Closing](#closing)

---

## The Problem

After a flood, fire, or storm, a household loses more than property — it loses
the **paper trail of a life**: identity documents, ration cards, bank records,
insurance policies, property papers.

| Challenge | What it looks like on the ground |
|---|---|
| **Lost essential documents** | Aadhaar, ration cards, passbooks, and certificates destroyed or soaked — with no inventory of what is gone |
| **Fragmented recovery** | Different authorities, different forms, different offices — no single view of what has been done and what is left |
| **Missing evidence** | Applications fail because the supporting scan, receipt, or copy was never preserved — or cannot be found later |
| **Unclear next steps** | Households are told "bring the documents" without knowing which documents, in what order, or what depends on what |
| **Invisible approvals** | Verbal instructions, paper slips, and phone calls — with no record of who approved what, and nothing durable to refer back to |

Existing tools digitize forms. They do not **reason about a household's
recovery state**, and they rarely put a human between the AI and a consequential
action.

---

## Our Innovation

| # | Capability | How it works in this repository |
|---|---|---|
| 1 | **Household recovery intelligence** | A single central orchestrator (`recovery_orchestrator.py`) holds one shared mission context — facts, evidence, tasks, approvals, claims — that every module reads. No duplicate records, no conflicting state. |
| 2 | **Provenance-aware household context** | Every remembered fact carries provenance: `USER_STATED`, `AI_INFERRED`, or `EVIDENCE_SUPPORTED`. The backend blocks the AI from self-certifying facts, and `USER_STATED` only counts when the value genuinely appears in what the household said. |
| 3 | **Evidence integrity & document intelligence** | Uploads are private, magic-byte validated, size-capped, and pinned to a SHA-256 digest. Document parsing is **consent-gated**. Extracted claims stay `unverified` until a human confirms or rejects them. |
| 4 | **Autonomous recovery orchestration** | One decision engine (not a swarm of agents) analyzes the mission, detects blocked tasks and missing evidence, and recommends exactly one next action — with reason, supporting facts, evidence references, confidence, and missing information. |
| 5 | **Multilingual voice interaction** | Hindi, English, and Hinglish speech: STT → LLM → TTS over the Sarvam API, with live language switching, secret scanning, and a spoken reply that is never allowed to claim "submitted" or "approved". |
| 6 | **Human approval gates** | Sensitive actions require an approval request and an explicit human decision. Approval is **authorization, not execution** — every response returns `execution: NOT_EXECUTED`. |
| 7 | **Append-only audit history** | Every meaningful step becomes a `mission_events` row: timestamped, source-attributed, redacted, deduplicated, and protected by SQLite triggers that make UPDATE and DELETE impossible. |

---

## Product Walkthrough

Ten modules, one charcoal-and-orange operations console:

### 1. Mission Control
Create and select recovery missions, track coarse mission status, and open the
household context modal. Every downstream module operates on the active mission.

### 2. Command Center
The operational heart — served by `GET /api/missions/{id}/orchestrator`:
- **10-stage mission lifecycle stepper** with progress percentage
- **Next recommended action** — reason, confidence, supporting facts, evidence references
- **Critical missing evidence**, **blocked tasks**, **pending approvals**
- **Verified outcomes** (human-confirmed only) and the **mission event timeline**

### 3. Household Twin
The provenance-aware profile of the household: recorded facts with their
provenance level, answered and open questions, and the evidence-supported view
of what is actually known versus inferred.

### 4. Evidence Vault
Private evidence intake — PDF/JPG/PNG only, 10 MB cap, extension ↔ content-type
matching, magic-byte verification, SHA-256 recorded at rest. Uploads are stored
**without any AI processing**; nothing leaves the machine until consent is given.

### 5. Document Intelligence
Consent-gated submission to Sarvam document parsing, job status and results,
then a **human claim review loop**: each extracted claim can be `CONFIRMED` or
`REJECTED` by a reviewer — revisions require an explicit override plus a written
reason, and every decision lands in `claim_review_audit`.

### 6. AI Recovery Planner
Three complementary planners behind one mission:
- **Rule-based plan** — deterministic, offline, always available
- **AI plan** — generated through Sarvam with conservative, non-committal structure
- **Autonomous plan** — built from recorded conversation memory and evidence gaps

All plans mark official procedures `TO_VERIFY` and keep execution
`NOT_EXECUTED`. Nothing is ever claimed as submitted or guaranteed.

### 7. Approval Center
Request approval for sensitive actions (optionally linked to a recovery task),
review pending requests, approve or reject. Duplicate pending requests are
reused, not duplicated. Completing an approval-required task **without** a
granted approval is rejected with HTTP 409.

### 8. Autonomous Activity
A chronological event feed derived strictly from backend database records —
filterable by category (missions, planning, evidence, document AI, approvals)
and searchable. Zero synthetic logs.

### 9. Recovery Timeline
Sequenced view of mission checkpoints, plan steps, and human approval gates —
so a household can see where it has been and what gate comes next.

### 10. Voice Recovery Operator
Full voice loop for households who cannot type:
- Consent-gated sessions with language selection (hi / en / mixed)
- WebSocket STT relay (`saaras:v4`), LLM turns (`sarvam-105b`), TTS replies (`bulbul:v4-flash`)
- 12 backend tools: read recovery status, recommend next action, list pending tasks,
  explain missing evidence, create tasks, prepare approval requests, record
  confirmed memory, and more
- Browser capture at 16 kHz mono via AudioWorklet, progressive audio playback
- Secret scanning (OTP, password, PIN, CVV, UPI, card-like numbers) and
  forbidden-reply patterns that block any spoken claim of submission or approval

> A **Settings** view provides utility controls (including a custom API base URL).

---

## Architecture

```mermaid
%%{init: {"theme":"base","themeVariables":{"primaryColor":"#26282B","primaryTextColor":"#F5F2ED","primaryBorderColor":"#FF8A32","lineColor":"#FF8A32","secondaryColor":"#303236","tertiaryColor":"#202124","background":"#202124","mainBkg":"#26282B","nodeBorder":"#FF8A32","clusterBkg":"#18191B","clusterBorder":"#45474B","titleColor":"#F5F2ED","edgeLabelBackground":"#202124","fontSize":"14px"}}}%%
flowchart TB
    subgraph FRONTEND["React 19 + Vite + Tailwind — localhost:5173"]
        MODS["10 recovery modules<br/>charcoal + orange operations console"]
        VOICEUI["Voice Recovery Operator UI<br/>AudioWorklet capture / TTS playback"]
    end

    subgraph BACKEND["FastAPI — localhost:8000"]
        ORCH["Recovery Orchestrator<br/>lifecycle / decision engine / priorities"]
        PLANNER["Recovery Planners<br/>rule / AI / autonomous"]
        DOCAI["Document Intelligence<br/>consent gate / claim extraction"]
        APPROVAL["Approval Center<br/>approve or reject = NOT_EXECUTED"]
        MEM["Conversation Intelligence<br/>facts + provenance + questions"]
        VOICESVC["Voice Pipeline<br/>STT to LLM to TTS + tools"]
    end

    subgraph STORE["SQLite — restore.db"]
        CTX[("missions / tasks / plans")]
        EV[("evidence_files + SHA-256")]
        AUD[("mission_events<br/>append-only + redacted")]
        VDB[("voice_sessions / turns")]
    end

    subgraph SARVAM["Sarvam AI — api.sarvam.ai"]
        LLM["LLM sarvam-105b"]
        STT["STT saaras:v4"]
        TTS["TTS bulbul:v4-flash"]
        DOC["Document parsing"]
    end

    MODS --> ORCH
    MODS --> PLANNER
    MODS --> DOCAI
    MODS --> APPROVAL
    MODS --> MEM
    VOICEUI --> VOICESVC

    ORCH --> CTX
    ORCH --> AUD
    PLANNER --> CTX
    MEM --> CTX
    APPROVAL --> CTX
    DOCAI --> EV
    VOICESVC --> VDB

    VOICESVC --> STT
    VOICESVC --> TTS
    VOICESVC --> LLM
    PLANNER --> LLM
    DOCAI --> DOC
```

**Design rules that hold across the system:**

- One mission context (`load_mission_context`) — every component reads the same rows.
- One decision engine (`decide_next_action`) — recommendations are computed centrally, never by parallel agents.
- One audit sink (`mission_events`) — all modules record through `note_event`, with dedupe keys.
- The AI proposes; the database decides; a human authorizes.

### Data model (SQLite)

| Table | Role |
|---|---|
| `missions` | Mission record + 10-stage `lifecycle_stage` |
| `recovery_tasks` | Tasks with `depends_on`, `approval_required`, `order_index` |
| `approval_requests` | Pending/approved/rejected decisions, task-linked |
| `evidence_files` | Evidence metadata + SHA-256 + verification status |
| `document_processing_jobs` | Consent timestamp, job/run IDs, parsed results |
| `extracted_claims` + `claim_review_audit` | Parsed claims and immutable review history |
| `conversation_memory` / `conversation_questions` / `household_facts` | Provenance-tagged household knowledge |
| `recovery_plans` / `ai_recovery_plans` / `autonomous_recovery_plans` | Three planner outputs |
| `voice_sessions` / `voice_turns` | Voice sessions, transcripts, tool calls |
| `mission_events` | Append-only audit log (triggers block UPDATE/DELETE) |

---

## Autonomous Workflow

The complete recovery lifecycle — forward-only, precondition-checked, and never
"completed" just because tasks are done:

```mermaid
%%{init: {"theme":"base","themeVariables":{"primaryColor":"#26282B","primaryTextColor":"#F5F2ED","primaryBorderColor":"#FF8A32","lineColor":"#FF8A32","background":"#202124","mainBkg":"#26282B","nodeBorder":"#FF8A32","fontSize":"13px"}}}%%
flowchart LR
    A["DISASTER_<br/>REPORTED"] --> B["HOUSEHOLD_<br/>ASSESSMENT"]
    B --> C["EVIDENCE_<br/>COLLECTION"]
    C --> D["DOCUMENT_<br/>IDENTIFICATION"]
    D --> E["RECOVERY_<br/>PLANNING"]
    E --> F["TASK_<br/>PREPARATION"]
    F --> G["AWAITING_<br/>APPROVAL"]
    G --> H["AUTHORIZED_<br/>ACTION"]
    H --> I["OUTCOME_<br/>VERIFICATION"]
    I --> J["RECOVERY_<br/>COMPLETED"]

    N1["Human decision required<br/>approval is not execution"] -.- G
    N2["Verified outcomes required<br/>tasks alone are not enough"] -.- J

    classDef gate fill:#303236,stroke:#FF8A32,color:#F5F2ED
    classDef note fill:#202124,stroke:#45474B,color:#B8B8B8
    class G,H gate
    class N1,N2 note
```

**The journey in practice:**

1. **Disaster reported** — a mission is created; `mission_created` is logged.
2. **Household context** — facts are recorded through voice or conversation
   intelligence, each stamped with provenance.
3. **Evidence collection** — documents are uploaded privately with SHA-256;
   `evidence_uploaded` is logged.
4. **AI recovery planning** — rule, AI, and autonomous plans are generated;
   procedures are marked `TO_VERIFY`.
5. **Task prioritization** — the priority engine ranks work: safety first,
   then identity documentation, housing, financial, insurance, government
   assistance — with emergency situations outranking ordinary paperwork.
6. **Human approval when required** — approval-required tasks cannot be
   completed without a granted approval (HTTP 409 otherwise).
7. **Authorized workflow state** — only granted approvals unlock completion;
   the system records `authorized_action_performed`.
8. **Verification and tracking** — outcomes count only when a human confirms
   claims or verifies evidence. `RECOVERY_COMPLETED` is gated on: no pending
   approvals, no blocked tasks, all tasks completed, **and** at least one
   verified outcome.

> **Approval does not equal execution.** Approval authorizes a human to proceed;
> the platform itself never submits applications, contacts authorities, or
> performs external actions. Every approval and claim response returns
> `execution: NOT_EXECUTED`.

---

## Security and Trust

| Control | Mechanism in this repository | Verified by |
|---|---|---|
| **PII redaction** | `redact_text()` applied to event payloads, transcripts, and claim values before storage | `test_event_payload_is_redacted`, `test_aadhaar_number_is_redacted_in_stored_text` |
| **API-key protection** | `SARVAM_API_KEY` lives only in gitignored `backend/.env`; never echoed in responses or logs; endpoints return 503 with a clear message when absent | `test_frontend_contains_no_api_keys_or_secret_patterns`, `test_env_files_are_not_served_over_http` |
| **Evidence SHA-256 integrity** | Digest computed at upload; claims bind `source_sha256`; review audit stores `document_sha256` | provenance check on stored files vs DB |
| **Mission isolation** | Every query and event is scoped by `mission_id` | `MissionIsolationTests` |
| **Append-only audit** | SQLite triggers abort any `UPDATE` or `DELETE` on `mission_events` | `test_event_update_is_blocked_by_trigger`, `test_event_delete_is_blocked_by_trigger` |
| **Duplicate-event prevention** | Partial unique index on `(mission_id, event_type, dedupe_key)` + idempotent approval requests | `test_duplicate_events_are_deduped`, approval-duplicate tests |
| **Consent-gated document processing** | `POST /api/evidence/{id}/process` refuses with 403 unless `consent: true` | `test_requires_explicit_consent` |
| **No fabricated outcomes** | Decision engine reads only existing rows; completion gate demands verified outcomes | `test_decision_never_fabricates_facts`, `test_completed_tasks_alone_never_complete_recovery` |
| **No automatic identity verification** | Parsed text stays `unverified`; claims require human `CONFIRMED` / `REJECTED` | claim verification suite |
| **No raw audio at rest** | Audio is relayed in memory only; nothing is written to disk or DB | `test_no_table_stores_raw_audio` |
| **Approval ≠ execution** | Every approval/claim response reports `execution: NOT_EXECUTED` | `test_approving_an_approval_still_reports_not_executed` |
| **Voice reply safety** | Forbidden-reply patterns block spoken claims of submission, approval, guarantees, or document authenticity | `test_sensitive_reply_constant_is_not_a_pass_through` + voice suite |

---

## API Reference

Base URL: `http://127.0.0.1:8000` — interactive docs at [`/docs`](http://127.0.0.1:8000/docs).

| Area | Method & Path | Purpose |
|---|---|---|
| Root | `GET /` · `GET /health` | Service info / health check |
| Missions | `POST /api/missions` · `GET /api/missions` · `GET /api/missions/{id}` | Create, list, read missions |
| | `PATCH /api/missions/{id}/status` | Update coarse mission status |
| Lifecycle | `GET /api/missions/{id}/lifecycle` | Stage list, history, allowed next |
| | `POST /api/missions/{id}/lifecycle` | Forward-only stage transition (gated) |
| Orchestration | `GET /api/missions/{id}/orchestrator` | Full command-center payload |
| | `GET /api/missions/{id}/next-action` | Central decision: action, reason, confidence |
| | `GET /api/missions/{id}/task-priorities` | Ranked tasks with blocked/emergency flags |
| | `GET /api/missions/{id}/events` | Append-only audit trail |
| Planning | `POST/GET /api/missions/{id}/plan` | Rule-based recovery plan |
| | `POST/GET /api/missions/{id}/ai-plan` | Sarvam AI recovery plan |
| | `POST/GET /api/missions/{id}/autonomous-plan` | Conversation-memory autonomous plan |
| Tasks | `GET /api/missions/{id}/recovery-tasks` | Task list with dependencies |
| | `PATCH /api/missions/{id}/tasks/{task_id}` | Status update (409 without required approval) |
| Approvals | `POST/GET /api/missions/{id}/approvals` | Request / list approvals (duplicate-safe) |
| | `POST /api/missions/{id}/approvals/{id}/decision` | Approve or reject → `NOT_EXECUTED` |
| Evidence | `POST/GET /api/missions/{id}/evidence` | Upload / list evidence |
| | `POST/GET /api/evidence/{id}/process` | Consent-gated Sarvam submission / status |
| | `GET /api/evidence/{id}/results` | Parsed results (stores completion event) |
| Claims | `GET /api/evidence/{id}/claims` | Extracted claims bundle |
| | `POST /api/evidence/{id}/claims/{id}/review` | Human CONFIRMED / REJECTED decision |
| Conversation | `GET /api/missions/{id}/conversation-intelligence` | Memory, questions, gaps, approvals |
| Voice | `POST /api/voice/sessions` · `GET .../sessions/{id}` · `POST .../end` | Session lifecycle (consent + language) |
| | `POST .../sessions/{id}/turns` | NDJSON turn stream (LLM + tools) |
| | `POST .../turns/{turn_id}/confirm` | Confirm staged household facts |
| | `GET .../sessions/{id}/turns` | Turn history |
| | `WS .../sessions/{id}/stt` | Real-time speech-to-text relay |

---

## Technology Stack

| Layer | Technologies actually used in this repository |
|---|---|
| **Frontend** | React 19.3, TypeScript 7.1, Vite 8.4, Tailwind CSS 4.3, lucide-react, recharts, Vitest 5.1 + Testing Library + jsdom, oxlint |
| **Backend** | Python 3.14, FastAPI 0.168, Pydantic, Uvicorn, python-multipart, httpx |
| **Database** | SQLite via stdlib `sqlite3` — zero external database server |
| **AI platform** | Sarvam AI: `sarvam-105b` (LLM), `saaras:v4` (STT), `bulbul:v4-flash` (TTS), Sarvam document parsing |
| **Voice transport** | WebSocket STT relay, NDJSON turn streaming, AudioWorklet capture (16 kHz mono) |
| **Testing** | `unittest` (stdlib) for backend, Vitest for frontend |

### Sarvam AI Products Used

| Product / Model | Purpose in RE:STORE |
|---|---|
| Sarvam LLM (`sarvam-105b`) | AI-assisted recovery planning and conversation intelligence |
| Saaras (`saaras:v4`) | Speech-to-text for the Voice Recovery Operator |
| Bulbul (`bulbul:v4-flash`) | Text-to-speech responses |
| Sarvam Document AI (powered by Sarvam Vision) | Parses uploaded documents into structured JSON |

Document processing uses Sarvam's asynchronous Parse workflow: submit a document, retrieve its processing status, and fetch the results.

---

## Installation and Setup

**Prerequisites:** Python 3.10+ (verified on 3.14.3), Node.js 18+ (verified on
24.15.0), Windows PowerShell for the commands below.

All commands run from the repository root unless noted.

### 1. Backend

```powershell
# Create and populate the virtual environment
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 2. Environment configuration

```powershell
Copy-Item backend\.env.example backend\.env
notepad backend\.env
```

Set your key in `backend\.env` — never commit it (`\.gitignore` already excludes `.env`):

```dotenv
SARVAM_API_KEY=your_key_here
SARVAM_BASE_URL=https://api.sarvam.ai
DATABASE_URL=sqlite:///./restore.db
APP_ENV=development
```

> Core flows (missions, evidence, lifecycle, approvals, audit) run **without**
> a key. The AI plan, document processing, and voice features return a clear
> `503` until `SARVAM_API_KEY` is configured.

### 3. Frontend

```powershell
cd frontend
npm install
cd ..
```

### 4. Run the application

```powershell
# Terminal 1 — API server (from the repository root)
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload
```

```powershell
# Terminal 2 — UI dev server (from frontend/)
cd frontend
npm run dev
```

Then open **http://localhost:5173**. The Vite dev server proxies `/api` and
`/health` to `http://127.0.0.1:8000`; CORS also allows `localhost:5173` and
`localhost:4173` for direct access.

---

## Testing and Validation

Results verified on **2026-12-28** on this repository:

| Suite | Command | Result |
|---|---|---|
| **Backend (174 tests)** | `.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -t .` | ✅ **OK** — 174 tests, 0 failures |
| **Frontend (30 tests)** | `cd frontend; npm test` | ✅ **30 passed** (4 test files) |
| **Lint** | `cd frontend; npm run lint` | ✅ **exit 0** — warnings only, no errors |
| **Production build** | `cd frontend; npm run build` | ✅ **passing** (`tsc -b && vite build`) |

**Backend coverage includes:** mission lifecycle transitions, central
orchestration, duplicate-event prevention, task dependencies, recovery
prioritization, approval enforcement, audit integrity (append-only triggers),
evidence provenance, voice integration, mission isolation, conversation
intelligence, claim verification, security controls, and the Aadhaar flood
scenario.

**Live API tests:** 16 tests in `test_live_sarvam_validation.py` exercise the
real Sarvam STT/LLM/TTS pipeline (Hindi, English, Hinglish). They pass with
`SARVAM_API_KEY` configured and **skip automatically** when it is absent.

**Known warnings (non-blocking):**
- Frontend bundle: `index.js` is ~901 kB (≈248 kB gzip), triggering Vite's
  ">500 kB chunk" advisory — code-splitting is on the roadmap.
- oxlint reports existing warnings in `useVoiceSession.ts`, `RestoreContext.tsx`,
  `HouseholdInfoModal.tsx`, and a few views (`set-state-in-effect`,
  `react(refs)`, `only-export-components`) — none are errors.

**Live integration pass:** a manual HTTP exercise of the running server
verified 33/33 checks — lifecycle gating, event dedupe, audit immutability,
mission isolation, evidence provenance, and approval preconditions.

---

## Limitations

Honest constraints of the current prototype:

1. **Single-user local SQLite.** No authentication, no multi-user roles. The
   approval reviewer identity is the local session reviewer — fine for a demo,
   not for production accountability.
2. **Nothing is ever externally submitted.** There are no integrations with
   government, bank, or insurance systems. Approval authorizes a human to act
   in the real world; the platform stops at `NOT_EXECUTED`.
3. **No automatic identity or document verification.** Parsed text is marked
   `unverified`; authenticity claims are refused by design and only a human
   reviewer can confirm a claim.
4. **Browser voice testing is partly manual.** Automated suites cover the voice
   pipeline with mocked LLM turns plus real live-API STT/LLM/TTS tests, but the
   browser microphone/speaker conversation remains a manual checklist — it
   cannot be automated in CI.
5. **Forward-only lifecycle.** Stages advance but never roll back; there is no
   "undo" for a recorded transition (the audit trail preserves every step).
6. **Bundle size warning.** The single-chunk build exceeds Vite's 500 kB advisory.
7. **Lint warnings remain** in a handful of existing components (see above).
8. **Sarvam key required** for AI plan generation, document processing, and
   voice; without it those features degrade to explicit 503 responses.
9. **No license file yet** — licensing must be decided before public release.

---

## Future Roadmap

Realistic steps toward production readiness:

- **CI pipeline** — GitHub Actions running the 174 + 30 test suites, lint, and
  build on every push
- **Authentication & roles** — real reviewer identities, role-based approval
  authority, per-household access control
- **Audit hardening** — encrypted storage, signed audit exports, tamper-evident
  hashing across event chains
- **Performance** — route-level code splitting to clear the bundle advisory
- **Offline-first capture** — queue voice turns and evidence uploads for
  low-connectivity disaster zones
- **Submission adapters** — behind explicit human approval only, never
  automatic: connectors that prepare (not send) real applications
- **Expanded multilingual coverage** — more Indian languages in voice and UI
- **Demo assets** — screenshots, GIF walkthroughs, and a recorded voice demo
- **Open-source release** — LICENSE, CONTRIBUTING, and security policy

---

## Demo

No screenshots are baked into this repository yet — run it live instead.

**Quick tour (≈5 minutes):**

1. **Start** the backend and frontend ([Installation and Setup](#installation-and-setup)).
2. **Mission Control → New Mission** — create a mission such as
   *"Flood — documents lost"*.
3. **Evidence Vault** — upload the included [`sample-evidence.pdf`](sample-evidence.pdf)
   (drag & drop). Watch the SHA-256 digest and `unverified` status appear —
   and note that no AI processing happened.
4. **AI Recovery Planner** — generate the rule-based plan instantly; add the
   AI and autonomous plans if your Sarvam key is configured.
5. **Command Center** — observe the lifecycle stepper advance, the single
   next recommended action with its reason and confidence, missing evidence,
   and the mission event timeline growing with every step.
6. **Approval Center** — request an approval, then approve it. The response
   says `execution: NOT_EXECUTED`: authorization recorded, nothing executed.
7. **Voice Recovery Operator** — open the module, allow the microphone, and
   speak in Hindi, English, or Hinglish: *"mission ki sthiti batao"* or
   *"agla kya karna hoga"*. The operator answers from the real mission state.

**Voice testing checklist:** backend running, frontend running,
`SARVAM_API_KEY` set, microphone permitted in the browser — the spoken
conversation itself is a manual step (browser audio cannot be automated).

---

## Project Structure

```
RE-STORE/
├── backend/
│   ├── .env.example            # environment template (no secrets)
│   ├── requirements.txt
│   ├── restore.db              # SQLite database (local)
│   ├── app/
│   │   ├── main.py             # FastAPI app: missions, evidence, approvals, plans
│   │   ├── api/
│   │   │   ├── orchestrator_router.py   # lifecycle, events, decisions, priorities
│   │   │   └── voice_router.py          # voice sessions, turns, STT websocket
│   │   ├── core/database.py    # schema, migrations, append-only triggers
│   │   └── services/
│   │       ├── recovery_orchestrator.py # central orchestrator (lifecycle + decision engine)
│   │       ├── voice_service.py         # voice pipeline, tools, redaction, safety patterns
│   │       ├── conversation_memory.py   # provenance-aware facts & questions
│   │       ├── autonomous_recovery_planner.py
│   │       ├── recovery_planner.py      # rule-based planner
│   │       ├── sarvam_client.py         # Sarvam LLM integration (key from .env)
│   │       ├── document_ai.py           # consent-gated document parsing
│   │       └── claim_verification.py    # human claim review workflow
│   └── tests/                   # 174 tests (unit, integration, live API)
├── frontend/
│   └── src/
│       ├── views/               # the 10 modules + Settings
│       ├── voice/               # AudioWorklet engine, session hook, panels
│       ├── components/          # layout, modals, primitives
│       ├── context/RestoreContext.tsx
│       └── lib/api.ts           # typed API client
├── docs/banner.svg              # project banner
├── storage/evidence/            # evidence files stored on disk (private)
└── sample-evidence.pdf          # ready-to-upload demo document
```

---

## Closing

> Disaster recovery is not a form to fill — it is a **chain of evidence**.
> RE:STORE keeps that chain intact: every fact knows where it came from,
> every document knows its fingerprint, every action waits for a human,
> and every step leaves an audit trail that cannot be rewritten.
>
> Recovery should be **evidence-aware** — so nothing important is lost twice.
> **Transparent** — so a household can always see what is known, what is
> missing, and what happens next. And **human-controlled** — because the
> decisions that shape a life should never be made on the household's behalf
> by a machine alone.
>
> **Recover. Rebuild. Restore.**

---

<div align="center">

<img src="frontend/public/favicon.svg" alt="RE:STORE mark" width="40" height="40"/>

**RE:STORE** — Autonomous Household Recovery Intelligence

*Prototype for demonstration and evaluation. Not a government service.
No application is ever submitted on your behalf.*

</div>
