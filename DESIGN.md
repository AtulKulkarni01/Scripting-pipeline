# Class Script Authoring Pipeline — Design

Converts a structured instructor brief into a teaching-ready class script, with a
human instructor reviewing, editing, and signing off on the result.

**Stack:** Python + FastAPI backend · React (Vite) frontend · PostgreSQL (via Docker
Compose) · OpenAI API (`gpt-4.1` generation, `gpt-4.1-mini` segment scoring,
`gpt-4.1` script judging). No orchestration frameworks — the pipeline is a plan
call, N concurrent segment calls, and one gate pass; plain `asyncio` expresses
this in fewer lines than a framework's config would, and keeps prompts directly
editable.

**Guiding principle:** keep the app minimal; spend the complexity budget on what
is graded hardest — generation quality and the eval benchmark. Every tunable
constant lives in `backend/app/config.py`, named and documented; the pedagogical
constants are calibrated against a corpus of 1,237 real Scaler cue-card scripts
(`cue_card_data.xlsx` — median teaching card ≈ 5 min, quiz cards ≈ 60s MCQs).

---

## 1. Data model

Everything hangs off four entities. The key design choice is that script content
is made of **typed blocks** — that's what makes the brief's constraints
*measurable* instead of aspirational, and what makes segments independently
regenerable.

```
Brief
  id
  topic: str                          # "Indexing in PostgreSQL"
  agenda: list[str]                   # ordered
  audience_split: {beginner: int, advanced: int}   # sums to 100
  duration_minutes: int
  content_code_ratio: {content: int, code: int}    # sums to 100
  topics_covered: list[str] = []      # optional; assumed knowledge

Script
  id, brief_id, version
  status: draft | in_review | approved
  quality_report                      # the gate's ledger (see Stage 3)
  segments: list[Segment]             # opening + one per agenda item + closing

Segment
  id, kind: opening | agenda_item | closing
  agenda_item: str | null
  time_minutes: int
  rationale: str                      # why this depth / this example — shown to reviewer
  status: generated | edited | approved | regen_requested
  blocks: list[Block]
  candidates: list[Candidate]         # losing best-of-N drafts, swappable by reviewer
  annotations: list                   # gate findings escalated to the human

Block                                 # atomic unit of script content
  type: narration | code_walkthrough | checkpoint | transition
  content: str                        # markdown (code fences for code)
  est_minutes: float                  # DELIVERY time, not reading time
  choices: list[str] | null           # checkpoints: MCQ options, correct = "[x] " prefix
  verification: {status, notes} | null  # code blocks: gate VERIFY outcome
```

What falls out of this structure for free:

- **Content/code ratio** = sum of `code_walkthrough` block minutes vs `narration` minutes → checkable.
- **Checkpoints** are a block type (Scaler-style ~1-min MCQs) → countable, placeable.
- **Timing** lives on segments and blocks → summable against the duration.
- **Partial regeneration** = replace one Segment's blocks, everything else untouched.
- **Edit capture** = store before/after on every edit (see §4).

The **session plan** (Stage 1 output, persisted with the script — regeneration
needs it later) allocates per segment: `time_minutes`, **`code_minutes`** (a
number, not a bool — the global code ratio only lands when the plan divides it
numerically), `checkpoint_count`, a one-line `goal`, and `callbacks` into
`topics_covered`.

## 2. Generation pipeline

```
Brief ──► 1. Validate & Plan ──► 2. Generate (best-of-N) ──► 3. Quality Gate ──► Draft
              (code + 1 call)       (K candidates/segment,       (the core —
                                     scored, winner ships)        see below)
```

### Stage 1 — Validate & Plan

**Code-level validation** (no LLM): splits sum to 100, duration within 15–240
min, agenda non-empty, no agenda item duplicated in `topics_covered`.

**Feasibility check** — the "inconsistent inputs" requirement. Heuristics
(corpus-calibrated): teachable minutes per agenda item below 6 → "agenda too
dense" warning; above 25 → "consider splitting". Warnings are returned to the
instructor **before generation** with suggested resolutions (trim agenda /
extend duration / proceed anyway). Surface, don't silently fix.

