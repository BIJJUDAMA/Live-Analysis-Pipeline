import asyncio
import json
import logging
import os
import time
from typing import Optional, List
from google import genai
from google.genai import types
from prompt_manager import prompt_manager
from meta_orchestrator import meta_orchestrator

logger = logging.getLogger(__name__)

class GeminiLiveSession:
    """
    Manages a persistent Gemini Live API session for real-time transcript ingestion.
    Aggregates transcriptions into blocks and publishes to Redis.
    """

    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self.client = genai.Client(api_key=self.api_key, http_options={'api_version': 'v1alpha'})
        self.session = None
        self.active: bool = False
        self._task: Optional[asyncio.Task] = None
        self._redis = None
        self._audio_queue: asyncio.Queue = asyncio.Queue()
        self._ingestion_queue: asyncio.Queue = asyncio.Queue()
        self._worker_task: Optional[asyncio.Task] = None
        
        # Silence packet (160ms of 16kHz mono PCM)
        self._silence = b'\x00' * 5120
        
        # Block Management
        self.block_duration = 120  # 2 minutes
        self._current_block_text: List[dict] = []
        self._block_start_time: float = 0

    async def connect(self, redis_client) -> None:
        """Start a Gemini Live session and begin processing transcripts."""
        if self.active:
            logger.warning("GeminiLive: Session already active.")
            return

        self._redis = redis_client
        self._audio_queue = asyncio.Queue()
        self._ingestion_queue = asyncio.Queue()
        self.active = True
        self._block_start_time = time.time()
        self._current_block_text = []
        
        self._task = asyncio.create_task(self._run_session())
        self._worker_task = asyncio.create_task(self._background_worker())
        logger.info("GeminiLive: Session and Worker tasks created.")

    async def _background_worker(self):
        """
        Processes transcripts from the ingestion queue and manages blocks.
        """
        logger.info("GeminiLive: Background worker started.")
        while self.active:
            try:
                try:
                    text_data = await asyncio.wait_for(self._ingestion_queue.get(), timeout=1.0)
                    text, speaker = text_data
                    self._current_block_text.append({"speaker": speaker, "text": text, "ts": time.time()})
                    self._ingestion_queue.task_done()
                except asyncio.TimeoutError:
                    pass

                current_time = time.time()
                if current_time - self._block_start_time >= self.block_duration:
                    await self._flush_block()

            except Exception as e:
                logger.error(f"GeminiLive Worker [Main Error]: {e}")
                await asyncio.sleep(1)
        
        if self._current_block_text:
            await self._flush_block()
            
        logger.info("GeminiLive: Background worker stopped.")

    async def _flush_block(self):
        """Finalizes the current block and publishes it to Redis."""
        if not self._current_block_text:
            logger.info(f"GeminiLive: Block at {int(self._block_start_time)} was empty. Resetting timer.")
            self._block_start_time = time.time()
            return

        block_id = f"block_{int(self._block_start_time)}"
        combined_text = "\n".join([f"{item['speaker']}: {item['text']}" for item in self._current_block_text])
        
        block_data = {
            "block_id": block_id,
            "start_ts": self._block_start_time,
            "end_ts": time.time(),
            "content": combined_text,
            "items": self._current_block_text,
            "type": "block_event"
        }
        
        logger.info(f"GeminiLive: Publishing block {block_id} ({len(self._current_block_text)} chunks)")
        await self._redis.publish("block_events", json.dumps(block_data))
        await self._redis.lpush("block_history", json.dumps(block_data))
        await self._redis.ltrim("block_history", 0, 19)
        
        # Trigger Meta-Orchestrator to dynamic update prompts for following blocks/analysis
        asyncio.create_task(meta_orchestrator.orchestrate_block(combined_text))

        self._current_block_text = []
        self._block_start_time = time.time()

    async def _run_session(self) -> None:
        """Maintains the connection to Gemini Live with auto-reconnect."""
        
        while self.active:
            # Load fresh instructions from manager on every connection
            system_instruction = prompt_manager.get_system_instruction()
            logger.info(f"GeminiLive: Starting session with system_instruction length: {len(system_instruction)}")

            config = types.LiveConnectConfig(
                response_modalities=["AUDIO"], # Required for the session to start
                system_instruction=system_instruction,
                input_audio_transcription=types.AudioTranscriptionConfig(),
            )
            try:
                logger.info("GeminiLive: Connecting to Gemini Live API...")
                async with self.client.aio.live.connect(
                    model="gemini-3.1-flash-live-preview", 
                    config=config,
                ) as session:
                    self.session = session
                    logger.info("GeminiLive: Connected.")
                    await self._redis.publish("gemini_status", json.dumps({"status": "connected"}))

                    send_task = asyncio.create_task(self._send_audio_loop(session))
                    receive_task = asyncio.create_task(self._receive_loop(session))

                    done, pending = await asyncio.wait(
                        [send_task, receive_task],
                        return_when=asyncio.FIRST_COMPLETED,
                    )

                    for task in pending:
                        task.cancel()
                        try: await task
                        except asyncio.CancelledError: pass
                    
                    for task in done:
                        if task.exception(): raise task.exception()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"GeminiLive: Session error — {e}. Reconnecting in 2s...")
                await asyncio.sleep(2)
            finally:
                self.session = None
                if self._redis:
                    try: await self._redis.publish("gemini_status", json.dumps({"status": "disconnected"}))
                    except Exception: pass
        
        logger.info("GeminiLive: Session loop exited.")

    async def _send_audio_loop(self, session) -> None:
        """Sends audio data to Gemini, with stay-alive silence."""
        while self.active:
            try:
                try:
                    audio_data: bytes = await asyncio.wait_for(self._audio_queue.get(), timeout=0.5)
                    await session.send_realtime_input(
                        audio=types.Blob(data=audio_data, mime_type="audio/pcm;rate=16000")
                    )
                except asyncio.TimeoutError:
                    await session.send_realtime_input(
                        audio=types.Blob(data=self._silence, mime_type="audio/pcm;rate=16000")
                    )
            except Exception as e:
                logger.error(f"GeminiLive: Audio send error — {e}")
                break

    async def _receive_loop(self, session) -> None:
        """Receives transcripts from Gemini."""
        try:
            async for response in session.receive():
                if not self.active: break
                sc = getattr(response, "server_content", None)
                if sc:
                    it = getattr(sc, "input_transcription", None)
                    if it:
                        t = getattr(it, "text", "")
                        if t and t.strip():
                            await self._handle_incoming_text(t, speaker="USER")
            logger.info("GeminiLive: Receive loop finished.")
        except errors.APIError as e:
            # Check if it's just a normal closure (1000)
            if "1000" in str(e):
                logger.info("GeminiLive: Session closed normally (1000).")
            elif self.active:
                logger.error(f"GeminiLive: Receive loop API error — {e}")
                raise e
        except Exception as e:
            if self.active:
                logger.error(f"GeminiLive: Receive loop error — {e}")
                raise e

    async def _handle_incoming_text(self, text: str, speaker: str):
        """Publishes raw chunks and queues for block processing."""
        payload = json.dumps({"type": "chunk", "text": text, "speaker": speaker, "ts": time.time()})
        await self._redis.publish("transcript_chunks", payload)
        await self._redis.lpush("chunk_history", payload)
        await self._redis.ltrim("chunk_history", 0, 49)
        await self._ingestion_queue.put((text, speaker))

    async def enqueue_audio(self, audio_bytes: bytes) -> None:
        """Feeds audio from WebSocket to the session."""
        if self.active:
            await self._audio_queue.put(audio_bytes)

    async def disconnect(self) -> None:
        """Gracefully close the session."""
        logger.info("GeminiLive: Disconnecting...")
        self.active = False
        if self._task: self._task.cancel()
        if self._worker_task: self._worker_task.cancel()
        logger.info("GeminiLive: Clean disconnect.")

    async def refresh_session(self):
        """Trigger a reconnection to apply new system instructions."""
        if not self.active:
            return
        logger.info("GeminiLive: Refreshing session for prompt update...")
        # We don't set self.active=False because we want the while loop to continue
        # Just cancel the individual connection tasks to trigger a reconnect in the main loop
        if self._task:
            # We can't easily cancel just the inner loop from outside without more structure,
            # but we can close the session if it exists.
            if self.session:
                # Closing the session context manager should trigger an exception in the loops
                # which will be caught by the while loop and cause a reconnect.
                try:
                    # Accessing the underlying websocket/connection to close it
                    # In the v1alpha SDK, we can't easily reach the close method on the session object
                    # without potentially breaking things. 
                    # Simpler: Cancel the current task and let the loop restart.
                    self._task.cancel()
                    # Restart it
                    self._task = asyncio.create_task(self._run_session())
                except Exception as e:
                    logger.error(f"GeminiLive: Error during refresh: {e}")

gemini_live_session = GeminiLiveSession()
