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

class SemanticAnalysisWorker:
    """
    Background worker that listens for transcription blocks and performs 
    semantic analysis using a high-quality Gemini LLM.
    """

    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        # Use a compatible model. Since the user asked for 2.5 pro, I'll use that as requested if available, 
        # but normally it's 1.5-pro or flash.
        self.client = genai.Client(api_key=self.api_key, http_options={'api_version': 'v1alpha'})
        self.active = False
        self._task = None
        self._redis = None

    async def start(self):
        """Starts the analysis loop."""
        if self.active:
            return
        
        self.active = True
        
        # Resolve Redis URL from environment to match main.py and docker-compose
        redis_host = os.getenv("REDIS_HOST", "localhost")
        redis_port = os.getenv("REDIS_PORT", "6379")
        redis_url = f"redis://{redis_host}:{redis_port}"
        
        try:
            logger.info(f"SemanticAnalysisWorker: Connecting to Redis at {redis_url}...")
            self._redis = await redis.from_url(redis_url, decode_responses=True)
            self._task = asyncio.create_task(self._run_loop())
            logger.info("SemanticAnalysisWorker: Worker task started and running.")
        except Exception as e:
            logger.error(f"SemanticAnalysisWorker: Failed to start: {e}")
            self.active = False

    async def stop(self):
        """Stops the analysis loop."""
        self.active = False
        if self._task:
            self._task.cancel()
        if self._redis:
            await self._redis.close()
        logger.info("SemanticAnalysisWorker: Stopped.")

    async def _run_loop(self):
        """Listens for block_events and processes them."""
        try:
            pubsub = self._redis.pubsub()
            await pubsub.subscribe("block_events")
            
            logger.info("SemanticAnalysisWorker: Subscribed to 'block_events'. Waiting for transcript blocks...")
            
            async for message in pubsub.listen():
                if not self.active:
                    break
                if message['type'] != 'message':
                    continue
                
                logger.info(f"SemanticAnalysisWorker: New block received for analysis.")
                try:
                    block_data = json.loads(message['data'])
                    # Run analysis in background so we don't block the listener
                    asyncio.create_task(self._analyze_block(block_data))
                except Exception as e:
                    logger.error(f"SemanticAnalysisWorker [Parse Error]: {e}")
                    
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"SemanticAnalysisWorker [Loop Error]: {e}")
        finally:
            try:
                await pubsub.unsubscribe()
            except: pass

    async def _analyze_block(self, block_data):
        """Performs the semantic analysis using Gemini Pro."""
        content = block_data.get("content", "")
        if not content.strip():
            logger.warning("SemanticAnalysisWorker: Received empty block. Skipping.")
            return

        block_id = block_data.get("block_id")
        logger.info(f"SemanticAnalysisWorker: Analyzing block {block_id} (Length: {len(content)} chars)")

        model_name = "gemini-3.1-flash-lite-preview"
        logger.info(f"SemanticAnalysisWorker: [AGENT STARTING] block_id={block_id} | model={model_name}")

        prompt = prompt_manager.get_analysis_prompt(content)
        try:
            await self._analyze_with_retry(block_id, prompt, model_name)
            logger.info(f"SemanticAnalysisWorker: [AGENT FINISHED] block_id={block_id}")
        except Exception as e:
            logger.error(f"SemanticAnalysisWorker: [AGENT FAILED] block_id={block_id} | error={e}")

    async def _analyze_with_retry(self, block_id, prompt, model_name):
        attempt = 0
        def log_retry(retry_state):
            nonlocal attempt
            attempt += 1
            logger.warning(f"SemanticAnalysisWorker: [RETRY {attempt}/3] block_id={block_id} | reason={retry_state.outcome.exception()}")

        @retry(
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=1, min=2, max=10),
            retry=retry_if_exception_type(Exception),
            before_sleep=log_retry,
            reraise=True
        )
        async def _do_analyze():
            response = await self.client.aio.models.generate_content(
                model=model_name, 
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                )
            )
            return response

        try:
            response = await _do_analyze()
            analysis_text = response.text
            
            analysis_payload = {
                "block_id": block_id,
                "analysis": analysis_text,
                "ts": time.time(),
                "type": "analysis_event"
            }

            # Publish analysis and store in history
            logger.info(f"SemanticAnalysisWorker: Analysis complete for {block_id}. Publishing result to Redis.")
            await self._redis.publish("block_analysis", json.dumps(analysis_payload))
            await self._redis.lpush("analysis_history", json.dumps(analysis_payload))
            await self._redis.ltrim("analysis_history", 0, 19)

        except Exception as e:
            logger.error(f"SemanticAnalysisWorker [Analysis Attempt Failed] for {block_id}: {e}")
            raise e

# Global instance for use in main.py
analysis_worker = SemanticAnalysisWorker()