**Planning call** (1 LLM call, small output): produces the session plan —
time budget per segment, **numeric live-code minutes per segment** summing to
the brief's code share, checkpoint placement, the narrative arc, and explicit
callbacks. The model chooses *where* code and checkpoints teach best; two
deterministic rebalancers (`_rebalance_time`, `_rebalance_code`) then scale its
numbers so the totals land **exactly** — arithmetic enforces what prompting
only encourages. This is how global properties ("60/40 across 90 minutes")
survive segments being generated independently.

### Stage 2 — Generate segments (best-of-N)

Per segment, **K candidates are generated concurrently** (K=3 for the opening
and code-carrying segments, K=2 otherwise) and scored by the **shared scorer**
(`evals/scorer.py` — one definition of "good", used by generation, the gate, and
the benchmark alike):

1. **Deterministic filters first (disqualifying):** block minutes ≈ time budget,
   code minutes ≈ the plan's `code_minutes` quota, checkpoint count and MCQ
   well-formedness. A candidate that fails arithmetic never reaches the judge.
2. **LLM judge (ranking):** anchored 1–5 rubric (level_fit, teaching, tone,
   pacing) with a forced flaw-hunt before scoring.

The winner ships; **losers are kept as `candidates`** so the reviewer can swap
one in without regenerating. Each segment prompt receives the brief, the whole
plan, its own budgets, the previous segment's goal (for transitions), an
explicit **audience-calibration block** (what to define/assume/skip at ≥60%
beginner vs ≥60% advanced vs 50/50), and **corpus exemplars** — high-rated
cards from real Scaler scripts on related modules, as format and register
anchors. Checkpoints are generated in Scaler's real quiz-card format: MCQ,
wrong options encoding real misconceptions, ~1 minute.

### Stage 3 — the Quality Gate (the core of the pipeline)

One pass, ordered so cheap facts come first and model judgment last:

```
CHECK      Tier-1 deterministic checks                    (free)
VERIFY     LLM code review with auto-fix                  (1 call)
CRITIQUE   one whole-script read, facts injected          (1 call)
REVISE     major defects → targeted regen, monotonic
RE-VERIFY  re-run checks + code verify if anything changed
REPORT     structured ledger + verdict, shown in the UI
```

- **CHECK** runs the same deterministic checks as the benchmark's Tier 1 —
  the critic receives the results as known facts and never spends attention on
  what arithmetic already proved.
- **VERIFY** reviews all code blocks *as one cumulative session, in teaching
  order* (later blocks may use tables/variables from earlier ones, never the
  reverse): syntax, undefined references, bugs, and narration claims that don't
  match what the code would do. Confident fixes are applied in place; uncertain
  ones are flagged for the reviewer. Each code block carries its verification
  status into the UI.
- **CRITIQUE** reads the assembled script against the brief: level match,
  concept ordering, flow, re-teaching, tone, pacing. Defenses against the
  overzealous-critic failure mode: every defect must **quote the offending
  text** (no quote in the draft → defect discarded), carry a severity (`minor`
  → annotation only, never a regen), and may be marked `plan_level` (zero-sum
  time issues no segment regen can fix → escalated to the human, never
  auto-repaired).
- **REVISE** regenerates majors under the **monotonic guard**: the revised
  draft competes against the incumbent under the shared scorer and replaces it
  only by scoring strictly higher — *the gate can never make the script worse.*
  Same code path as instructor-triggered regeneration.
- **REPORT** records every defect and what happened to it (`revised` /
  `kept_incumbent` / `annotated` / `escalated`) plus a verdict (`clean` /
  `revised` / `needs_attention`). Unresolved findings become **pinned reviewer
  annotations** on their segments — the machine escalates what it couldn't fix,
  to the human, with evidence. The draft always ships to review carrying its
  ledger.

### Partial regeneration (instructor-triggered)

Re-runs Stage 2 for a single segment — plan and neighbors held fixed, the
instructor's feedback injected, the current version competing as incumbent
under the monotonic guard.

