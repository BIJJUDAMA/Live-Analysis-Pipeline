import os
import asyncio
import json
import logging
import time
from google import genai
from google.genai import types
import redis.asyncio as redis
from prompt_manager import prompt_manager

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
                
                if "analysis" in self._pending_data[block_id] and "research" in self._pending_data[block_id]:
                    asyncio.create_task(self._contradict_block(block_id))
            except Exception as e:
                logger.error(f"SkepticWorker [Error]: {e}")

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

        try:
            response = await self.client.aio.models.generate_content(
                model="gemini-3.1-flash-lite-preview",
                contents=prompt
            )
            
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
            logger.error(f"SkepticWorker [Error]: {e}")

skeptic_worker = SkepticWorker()
