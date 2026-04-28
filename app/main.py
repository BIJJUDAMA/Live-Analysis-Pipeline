import os
import asyncio
import json
import logging
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
import redis.asyncio as redis
from dotenv import load_dotenv

from gemini_live import gemini_live_session
from workers.analysis_worker import analysis_worker
from workers.research_worker import research_worker
from workers.skeptic_worker import skeptic_worker
from workers.verdict_worker import verdict_worker
from workers.knowledge_state_worker import knowledge_state_worker
from prompt_watcher import PromptWatcher

# --- CONFIGURATION ---
load_dotenv()
BASE_DIR = Path(__file__).resolve().parent
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}"

# --- LOGGING ---
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "agentic.log"

logging.basicConfig(
    level=logging.INFO,
    format='[%(name)s] %(asctime)s | %(levelname)s | %(message)s',
    datefmt='%H:%M:%S',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_FILE, encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)

app = FastAPI()
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"
LEGACY_INDEX = BASE_DIR / "static" / "index.html"

if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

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

    # Start the Knowledge State Worker
    await knowledge_state_worker.start()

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
    await knowledge_state_worker.stop()
    if hasattr(app.state, "watcher"):
        app.state.watcher.stop()

@app.get("/")
async def get():
    if FRONTEND_INDEX.exists():
        return FileResponse(str(FRONTEND_INDEX))
    if LEGACY_INDEX.exists():
        with open(LEGACY_INDEX, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>UI not found</h1>", status_code=404)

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
            "block_research", "block_skepticism", "block_verdict", "block_knowledge", "gemini_status", "prompt_updates"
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

            history_knowledge = await r.lrange("knowledge_history", 0, -1)
            for knowledge_json in reversed(history_knowledge):
                yield f"event: knowledge\ndata: {knowledge_json}\n\n"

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
                elif channel == "block_knowledge":
                    event_type = "knowledge"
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


@app.post("/v1/export/pdf")
async def export_pdf(data: dict):
    """
    Converts a Markdown session report to PDF via:
    Markdown -> HTML (python-markdown) -> PDF (WeasyPrint)
    """
    import re
    from fastapi import HTTPException
    from fastapi.responses import Response

    markdown_text = data.get("markdown", "")
    filename = data.get("filename", "report.pdf")

    if not markdown_text:
        raise HTTPException(status_code=400, detail="No markdown content provided")

    # Strip emoji
    emoji_pattern = re.compile(
        "["
        "\U0001F600-\U0001F64F"
        "\U0001F300-\U0001F5FF"
        "\U0001F680-\U0001F6FF"
        "\U0001F1E0-\U0001F1FF"
        "\U00002702-\U000027B0"
        "\U000024C2-\U0001F251"
        "\U0001F926-\U0001F937"
        "\U00010000-\U0010FFFF"
        "\u2640-\u2642"
        "\u2600-\u2B55"
        "\u23CF\u23E9\u231A\uFE0F\u3030"
        "]+",
        flags=re.UNICODE
    )
    markdown_text = emoji_pattern.sub("", markdown_text)

    try:
        import markdown as md_lib
        from weasyprint import HTML, CSS

        # Convert markdown to HTML (with tables, fenced code blocks, nl2br)
        html_body = md_lib.markdown(
            markdown_text,
            extensions=["tables", "fenced_code", "nl2br", "sane_lists"]
        )

        full_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Clinical Session Report</title>
  <style>
    body {{
      font-family: 'Noto Serif', 'Liberation Serif', Georgia, serif;
      font-size: 11pt;
      line-height: 1.7;
      color: #1e293b;
      margin: 0;
      padding: 0;
    }}
    h1 {{ font-size: 20pt; color: #0f172a; border-bottom: 2px solid #3b82f6; padding-bottom: 8px; margin-top: 28px; }}
    h2 {{ font-size: 15pt; color: #1e293b; border-bottom: 1px solid #e2e8f0; padding-bottom: 5px; margin-top: 22px; }}
    h3 {{ font-size: 12pt; color: #334155; margin-top: 16px; }}
    h4 {{ font-size: 11pt; color: #475569; margin-top: 12px; font-style: italic; }}
    p {{ margin: 8px 0; }}
    blockquote {{
      border-left: 4px solid #3b82f6;
      padding: 8px 16px;
      color: #475569;
      background: #f0f9ff;
      margin: 12px 0;
      font-style: italic;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 14px 0;
      font-size: 10pt;
    }}
    th, td {{
      border: 1px solid #cbd5e1;
      padding: 7px 10px;
      text-align: left;
      vertical-align: top;
      word-break: break-word;
    }}
    th {{ background: #f1f5f9; font-weight: 700; }}
    code {{
      background: #f1f5f9;
      padding: 1px 5px;
      border-radius: 3px;
      font-family: 'Liberation Mono', 'Courier New', monospace;
      font-size: 9.5pt;
    }}
    pre {{
      background: #1e293b;
      color: #f8fafc;
      padding: 14px;
      border-radius: 6px;
      white-space: pre-wrap;
      word-break: break-word;
      font-family: 'Liberation Mono', 'Courier New', monospace;
      font-size: 9pt;
    }}
    pre code {{ background: none; color: inherit; padding: 0; }}
    hr {{ border: none; border-top: 1px solid #e2e8f0; margin: 20px 0; }}
    ul, ol {{ padding-left: 22px; margin: 8px 0; }}
    li {{ margin: 4px 0; }}
    strong {{ font-weight: 700; color: #0f172a; }}
    @page {{
      size: A4;
      margin: 2.5cm 2cm;
    }}
  </style>
</head>
<body>
{html_body}
</body>
</html>"""

        def render_pdf():
            return HTML(string=full_html).write_pdf()

        pdf_bytes = await asyncio.to_thread(render_pdf)

        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"PDF Export Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))



@app.get("/{full_path:path}")
async def spa_fallback(full_path: str):
    """
    Serve React SPA routes from index.html while keeping API routes under /v1/* intact.
    """
    if full_path.startswith("v1/"):
        return HTMLResponse(content="Not Found", status_code=404)

    if FRONTEND_INDEX.exists():
        return FileResponse(str(FRONTEND_INDEX))
    if LEGACY_INDEX.exists():
        with open(LEGACY_INDEX, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>UI not found</h1>", status_code=404)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
