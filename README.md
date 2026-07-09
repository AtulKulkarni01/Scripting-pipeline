# Class Script Authoring Pipeline

Turns a short instructor brief into a teaching-ready class script that a human
instructor reviews, edits, and signs off — with generation quality that is
**selected, verified, and measured**, not hoped for.

## How to run

Prereqs: Python 3.11+, Node 18+, Docker.

```bash
# 1. Database
docker compose up -d db

# 2. Backend  (put OPENAI_API_KEY=sk-... in .env first)
pip install -r requirements.txt
uvicorn backend.app.main:app --port 8000

# 3. Frontend
cd frontend && npm install && npm run dev     # -> http://localhost:5173

# 4. (once, optional but recommended) corpus-derived few-shot + golden data
python -m backend.corpus.parse

# Eval harness
python -m backend.evals.run samples/brief_1_postgres_beginner.json \
    --adaptivity-pair samples/brief_2_postgres_advanced.json

# E2E scenario tests (API must be running)
python -m backend.tests.e2e          # full, incl. real generation
python -m backend.tests.e2e --fast   # validation/warning scenarios only
```

## What it does

```
Brief ──► 1. Validate & Plan ──► 2. Generate (best-of-N) ──► 3. Quality Gate ──► Review UI
           warnings back to      K candidates/segment,        CHECK → VERIFY →     approve/edit/
           the instructor        scored, winner ships          CRITIQUE → REVISE →  regenerate per
           before any spend      (losers kept as alternatives) RE-VERIFY → REPORT   segment, sign off
```

1. **Validate & Plan** — feasibility warnings (e.g. 10 agenda items in 30 min)
   go back to the instructor *before* generating; then one planning call divides
   time/code/checkpoint budgets so global constraints land by construction.
2. **Generate** — each segment is written as K concurrent candidates (K=3 for
   opening/code segments), filtered by deterministic checks, ranked by an LLM
   judge; the winner ships and losers stay visible in the UI as alternatives.
3. **Quality Gate** — deterministic structural checks; an LLM code reviewer that
   verifies every code block in cumulative order and **fixes bugs it finds**;
   an evidence-quoting critique (defects must quote the draft); targeted
   revision under a **monotonic guard** (a revision must out-score the incumbent
   or it's discarded); unresolved items become pinned reviewer annotations.
4. **Human-in-the-loop** — per-segment approve / edit / regenerate (with
   feedback + blast-radius choice), feedback memory across the session,
   approved segments immutable, sign-off gated on full approval, export only
   after sign-off. All enforced server-side with 409s.

## How is this different from just using ChatGPT?

We held every feature to one test: *could a skilled person get this outcome in a
ChatGPT tab in 10 minutes?* What ships is what fails that test:

| | Capability | Why a chat tab can't |
|---|---|---|
| **SELECT** | Every draft segment beat K−1 scored alternatives; the losers are inspectable in the UI | No scoring function |
| **VERIFY** | Every code block reviewed in cumulative execution order; bugs auto-fixed and badged | No dedicated verification pass with structured authority |
| **GROUND** | Prompts anchored with excerpts from 1,237 real, high-rated Scaler scripts; constants (segment length, quiz cadence) calibrated on the same corpus | No access to the corpus |
| **MEASURE** | A runnable eval harness + go/no-go gate; every prompt/model change is a measurable diff | Quality is anecdotal |
| **LEARN** | Every instructor edit/rejection stored as structured before/after signal | Signal evaporates in chat logs |

## Evaluation harness

- **Tier 1 — deterministic** (no LLM): agenda coverage, timing sum (±10%),
  content/code ratio (±10pp), checkpoint cadence, transitions, no re-teaching.
- **Tier 2 — LLM-as-judge**: anchored 1–5 rubric (coverage, level-fit, flow,
  tone, accuracy, pacing). Reliability guards: pairwise comparisons run in
  both orders (position bias), and a calibration probe — a deliberately damaged
  copy of the script must score lower, or the judge run is flagged.
- **Tier 2b — adaptivity**: the same brief generated at 80/20 and 20/80
  beginner/advanced; a blind judge must identify the beginner version, and the
  report includes a structured diff (vocabulary, assumed knowledge, code depth,
  pacing).
- **Tier 3 — golden set**: blind pairwise "which was written by a human?"
  against real scripts rated ≥ 4.9 from the corpus.
- **Go/no-go gate**: Tier 1 all-pass AND judge reliable AND mean ≥ 4.0 AND no
  dimension < 3.0 → "ready for instructor review".

The segment scorer is one module with three consumers — best-of-N selection,
the gate's monotonic guard, and the harness — so "what good means" is defined
exactly once.

## The corpus

`cue_card_data.xlsx` (not committed — contains instructor names/emails) holds
1,237 real Scaler class scripts with ratings. `python -m backend.corpus.parse`
derives two anonymized files: few-shot exemplar cards (high-rated teaching
cards per module) and the golden set. It also calibrated the pedagogy
constants in `config.py`: median teaching card ≈ 5 min, quiz checkpoints ≈ 60s
MCQs, ~12 cards per script.

## Stack & choices

- **FastAPI + Postgres (Docker) + React (Vite) + OpenAI** (`gpt-4.1` generation,
  `gpt-4.1-mini` judging — different models partially decorrelate judging from
  generation).
- **No orchestration framework**: the pipeline is one plan call, N concurrent
  segment calls, and one gate pass — plain `asyncio` expresses it in fewer
  lines than a framework's config would, and keeps every prompt directly
  editable.
- **Row-vs-JSONB rule**: segments are DB rows (approved/edited/regenerated
  independently); blocks are JSONB inside their segment (always handled as a
  unit). Domain vocabulary lives in `backend/app/enums.py`.
- **State machine on the server**: immutability and sign-off rules return 409s
  from the API, so the HITL guarantees hold even against curl.

## Repo layout

```
backend/
  app/        config, enums, models (SQLAlchemy), schemas (Pydantic), routes, main
  pipeline/   validate, plan, generate (best-of-N), verify, gate, run, prompts/
  evals/      deterministic, scorer (shared), judge, adaptivity, golden, run
  corpus/     parse (xlsx -> anonymized exemplars + golden set), exemplars
  tests/      e2e scenario suite
frontend/     Vite + React: brief form, script review (badges, alternatives, annotations)
samples/      3 briefs (incl. the 80/20 vs 20/80 adaptivity pair) + generated outputs
```

## Known limitations (deliberate)

- Revising one segment can stale its neighbour's transition; the revision
  prompt preserves the transition contract and the human reviews flow anyway.
- Plan-level defects (time rebalancing) are escalated to the reviewer, not
  auto-repaired.
- Single-instructor local app: no auth, no deployment config, no streaming.
- Captured edit signal is stored but not yet fed back into generation
  (the flywheel is designed, not built).