**Feedback memory (script-scoped).** Every regeneration prompt includes *all*
feedback given on this script so far ("apply every item relevant to this
segment"). An instructor who says "too formal" once on segment 3 never repeats
it — any later regeneration picks it up. No ML: it's a query over the `edits`
table pasted into the prompt.

**Regeneration scope.** Default: only the segment the instructor pointed at.
For genuinely global feedback, an explicit opt-in regenerates this segment +
all other **unapproved, unedited** segments. Approved segments are immutable;
manually-edited segments are skipped (the instructor's words outrank the
model). The human chooses the blast radius.

## 3. Backend API (FastAPI)

```
POST  /briefs                                  → validate; returns brief + warnings
POST  /briefs/{id}/generate                    → run pipeline; returns script
GET   /scripts/{id}                            → fetch script (segments, candidates,
                                                 annotations, quality report)
POST  /scripts/{id}/segments/{sid}/regenerate  → body: {feedback, scope}
PATCH /scripts/{id}/segments/{sid}             → save instructor's manual edit
POST  /scripts/{id}/segments/{sid}/approve     → per-segment approval
POST  /scripts/{id}/approve                    → final sign-off (all segments approved)
GET   /scripts/{id}/export                     → approved script as markdown
```

The state machine lives server-side (409s, not React): approved segments are
immutable, sign-off requires every segment approved, export requires sign-off.
Storage: PostgreSQL via `docker compose up -d db`; SQLAlchemy; segments are
rows (the unit of status/mutation), blocks are JSONB inside them (never touched
individually); `edits` is an append-only table.

## 4. Human-in-the-loop (first-class, not bolted on)

- **Reviewable draft**: each segment shows its time budget, a collapsible
  *rationale*, the gate's **annotations** (issue + quoted evidence +
  suggestion), and per-code-block verification badges.
- **Per-segment actions**: Edit (inline) · Regenerate (feedback + scope choice)
  · Approve · **swap in a best-of-N alternative** (the losing candidates, with
  their scores).
- **Sign-off**: enabled only when every segment is approved; snapshots the
  final version.
- **Edit capture**: every manual edit and regeneration stores
  `(segment_id, before, after, feedback_text, timestamp)`. The edit trail is
  the most valuable signal the system produces — captured for future few-shot
  examples, judge calibration data, eventual fine-tuning. We capture the
  signal; we don't build the flywheel.

Nothing is "done" until a human approves it; only approved scripts export.

## 5. Frontend (React, two views)

1. **Brief form** — the six fields, sliders for the two splits, inline warnings
   with "fix or proceed".
2. **Script review** — segment cards (`SegmentCard.jsx`): block-typed rendering
   (code highlighted, MCQ checkpoints distinct), time badges, rationale,
   annotations, candidate swap, Edit / Regenerate / Approve, global Sign off +
   export, and the gate verdict as a badge.

Vite + React + fetch. No router, no state library.

## 6. Evaluation benchmark

Runnable end-to-end: `python -m backend.evals.run samples/brief_1....json
[--adaptivity-pair samples/brief_2....json]`. Emits JSON + readable reports to
`eval_reports/` so quality can be diffed across prompt or model changes. The
fixed measuring stick — briefs, checks, rubric, gate thresholds — is the
benchmark; the harness code that runs it can change freely.

### Tier 1 — Deterministic / structural (pure code, no LLM)

| Check | Assertion |
|---|---|
| Coverage | every agenda item has exactly one segment |
| Structure | opening and closing exist |
| Timing | segment minutes sum to duration ± 10% |
| Ratio | code-block minutes within ± 10pp of brief |
| Checkpoints | ≥ 1 per 20 min |
| Transitions | every segment but the closing ends with one |
| No re-teaching | no `topics_covered` item taught as a segment |

Shared with the pipeline: these same checks are the gate's CHECK step, and the
segment-level variants are best-of-N disqualifiers. One definition of correct,
three consumers.

