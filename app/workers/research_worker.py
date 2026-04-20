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

        # Dedicated persona for research to avoid "no transcript" errors
        persona = (
            "You are a Senior Clinical Research Scientist. "
            "Your task is to identify medical context and clinical guidelines relevant to this clinical analysis summary. "
            "Focus on: guideline-directed medical therapy (GDMT), hemodynamic norms, and drug contraindications. "
            "Provide evidence-based insights using Google Search."
        )
        
        full_prompt = f"{persona}\n\nANALYSIS SUMMARY TO RESEARCH:\n{analysis_text}"

        # Configure Google Search tool
        google_search_tool = types.Tool(
            google_search=types.GoogleSearch()
        )

        try:
            response = await self.client.aio.models.generate_content(
                model="gemini-3.1-flash-lite-preview", 
                contents=full_prompt,
                config=types.GenerateContentConfig(
                    tools=[google_search_tool],
                    temperature=0.3,
                )
            )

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
            logger.error(f"ResearchWorker [Search Error] for {block_id}: {e}")

research_worker = ResearchWorker()
