import os
import asyncio
import json
import logging
import re
import time
from typing import Any, Dict, List
from google import genai
from google.genai import types
import redis.asyncio as redis

logger = logging.getLogger(__name__)


class KnowledgeStateWorker:
    """
    Maintains a structured longitudinal "State of Knowledge" across transcript blocks.
    Publishes per-block snapshots and inconsistency findings for downstream scoring.
    """

    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self.client = genai.Client(api_key=self.api_key, http_options={"api_version": "v1alpha"})
        self.active = False
        self._task = None
        self._redis = None
        self.latest_state_key = "agentic:knowledge_state_latest"
        self.by_block_prefix = "agentic:knowledge_state:block:"

    async def start(self):
        if self.active:
            return
        self.active = True
        redis_host = os.getenv("REDIS_HOST", "localhost")
        redis_port = os.getenv("REDIS_PORT", "6379")
        redis_url = f"redis://{redis_host}:{redis_port}"
        try:
            self._redis = await redis.from_url(redis_url, decode_responses=True)
            self._task = asyncio.create_task(self._run_loop())
            logger.info("KnowledgeStateWorker: Started.")
        except Exception as e:
            logger.error(f"KnowledgeStateWorker: Failed to start: {e}")
            self.active = False

    async def stop(self):
        self.active = False
        if self._task:
            self._task.cancel()
        if self._redis:
            await self._redis.close()
        logger.info("KnowledgeStateWorker: Stopped.")

    async def _run_loop(self):
        pubsub = self._redis.pubsub()
        await pubsub.subscribe("block_events")
        try:
            async for message in pubsub.listen():
                if not self.active:
                    break
                if message["type"] != "message":
                    continue
                try:
                    block_data = json.loads(message["data"])
                    asyncio.create_task(self._process_block(block_data))
                except Exception as e:
                    logger.error(f"KnowledgeStateWorker [Parse Error]: {e}")
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"KnowledgeStateWorker [Loop Error]: {e}")
        finally:
            try:
                await pubsub.unsubscribe()
            except Exception:
                pass

    async def _process_block(self, block_data: Dict[str, Any]):
        block_id = block_data.get("block_id")
        content = (block_data.get("content") or "").strip()
        if not block_id or not content:
            return

        model_name = "gemini-3.1-flash-lite-preview"
        logger.info(f"KnowledgeStateWorker: [AGENT STARTING] block_id={block_id} | model={model_name}")

        try:
            previous_state = await self._load_latest_state()
            candidate_state = await self._extract_updated_state(previous_state, content, block_id, model_name)
            normalized_state = self._normalize_state(candidate_state, previous_state, block_id)

            deterministic_flags = self._detect_deterministic_inconsistencies(previous_state, content)
            merged_inconsistencies = self._merge_unique(
                normalized_state.get("inconsistencies", []),
                deterministic_flags,
            )

            normalized_state["version"] = int(previous_state.get("version", 0)) + 1
            normalized_state["last_updated_block"] = block_id
            normalized_state["inconsistencies"] = merged_inconsistencies
            normalized_state["ts"] = time.time()

            payload = {
                "block_id": block_id,
                "knowledge_state": normalized_state,
                "knowledge_state_version": normalized_state["version"],
                "inconsistency_hits": len(merged_inconsistencies),
                "inconsistencies": merged_inconsistencies,
                "ts": normalized_state["ts"],
                "type": "knowledge_event",
            }

            latest_json = json.dumps(normalized_state)
            await self._redis.set(self.latest_state_key, latest_json)
            await self._redis.set(f"{self.by_block_prefix}{block_id}", latest_json)
            await self._redis.publish("block_knowledge", json.dumps(payload))
            await self._redis.lpush("knowledge_history", json.dumps(payload))
            await self._redis.ltrim("knowledge_history", 0, 49)
            logger.info(f"KnowledgeStateWorker: [AGENT FINISHED] block_id={block_id}")
        except Exception as e:
            logger.error(f"KnowledgeStateWorker [Process Error] for {block_id}: {e}")

    async def _load_latest_state(self) -> Dict[str, Any]:
        raw = await self._redis.get(self.latest_state_key)
        if not raw:
            return self._default_state()
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
        return self._default_state()

    async def _extract_updated_state(self, previous_state: Dict[str, Any], block_text: str, block_id: str, model_name: str) -> Dict[str, Any]:
        prompt = (
            "You are a clinical longitudinal memory engine.\n"
            "Update the structured knowledge state using ONLY clinically relevant facts from the new block.\n"
            "Preserve prior confirmed facts unless the new block explicitly corrects them.\n"
            "Flag contradictions between prior facts and current block text.\n"
            "Return ONLY valid JSON (no markdown).\n\n"
            "REQUIRED JSON SCHEMA:\n"
            "{\n"
            '  "entities": [{"id": "...", "label": "...", "type": "confirmed|uncertain|contradicted"}],\n'
            '  "relationships": [{"source": "id1", "target": "id2", "type": "causes|treats|contradicts"}],\n'
            '  "measurements": {"name_of_measurement": "value"},\n'
            '  "inconsistencies": ["..."]\n'
            "}\n\n"
            f"BLOCK_ID: {block_id}\n"
            f"PREVIOUS_STATE_JSON:\n{json.dumps(previous_state, ensure_ascii=True)}\n\n"
            f"CURRENT_BLOCK_TEXT:\n{block_text}"
        )

        from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

        attempt = 0
        def log_retry(retry_state):
            nonlocal attempt
            attempt += 1
            logger.warning(f"KnowledgeStateWorker: [RETRY {attempt}/3] block_id={block_id} | reason={retry_state.outcome.exception()}")

        @retry(
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=1, min=2, max=10),
            retry=retry_if_exception_type(Exception),
            before_sleep=log_retry,
            reraise=True
        )
        async def _do_extract():
            response = await self.client.aio.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.1),
            )
            return response

        try:
            response = await _do_extract()
            return self._parse_json_response(response.text or "")
        except Exception as e:
            logger.error(f"KnowledgeStateWorker: [AGENT FAILED] block_id={block_id} | error={e}")
            return {}

    def _parse_json_response(self, text: str) -> Dict[str, Any]:
        cleaned = (text or "").strip()
        if not cleaned:
            return {}
        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            pass

        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            return {}
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    def _normalize_state(self, candidate: Dict[str, Any], previous_state: Dict[str, Any], block_id: str) -> Dict[str, Any]:
        base = self._default_state()
        source = candidate if isinstance(candidate, dict) else {}

        # Merge entities by ID
        prev_entities = {e["id"]: e for e in previous_state.get("entities", []) if "id" in e}
        new_entities = {e["id"]: e for e in source.get("entities", []) if "id" in e}
        merged_entities = {**prev_entities, **new_entities}
        base["entities"] = list(merged_entities.values())

        # Merge relationships (deduplicate by source-target-type)
        def rel_key(r): return f"{r.get('source')}-{r.get('target')}-{r.get('type')}"
        prev_rels = {rel_key(r): r for r in previous_state.get("relationships", [])}
        new_rels = {rel_key(r): r for r in source.get("relationships", [])}
        merged_rels = {**prev_rels, **new_rels}
        base["relationships"] = [r for r in merged_rels.values() if r.get('source') and r.get('target')]

        base["inconsistencies"] = self._clean_str_list(
            source.get("inconsistencies", previous_state.get("inconsistencies", []))
        )

        # Merge measurements (persistence)
        prev_meas = previous_state.get("measurements", {})
        if not isinstance(prev_meas, dict): prev_meas = {}
        new_meas = source.get("measurements", {})
        if not isinstance(new_meas, dict): new_meas = {}
        
        # Clean new_meas: remove empty values
        new_meas = {k: v for k, v in new_meas.items() if str(v).strip()}
        
        base["measurements"] = {**prev_meas, **new_meas}

        base["last_updated_block"] = block_id
        base["version"] = int(previous_state.get("version", 0))
        return base

    def _detect_deterministic_inconsistencies(self, previous_state: Dict[str, Any], current_text: str) -> List[str]:
        text = (current_text or "").lower()
        flags: List[str] = []
        # Simple heuristic check for demo
        if "allergy" in text and "no known allergies" in str(previous_state).lower():
            flags.append("New allergy mentioned, contradicting prior 'no known allergies' state.")
        return flags

    def _default_state(self) -> Dict[str, Any]:
        return {
            "version": 0,
            "last_updated_block": "",
            "entities": [],
            "relationships": [],
            "measurements": {},
            "inconsistencies": [],
        }

    def _clean_str_list(self, values: Any) -> List[str]:
        if not isinstance(values, list):
            return []
        cleaned: List[str] = []
        seen = set()
        for item in values:
            text = str(item).strip()
            if not text:
                continue
            key = text.lower()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(text)
        return cleaned

    def _merge_unique(self, a: List[str], b: List[str]) -> List[str]:
        merged = []
        seen = set()
        for item in (a or []) + (b or []):
            text = str(item).strip()
            if not text:
                continue
            key = text.lower()
            if key in seen:
                continue
            seen.add(key)
            merged.append(text)
        return merged


knowledge_state_worker = KnowledgeStateWorker()