### Tier 2 — LLM-as-judge, with reliability guards

Anchored 1–5 rubric: coverage, level_fit, flow, tone, accuracy, pacing. The
judge must run a **flaw-hunt before scoring** (a 5 requires the hunt to come up
empty; `biggest_weakness` must cite a specific segment). Guards:

- judge sees only brief + script;
- **calibration probe**: a deliberately damaged copy (segment order scrambled,
  checkpoints stripped) — the judge must prefer the intact script in a blind
  pairwise comparison, or the run is flagged `reliable: false` in the report;
- pairwise comparisons always run **in both orders** (position-bias control;
  contradiction = tie);
- judge model choice is documented in config: the mini model failed the probe
  at full-script length, so script-level judging uses the strong model, and
  the probe result ships with every report to catch self-preference.

### Tier 2b — Adaptivity (the assignment's explicit test)

Generate the same topic at 80/20 and 20/80 beginner/advanced; a blind pairwise
judge must identify the beginner script from evidence (assumed knowledge, code
sophistication, foundation laid) in both orders.

### Tier 3 — Golden set (from the corpus)

Real high-rated (≥4.9) Scaler scripts on comparable topics, extracted by
`backend/corpus/`. Blind pairwise "which was written by a human?" against
generated output. The corpus also supplies generation exemplars — the same data
grounds the pipeline and benchmarks it.

### Go/no-go gate

```
READY for instructor review ⇔
    all Tier-1 checks pass
AND judge is reliable (calibration probe passed)
AND judge mean ≥ 4.0 AND no dimension < 3.0
```

Computed per run, shipped in the report, shown as a badge — "good enough to
send to an instructor" is a computed property, not a feeling.

## 7. Repo layout

```
backend/
  app/                # FastAPI: routes, schemas, models, config (all constants), db
  pipeline/           # plan.py, generate.py, verify.py, gate.py, run.py, prompts/
  corpus/             # cue-card xlsx parser → exemplars.json, golden.json (anonymized)
  evals/              # deterministic.py, scorer.py, judge.py, adaptivity.py,
                      #   golden.py, run.py  (the benchmark)
  tests/              # e2e smoke test
frontend/             # Vite + React: BriefForm, ScriptReview, SegmentCard
samples/              # 3 briefs + generated scripts + eval reports
docker-compose.yml    # postgres service
```

Sample briefs: (1) PostgreSQL indexing, 90 min, 80/20 beginner, 60/40
content/code; (2) same brief at 20/80 — the adaptivity pair; (3) caching, 60
min, 80/20 content/code, with `topics_covered` set (callbacks + short format).

## 8. Differentiation from a ChatGPT tab (the short version)

Held to the test *"could a skilled person get this in a ChatGPT tab in 10
minutes?"*:

- **SELECT** — every segment is the scored winner of K candidates; losers are
  offered to the reviewer. Chat has no scoring function.
- **VERIFY** — code blocks reviewed as a cumulative session, fixed or flagged,
  with status badges. Chat never checks its own code claims.
- **GATE** — a critique pass with evidence rules and a monotonic guard, whose
  leftovers become reviewer annotations. Chat's second draft can be worse than
  its first; this system provably cannot ship one.
- **GROUND** — generation anchored in 1,237 real Scaler scripts (format,
  register, quiz style). Chat has no owned corpus.
- **MEASURE / LEARN** — a regression benchmark with a go/no-go gate, and every
  instructor edit captured as owned data. Chat's quality is anecdotal and its
  edit signal evaporates.

## 9. Explicitly out of scope

- Auth, multi-user, deployment — single-instructor local app.
- Streaming generation — a progress indicator covers a ~1-min pipeline.
- Sandboxed code *execution* (Docker scratch DB) — VERIFY is an LLM review
  today; execution is the natural upgrade and the schema already carries the
  verification field.
- Plan-level auto-repair — plan defects escalate to the human (OPEN-QUESTIONS §2).
- Fine-tuning on captured edits — signal stored, flywheel described, not built.
- Orchestration frameworks — three stages don't need a graph library.
