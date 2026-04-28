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

class ResearchWorker:
    """
    Background worker that listens for block analysis events and performs 
    web research using Gemini with Google Search integration.
    """

    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self.client = genai.Client(api_key=self.api_key, http_options={'api_version': 'v1alpha'})
        self.active = False
        self._task = None
        self._redis = None

    async def start(self):
        if self.active:
            return
        
        self.active = True
        redis_host = os.getenv("REDIS_HOST", "localhost")
        redis_port = os.getenv("REDIS_PORT", "6379")
        redis_url = f"redis://{redis_host}:{redis_port}"
        
        try:
            logger.info(f"ResearchWorker: Connecting to Redis at {redis_url}...")
            self._redis = await redis.from_url(redis_url, decode_responses=True)
            self._task = asyncio.create_task(self._run_loop())
            logger.info("ResearchWorker: Started and listening for analysis blocks.")
        except Exception as e:
            logger.error(f"ResearchWorker: Failed to start: {e}")
            self.active = False

    async def stop(self):
        self.active = False
        if self._task:
            self._task.cancel()
        if self._redis:
            await self._redis.close()
        logger.info("ResearchWorker: Stopped.")

    async def _run_loop(self):
        try:
            pubsub = self._redis.pubsub()
            await pubsub.subscribe("block_analysis")
            
            async for message in pubsub.listen():
                if not self.active:
                    break
                if message['type'] != 'message':
                    continue
                
                try:
                    analysis_data = json.loads(message['data'])
                    asyncio.create_task(self._research_block(analysis_data))
                except Exception as e:
                    logger.error(f"ResearchWorker [Parse Error]: {e}")
                    
        except asyncio.CancelledError: pass
        except Exception as e:
            logger.error(f"ResearchWorker [Loop Error]: {e}")
        finally:
            try: await pubsub.unsubscribe()
            except: pass

    async def _research_block(self, analysis_data):
        """Performs medical research using Google Search."""
        analysis_text = analysis_data.get("analysis", "")
        if not analysis_text.strip():
            return

        block_id = analysis_data.get("block_id")
        logger.info(f"ResearchWorker: Researching block {block_id}...")

        persona = (
            "You are a Senior Clinical Research Scientist. "
            "Your task is to identify medical context and clinical guidelines relevant to this clinical analysis summary. "
            "Focus on: guideline-directed medical therapy (GDMT), clinical norms, and drug contraindications. "
            "Provide evidence-based insights using Google Search."
        )
        
        full_prompt = f"{persona}\n\nANALYSIS SUMMARY TO RESEARCH:\n{analysis_text}"
        
        model_name = "gemini-3.1-flash-lite-preview"
        logger.info(f"ResearchWorker: [AGENT STARTING] block_id={block_id} | model={model_name}")

        google_search_tool = types.Tool(
            google_search=types.GoogleSearch()
        )
        try:
            await self._research_with_retry(block_id, full_prompt, google_search_tool, model_name)
            logger.info(f"ResearchWorker: [AGENT FINISHED] block_id={block_id}")
        except Exception as e:
            logger.error(f"ResearchWorker: [AGENT FAILED] block_id={block_id} | error={e}")

    async def _research_with_retry(self, block_id, prompt, tool, model_name):
        attempt = 0
        def log_retry(retry_state):
            nonlocal attempt
            attempt += 1
            logger.warning(f"ResearchWorker: [RETRY {attempt}/3] block_id={block_id} | reason={retry_state.outcome.exception()}")

        @retry(
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=1, min=2, max=10),
            retry=retry_if_exception_type(Exception),
            before_sleep=log_retry,
            reraise=True
        )
        async def _do_research():
            response = await self.client.aio.models.generate_content(
                model=model_name, 
                contents=prompt,
                config=types.GenerateContentConfig(
                    tools=[tool],
                    temperature=0.3,
                )
            )
            return response

        try:
            response = await _do_research()
            research_text = response.text
            
            research_payload = {
                "block_id": block_id,
                "research": research_text,
                "ts": time.time(),
                "type": "research_event"
            }

            await self._redis.publish("block_research", json.dumps(research_payload))
            await self._redis.lpush("research_history", json.dumps(research_payload))
            await self._redis.ltrim("research_history", 0, 19)
            logger.info(f"ResearchWorker: Research complete for {block_id}.")

        except Exception as e:
            logger.error(f"ResearchWorker [Search Attempt Failed] for {block_id}: {e}")
            raise e

research_worker = ResearchWorker()
