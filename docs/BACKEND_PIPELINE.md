# Backend Pipeline Overview

This is the end-to-end backend flow for the current system.

---

## 1. Real-Time Ingestion

Browser sends PCM audio to:
- `WS /v1/gemini/audio`

`GeminiLiveSession`:
- streams audio to Gemini Live API
- receives transcript chunks
- publishes chunk events (`transcript_chunks`)
- groups transcript into timed blocks (default 120s)
- publishes block events (`block_events`)

---

## 2. Worker Fan-Out from block_events

From each block:

1. `SemanticAnalysisWorker`
   - consumes `block_events`
   - publishes `block_analysis`

2. `ResearchWorker`
   - consumes `block_analysis`
   - publishes `block_research`

3. `SkepticWorker`
   - consumes `block_analysis` + `block_research`
   - publishes `block_skepticism`

4. `KnowledgeStateWorker`
   - consumes `block_events`
   - updates structured longitudinal memory
   - publishes `block_knowledge`

5. `MetaOrchestrator`
   - called per block by `GeminiLiveSession`
   - rewrites dynamic prompt persona/skill files
   - publishes `prompt_updates`

---

## 3. Verdict Assembly

`VerdictWorker` listens to:
- `block_events`
- `block_analysis`
- `block_research`
- `block_skepticism`

When all required inputs exist:
- fetches prior raw block context
- fetches knowledge snapshot for current block
- runs LangGraph (`consensus_graph.py`)
- publishes `block_verdict`

---

## 4. Scoring and Convergence

Judge computes:
- accuracy
- completeness
- safety
- cross-block consistency

Then composes final score and compares against adaptive threshold.

Loop routing:
- `score >= threshold` -> END
- else if iterations remain -> Critic loop
- else -> END with best available state

---

## 5. Redis Channels and Histories

### Live channels
- `transcript_chunks`
- `block_events`
- `block_analysis`
- `block_research`
- `block_skepticism`
- `block_knowledge`
- `block_verdict`
- `prompt_updates`
- `gemini_status`

### History lists
- `chunk_history`
- `block_history`
- `analysis_history`
- `research_history`
- `skeptic_history`
- `knowledge_history`
- `verdict_history`
- `persona_history`

---

## 6. Knowledge-State Storage

Keys:
- `agentic:knowledge_state_latest`
- `agentic:knowledge_state:block:<block_id>`

Knowledge-state includes:
- confirmed facts
- allergies
- diagnoses
- medications
- vitals
- uncertainties
- corrections
- inconsistencies
- version

---

## 7. Frontend Delivery

SSE endpoint (`GET /v1/gemini/stream`) emits:
- `chunk`
- `block`
- `analysis`
- `research`
- `skeptic`
- `knowledge`
- `verdict`
- `prompt_update`
- `status`

React debug UI consumes these streams and renders:
- pipeline tabs
- verdict metrics
- knowledge-state snapshots
- raw event feed for debugging
- **Session Reports**: Export full session state as Markdown or styled PDF.
