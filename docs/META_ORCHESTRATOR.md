# Meta-Orchestrator (Current Design)

This document explains how `app/meta_orchestrator.py` drives dynamic persona and skill generation for each transcript block.

---

## 1. Purpose

The Meta-Orchestrator converts incoming transcript blocks into dynamic expert prompts:
- `app/prompts/Agent.md` (`AGENT_PERSONA`)
- `app/prompts/Skill.md` (`AGENT_SKILL`)

These files are hot-swapped at runtime and consumed by downstream workers.

---

## 2. Trigger Path

Each finalized block from `GeminiLiveSession` calls:

```python
asyncio.create_task(meta_orchestrator.orchestrate_block(combined_text, block_id))
```

So orchestrator runs once per block, asynchronously.

---

## 3. Memory Layers Used by Orchestrator

### 3.1 Full block stream memory

Redis key:
- `agentic:memory_stream`

Behavior:
- every block is appended (`rpush`)

### 3.2 Reflection memory (every 3 blocks)

Redis key:
- `agentic:active_reflection`

Behavior:
- on `memory_length % 3 == 0`, orchestrator summarizes full history into a short trajectory reflection
- publishes `reflection_event` to `prompt_updates`

### 3.3 Last-two-raw-block continuity window

Every call now injects:
- **last 2 prior raw blocks** (always, excluding current)

This hardens continuation/correction handling for cut-offs between adjacent blocks.

### 3.4 Structured knowledge state

Redis key:
- `agentic:knowledge_state_latest`

Orchestrator includes this JSON as context in every meta-prompt.

---

## 4. Prompt Contract

The generation prompt asks for:
- `AGENT_PERSONA`
- `AGENT_SKILL`
- `REASONING`

It also includes a continuity instruction:
- if current block corrects prior cut-off content, prefer the corrected/finalized interpretation in skill guidance.

Output format required:

```text
---AGENT_PERSONA---
...
---AGENT_SKILL---
...
---REASONING---
...
```

---

## 5. Parsing and Publication

The orchestrator parses sections with regex fallbacks and then:
- writes `Agent.md` and `Skill.md`
- publishes prompt update payload to `prompt_updates`
- persists prompt history to `persona_history`

Payload includes:
- `block_id`
- `persona`
- `skill`
- `reasoning`
- timestamp

---

## 6. Runtime Prompt Reload

`PromptWatcher` observes prompt-file changes and triggers:
- `gemini_live_session.refresh_session()`

The live session reconnects with updated system instructions, enabling continuous in-session adaptation without process restart.

---

## 7. Why This Matters

This architecture gives four continuity channels simultaneously:
- immediate block text
- last two raw prior blocks
- periodic long-horizon reflection
- structured knowledge-state JSON

Together they reduce:
- reflection lag blind spots
- block-boundary cut-off errors
- loss of fine-grained facts across long sessions

and improve:
- per-block specialization quality
- longitudinal consistency in downstream scoring.
