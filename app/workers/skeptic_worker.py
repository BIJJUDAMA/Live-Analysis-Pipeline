import os
import asyncio
import json
import logging
import time
from google import genai
from google.genai import types
import redis.asyncio as redis
from prompt_manager import prompt_manager
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

logger = logging.getLogger(__name__)

class SkepticWorker:
    """
    The Contradictory Agent: Finds factual gaps or contradictions in the analysis
    based strictly on research evidence.
    """

    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self.client = genai.Client(api_key=self.api_key, http_options={'api_version': 'v1alpha'})
        self.active = False
        self._task = None
        self._redis = None
        self._pending_data = {} # block_id -> {analysis, research}

    async def start(self):
        if self.active: return
        self.active = True
        redis_host = os.getenv("REDIS_HOST", "localhost")
        redis_port = os.getenv("REDIS_PORT", "6379")
        redis_url = f"redis://{redis_host}:{redis_port}"
        
        try:
            self._redis = await redis.from_url(redis_url, decode_responses=True)
            self._task = asyncio.create_task(self._run_loop())
            logger.info("SkepticWorker: Started.")
        except Exception as e:
            logger.error(f"SkepticWorker: Failed: {e}")
            self.active = False

    async def stop(self):
        self.active = False
        if self._task: self._task.cancel()
        if self._redis: await self._redis.close()

    async def _run_loop(self):
        pubsub = self._redis.pubsub()
        await pubsub.subscribe("block_analysis", "block_research")
        
        async for message in pubsub.listen():
            if not self.active: break
            if message['type'] != 'message': continue
            
            try:
                channel = message['channel']
                data = json.loads(message['data'])
                block_id = data.get("block_id")
                if not block_id: continue

                if block_id not in self._pending_data:
                    self._pending_data[block_id] = {}
                
                if channel == "block_analysis":
                    self._pending_data[block_id]["analysis"] = data.get("analysis", "")
                elif channel == "block_research":
                    self._pending_data[block_id]["research"] = data.get("research", "")
                
                # Arrival tracking for timeout
                if "arrived_at" not in self._pending_data[block_id]:
                    self._pending_data[block_id]["arrived_at"] = time.time()
                    asyncio.create_task(self._wait_for_skeptic_timeout(block_id))

                if "analysis" in self._pending_data[block_id] and "research" in self._pending_data[block_id]:
                    asyncio.create_task(self._contradict_block(block_id))
            except Exception as e:
                logger.error(f"SkepticWorker [Error]: {e}")

    async def _wait_for_skeptic_timeout(self, block_id):
        """Waits 45 seconds for inputs, then triggers with whatever is available."""
        try:
            await asyncio.sleep(45)
            if block_id in self._pending_data:
                # If analysis is present but research is still missing
                data = self._pending_data.get(block_id)
                if data and "analysis" in data and "research" not in data:
                    logger.warning(f"SkepticWorker: Block {block_id} timed out waiting for research. Triggering fallback.")
                    data["research"] = "[RESEARCH TIMEOUT: External retrieval failed or was slow]"
                    await self._contradict_block(block_id)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"SkepticWorker [Timeout Error] for {block_id}: {e}")

    async def _contradict_block(self, block_id):
        data = self._pending_data.pop(block_id, {})
        analysis_text = data.get("analysis", "")
        research_text = data.get("research", "")
        
        logger.info(f"SkepticWorker: Challenging block {block_id} using research facts...")
        prompt = (
            f"You are the SKEPTICAL AGENT. Your role is to identify factual errors or gaps "
            f"in the following session analysis based ONLY on the provided research findings.\n\n"
            f"RULES:\n"
            f"1. ONLY work with facts stated by students (Users) or judges (Gemini).\n"
            f"2. IGNORE methodology, presentation style, confidence levels, or rote learning patterns.\n"
            f"3. CORRECT judges ONLY if their scientific or clinical facts are objectively wrong.\n"
            f"4. Speak ONLY on the facts retrieved by the Research Agent.\n\n"
            f"SESSION ANALYSIS:\n{analysis_text}\n\n"
            f"RESEARCH FINDINGS:\n{research_text}\n\n"
            f"DIRECTIONS: Be precise and clinical. If the research contradicts a fact stated in the session, "
            f"highlight it. If the research confirms a fact, you may omit it. Keep it structured in Markdown."
        )
        
        model_name = "gemini-3.1-flash-lite-preview"
        logger.info(f"SkepticWorker: [AGENT STARTING] block_id={block_id} | model={model_name}")
        
        try:
            await self._contradict_with_retry(block_id, prompt, model_name)
            logger.info(f"SkepticWorker: [AGENT FINISHED] block_id={block_id}")
        except Exception as e:
            logger.error(f"SkepticWorker: [AGENT FAILED] block_id={block_id} | error={e}")

    async def _contradict_with_retry(self, block_id, prompt, model_name):
        attempt = 0
        def log_retry(retry_state):
            nonlocal attempt
            attempt += 1
            logger.warning(f"SkepticWorker: [RETRY {attempt}/3] block_id={block_id} | reason={retry_state.outcome.exception()}")

        @retry(
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=1, min=2, max=10),
            retry=retry_if_exception_type(Exception),
            before_sleep=log_retry,
            reraise=True
        )
        async def _do_contradict():
            response = await self.client.aio.models.generate_content(
                model=model_name,
                contents=prompt
            )
            return response

        try:
            response = await _do_contradict()
            skeptic_text = response.text
            payload = {
                "block_id": block_id,
                "skepticism": skeptic_text,
                "ts": time.time(),
                "type": "skeptic_event"
            }

            await self._redis.publish("block_skepticism", json.dumps(payload))
            await self._redis.lpush("skeptic_history", json.dumps(payload))
            await self._redis.ltrim("skeptic_history", 0, 19)
            logger.info(f"SkepticWorker: Challenge complete for {block_id}.")

        except Exception as e:
            logger.error(f"SkepticWorker [Challenge Attempt Failed] for {block_id}: {e}")
            raise e

skeptic_worker = SkepticWorker()
