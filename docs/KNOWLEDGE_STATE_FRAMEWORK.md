# Knowledge State Framework

This document describes the structured longitudinal memory layer implemented by:
- `app/workers/knowledge_state_worker.py`

---

## 1. Why It Exists

Reflection text alone can lose fine-grained facts.

The knowledge-state framework preserves structured, reusable memory across blocks so scoring and orchestration can enforce longitudinal consistency.

---

## 2. Input and Trigger

Worker subscribes to:
- `block_events`

For each block:
1. load latest knowledge state from Redis
2. run LLM-assisted structured update
3. apply deterministic inconsistency checks
4. normalize/merge result onto prior state
5. publish snapshot and persist by block

---

## 3. State Schema

Current state object:

```json
{
  "version": 0,
  "last_updated_block": "",
  "confirmed_facts": [],
  "allergies": { "status": "unknown|none|present", "items": [] },
  "diagnoses": [],
  "medications": [],
  "measurements": { "bp": "120/80", "hr": "72" },
  "uncertainties": [],
  "corrections": [],
  "inconsistencies": []
}
```

---

## 4. Redis Keys and Events

### Keys
- latest: `agentic:knowledge_state_latest`
- per-block: `agentic:knowledge_state:block:<block_id>`

### Channel
- `block_knowledge`

### History list
- `knowledge_history`

Published payload includes:
- `knowledge_state`
- `knowledge_state_version`
- `inconsistency_hits`
- `inconsistencies`

---

## 5. Inconsistency Detection

Current deterministic checks include:
- allergy status contradiction (prior none vs current allergy, or reverse)
- potential diagnosis reversal cues

The LLM can also emit inconsistency flags; deterministic and model flags are merged uniquely.

---

## 6. Merge Strategy

Normalization does **not** blindly replace prior state.

Behavior:
- candidate fields overlay previous state
- missing candidate fields retain prior values
- lists are deduplicated

This prevents accidental fact-loss on partial model output.

---

## 7. Downstream Consumers

### Meta-Orchestrator
Injects latest knowledge JSON into persona/skill generation prompt.

### VerdictWorker / Judge
Passes per-block knowledge snapshot and inconsistency flags into scoring graph.

Judge uses these flags to:
- append cross-block flags
- penalize score dimensions
- compute `cross_block_consistency_score`

---

## 8. Operational Notes

- if knowledge state lookup fails, safe fallback is empty JSON/state
- worker is non-blocking and runs asynchronously off `block_events`
- history retention currently keeps last 50 knowledge events

This layer is designed to be extendable for richer fact taxonomies and stricter contradiction logic.
