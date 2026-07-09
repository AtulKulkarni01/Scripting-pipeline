# Open Questions / Decisions to Revisit

Running log of design points questioned during review. Each entry records the
question, the current decision, and what would make us revisit it.

---

## 1. Feasibility thresholds — who sets `minutes_per_item` bounds?

**Question:** Should the instructor be able to define the dense/sparse agenda
thresholds (`MIN_MINUTES_PER_ITEM = 6`, `MAX_MINUTES_PER_ITEM = 25`) themselves?

**Current decision:** Configurable at the **config level** (named constants /
env), **not** exposed on the brief form.

**Reasoning:**
- The threshold is a property of the validator (a pedagogical claim), not of the
  class. Instructor preferences are already expressed via agenda/duration/ratio.
- The warning is advisory — "proceed anyway" is always available, so a threshold
  knob would be a second control for the same decision.
- A movable safety rail isn't a rail; keeps the check meaningful.
- Scope discipline: don't grow the 6-field input contract.

**Revisit if:**
- Instructors constantly override the density warning → threshold is
  miscalibrated; retune the config value (not the UI).
- The human baseline script (requested, pending) implies a very different
  minutes-per-item norm → recalibrate constants against it.

**Constants — now calibrated against the cue-card corpus (2026-07-09,
`cue_card_data.xlsx`, 1,237 real Scaler scripts):**
- `MIN_MINUTES_PER_ITEM = 6` — corpus median teaching card ≈ 5 min → floor confirmed
- `MAX_MINUTES_PER_ITEM = 25` — unchanged (long cards exist but are outliers/noise)
- Checkpoint budget — corpus quiz cards ≈ 60s MCQs, several per class → revise to
  ~1 min each, ≥1 per ~20 min cadence kept
- Opening/closing overhead: 5 + 5 min — consistent with corpus agenda/recap cards
- Hard duration bounds: 15–240 min — kept for the assignment's brief scale; real
  classes run ~158 min median (briefs scale proportionally)
- Eval tolerances: timing ±10%, ratio ±10pp — unchanged, still judgment calls

---

## 2. Stale transitions after revision (known limitation)

Revising segment N can stale segment N+1's transition ("as we just saw…").
**v1: accepted** — revision prompt must preserve the segment's inbound/outbound
transition contract, and the human reviews transitions anyway. Full fix (cascade
regen of neighbors) rejected for blast-radius creep.

---

<!-- Add new entries below as design review continues. -->
