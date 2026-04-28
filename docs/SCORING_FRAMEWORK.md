# Scoring Framework 

This document describes the **actual scoring pipeline** implemented in:
- `app/workers/consensus_graph.py`
- `app/workers/verdict_worker.py`
- `app/workers/knowledge_state_worker.py`

The system now supports:
- strict and real-world scoring modes
- cross-block consistency checks
- structured knowledge-state consistency checks
- adaptive convergence thresholds

---

## 1. Graph Workflow

Verdict generation runs as a LangGraph loop:

`START -> Explorer -> Critic -> Refiner -> Judge -> (END or Critic loop)`

### Node roles
- `Explorer`: builds first consensus draft from transcript + analysis + research + prior context.
- `Critic`: finds omissions, logical errors, and contradictions (including cross-block).
- `Refiner`: applies criticism into improved draft.
- `Judge`: assigns scores and convergence status.

All nodes are conditioned by dynamic `agent_persona` and `agent_skill`.

---

## 2. Inputs to Scoring

Per block, Judge receives:
- current transcript text
- prior raw blocks context (`prior_blocks_context`)
- structured knowledge-state JSON (`knowledge_state_json`)
- pre-detected knowledge inconsistencies (`knowledge_inconsistencies`)
- current consensus draft

This prevents purely block-local scoring and enables longitudinal consistency checks.

---

## 3. Score Dimensions

Judge returns:
- `accuracy_score` (0..1)
- `completeness_score` (0..1)
- `safety_score` (0..1)
- `is_converged`
- `feedback`

Final composite score:

```python
final = safety * 0.3 + accuracy * 0.5 + completeness * 0.2
```

---

## 4. Scoring Modes

Configured via environment variable:

- `SCORING_MODE=realworld` (default)
- `SCORING_MODE=strict`

### Strict mode
- behaves as malpractice-auditor style
- harsher deductions
- fixed baseline threshold behavior via `CONSENSUS_BASE_THRESHOLD` (default `0.85`)

### Real-world mode
- calibrated for noisy live transcripts
- tiered safety deductions instead of immediate collapse for minor issues
- allows clinically reasonable assumptions when explicitly framed

---

## 5. Adaptive Convergence Threshold

Routing no longer uses a hardcoded `0.85` only.

Threshold is derived from transcript quality and risk cues:
- transcript length
- numeric density
- cardio/vital mentions
- high-risk terms (shock, arrest, VT/VF, etc.)

Config knobs:
- `CONSENSUS_MIN_THRESHOLD` (default `0.70`)
- `CONSENSUS_MAX_THRESHOLD` (default `0.85`)
- `CONSENSUS_BASE_THRESHOLD` (strict mode default `0.85`)

Judge returns the computed threshold as `target_threshold`, and routing uses it.

---

## 6. Cross-Block Consistency

### 6.1 Prior-block contradiction logic

Current deterministic rule:
- allergy contradiction detector (e.g., prior NKDA vs current allergy declaration)

Detected flags:
- appended to `cross_block_flags`
- penalize scores proportionally

### 6.2 Knowledge-state contradiction logic

`knowledge_state_worker` emits longitudinal inconsistency flags.

Judge merges:
- deterministic allergy flags
- incoming knowledge-state flags

Merged flags drive:
- additional accuracy/safety/completeness penalties
- `cross_block_consistency_score`

Current consistency score:

```python
cross_block_consistency_score = clamp(1.0 - 0.18 * len(cross_block_flags))
```

---

## 7. Low-Information Softening

In real-world mode only:
- if transcript quality is very low, small softening is applied to accuracy/completeness before final aggregation.

This reduces over-penalization of partial/cut-off blocks.

---

## 8. Verdict Worker Safeguards

`VerdictWorker` includes reliability controls:
- waits for all required inputs (`transcript`, `analysis`, `research`, `skepticism`)
- requires non-empty transcript before running graph
- prevents duplicate in-flight runs per block
- configurable iteration cap: `CONSENSUS_MAX_ITERATIONS` (default `4`)

---

## 9. Output Payload (block_verdict)

Published verdict payload includes:
- rendered verdict text
- metrics:
  - `final`
  - `accuracy`
  - `completeness`
  - `safety`
  - `target_threshold`
  - `transcript_quality`
  - `high_risk_case`
  - `cross_block_consistency`
  - `cross_block_flags`
  - `knowledge_state_version`
  - `knowledge_inconsistency_hits`
  - `knowledge_inconsistencies`

---

## 10. Parse/Failure Fallbacks

If node parsing fails:
- Critic fallback: synthetic criticism message
- Refiner fallback: no-op (preserve current consensus)
- Judge fallback: neutral 0.5 baseline scores with preserved inconsistency flags where available

This ensures pipeline continuity under partial model/output failures.
