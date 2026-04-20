import os
import asyncio
import json
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import redis.asyncio as redis
from dotenv import load_dotenv

from gemini_live import gemini_live_session
from workers.analysis_worker import analysis_worker
from workers.research_worker import research_worker
from workers.skeptic_worker import skeptic_worker
from workers.verdict_worker import verdict_worker
from prompt_watcher import PromptWatcher

# --- CONFIGURATION ---
load_dotenv()
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}"

# --- LOGGING ---
logging.basicConfig(
    level=logging.INFO,
    format='[GEMINI_APP] %(asctime)s | %(levelname)s | %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger(__name__)

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")

redis_client = None

@app.on_event("startup")
async def startup_event():
    global redis_client
    logger.info(f"Connecting to Redis at {REDIS_HOST}:{REDIS_PORT}")
    redis_client = await redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    # Binary client for audio ingest
    app.state.redis_bin = await redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=False)
    
    # Start the Gemini Session Manager
    await gemini_live_session.connect(app.state.redis_bin)
    
    # Start the Semantic Analysis Worker
    await analysis_worker.start()

    # Start the Research Worker
    await research_worker.start()

    # Start the Skeptic Worker
    await skeptic_worker.start()

    # Start the Verdict Worker
    await verdict_worker.start()

    # Start the Prompt Watcher
    prompts_dir = os.path.join(os.path.dirname(__file__), "prompts")
    app.state.watcher = PromptWatcher(prompts_dir, gemini_live_session.refresh_session)
    app.state.watcher.start()

@app.on_event("shutdown")
async def shutdown_event():
    await gemini_live_session.disconnect()
    await analysis_worker.stop()
    await research_worker.stop()
    await skeptic_worker.stop()
    await verdict_worker.stop()
    if hasattr(app.state, "watcher"):
        app.state.watcher.stop()

@app.get("/")
async def get():
    with open("static/index.html", "r") as f:
        return HTMLResponse(content=f.read())

@app.websocket("/v1/gemini/audio")
async def websocket_endpoint(websocket: WebSocket):
    """
    Ingestion Fast Lane:
    Receives raw PCM audio from the browser and enqueues it for Gemini.
    """
    await websocket.accept()
    logger.info("WebSocket: Ingestion connected.")
    try:
        while True:
            data = await websocket.receive_bytes()
            await gemini_live_session.enqueue_audio(data)
    except WebSocketDisconnect:
        logger.info("WebSocket: Ingestion disconnected.")
    except Exception as e:
        logger.error(f"WebSocket Error: {e}")

@app.get("/v1/gemini/stream")
async def sse_endpoint():
    """
    Delivery Lane:
    Server-Sent Events (SSE) that streams transcript chunks, blocks, and analysis to the UI.
    """
    async def event_generator():
        # Create a new redis connection for subscription
        r = await redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
        pubsub = r.pubsub()
        await pubsub.subscribe(
            "transcript_chunks", "block_events", "block_analysis", 
            "block_research", "block_skepticism", "block_verdict", "gemini_status", "prompt_updates"
        )
        
        try:
            # 1. Send History on startup
            history_blocks = await r.lrange("block_history", 0, -1)
            for block_json in reversed(history_blocks):
                yield f"event: block\ndata: {block_json}\n\n"
                
            history_analysis = await r.lrange("analysis_history", 0, -1)
            for analysis_json in reversed(history_analysis):
                yield f"event: analysis\ndata: {analysis_json}\n\n"

            history_research = await r.lrange("research_history", 0, -1)
            for research_json in reversed(history_research):
                yield f"event: research\ndata: {research_json}\n\n"

            history_skeptics = await r.lrange("skeptic_history", 0, -1)
            for skeptic_json in reversed(history_skeptics):
                yield f"event: skeptic\ndata: {skeptic_json}\n\n"

            history_verdicts = await r.lrange("verdict_history", 0, -1)
            for verdict_json in reversed(history_verdicts):
                yield f"event: verdict\ndata: {verdict_json}\n\n"

            history_personas = await r.lrange("persona_history", 0, -1)
            for persona_json in reversed(history_personas):
                yield f"event: prompt_update\ndata: {persona_json}\n\n"
                
            history_chunks = await r.lrange("chunk_history", 0, 5)
            for chunk_json in reversed(history_chunks):
                yield f"event: chunk\ndata: {chunk_json}\n\n"

            # 2. Continuous Listen Loop with Heartbeat
            while True:
                # Use a timeout so we can send a heartbeat if it's quiet
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=20.0)
                
                if message is None:
                    # Heartbeat comment (SSE ignores lines starting with :)
                    yield ": heartbeat\n\n"
                    continue

                channel = message['channel']
                data = message['data']
                
                event_type = "chunk"
                if channel == "block_events":
                    event_type = "block"
                elif channel == "block_analysis":
                    event_type = "analysis"
                elif channel == "block_research":
                    event_type = "research"
                elif channel == "block_skepticism":
                    event_type = "skeptic"
                elif channel == "block_verdict":
                    event_type = "verdict"
                elif channel == "gemini_status":
                    event_type = "status"
                elif channel == "prompt_updates":
                    event_type = "prompt_update"
                
                yield f"event: {event_type}\ndata: {data}\n\n"
        except Exception as e:
            logger.error(f"SSE Stream Error: {e}")
        finally:
            await pubsub.unsubscribe()
            await r.close()

    return StreamingResponse(event_generator(), media_type="text/event-stream")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
