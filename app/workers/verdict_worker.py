import os
import asyncio
import json
import logging
import time
import redis.asyncio as redis
from .consensus_graph import build_consensus_graph

logger = logging.getLogger(__name__)

class VerdictWorker:
    """
    The Verdict Agent: Uses LangGraph to iteratively refine a consensus from 
    Analysis, Research, and Skepticism inputs.
    """

    def __init__(self):
        self.active = False
        self._task = None
        self._redis = None
        self._pending_data = {} # block_id -> {transcript, analysis, research, skeptic}
        self.graph = build_consensus_graph()
        
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.prompts_dir = os.path.join(base_dir, "prompts")

    async def start(self):
        if self.active: return
        self.active = True
        redis_host = os.getenv("REDIS_HOST", "localhost")
        redis_port = os.getenv("REDIS_PORT", "6379")
        redis_url = f"redis://{redis_host}:{redis_port}"
        
        try:
            self._redis = await redis.from_url(redis_url, decode_responses=True)
            self._task = asyncio.create_task(self._run_loop())
            logger.info("VerdictWorker (Graph Mode): Started.")
        except Exception as e:
            logger.error(f"VerdictWorker: Failed: {e}")
            self.active = False

    async def stop(self):
        self.active = False
        if self._task: self._task.cancel()
        if self._redis: await self._redis.close()

    async def _run_loop(self):
        pubsub = self._redis.pubsub()
        await pubsub.subscribe("block_events", "block_analysis", "block_research", "block_skepticism")
        
        async for message in pubsub.listen():
            if not self.active: break
            if message['type'] != 'message': continue
            
            try:
                channel = message['channel']
                data = json.loads(message['data'])
                
                block_id = data.get("block_id")
                if not block_id and channel == "block_events":
                    # For simplicity, if we don't have block_id, we generate one from start_ts (like other workers)
                    if "start_ts" in data:
                        block_id = f"block_{int(data['start_ts'])}"
                
                if not block_id:
                    continue

                if block_id not in self._pending_data:
                    self._pending_data[block_id] = {}
                
                if channel == "block_events":
                    self._pending_data[block_id]["transcript"] = data.get("content", "")
                elif channel == "block_analysis":
                    self._pending_data[block_id]["analysis"] = data.get("analysis", "")
                elif channel == "block_research":
                    self._pending_data[block_id]["research"] = data.get("research", "")
                elif channel == "block_skepticism":
                    self._pending_data[block_id]["skepticism"] = data.get("skepticism", "")
                
                # Check if we have what we need to run consensus
                keys_needed = ["analysis", "research", "skepticism"]
                # Transcript might come slightly delayed, but it's okay if missing, but better if present.
                
                if all(k in self._pending_data[block_id] for k in keys_needed):
                    # Offload graph execution to threadpool since it's blocking (standard LangChain invoke)
                    asyncio.create_task(self._run_graph_in_thread(block_id))
            except Exception as e:
                logger.error(f"VerdictWorker [Error loop]: {e}")

    def _get_dynamic_prompts(self):
        persona, skill = "", ""
        try:
            agent_file = os.path.join(self.prompts_dir, "Agent.md")
            skill_file = os.path.join(self.prompts_dir, "Skill.md")
            if os.path.exists(agent_file):
                with open(agent_file, "r") as f: persona = f.read()
            if os.path.exists(skill_file):
                with open(skill_file, "r") as f: skill = f.read()
        except:
            pass
        return persona, skill

    async def _run_graph_in_thread(self, block_id):
        # LangGraph invoke isn't async natively out of the box without special setup 
        # so run in executor to not block FastAPI
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._issue_verdict_sync, block_id, loop)

    def _issue_verdict_sync(self, block_id, loop):
        data = self._pending_data.pop(block_id, {})
        logger.info(f"VerdictWorker: Launching Graph for block {block_id}...")

        persona, skill = self._get_dynamic_prompts()

        initial_state = {
            "block_id": block_id,
            "transcript": data.get("transcript", "Transcript not captured."),
            "analysis": data.get("analysis", ""),
            "research": data.get("research", ""),
            "skepticism": data.get("skepticism", ""),
            "current_consensus": "",
            "conflicts": [],
            "new_insights": [],
            "confidence_score": 0.0,
            "accuracy_score": 0.0,
            "completeness_score": 0.0,
            "safety_score": 0.0,
            "iteration": 1,
            "max_iterations": 3,
            "agent_persona": persona,
            "agent_skill": skill
        }

        try:
            # Execute the compiled graph
            final_state = self.graph.invoke(initial_state)
            
            # Format output beautifully for the frontend
            score = final_state.get('confidence_score', 0)
            iters = final_state.get('iteration', 1)
            raw_text = final_state.get('current_consensus', '')
            
            acc = final_state.get('accuracy_score', 0)
            comp = final_state.get('completeness_score', 0)
            safe = final_state.get('safety_score', 0)
            
            verdict_text = (
                f"**Final Confidence Score:** {score:.2f} *(Converged in {iters-1} iterations)*\n\n"
                f"{raw_text}\n\n"
                f"---\n"
                f"**Clinical Audit Breakdown:**\n"
                f"- Accuracy: {acc:.2f} | Completeness: {comp:.2f} | Safety: {safe:.2f}"
            )
            
            payload = {
                "block_id": block_id,
                "verdict": verdict_text,
                "metrics": {
                    "accuracy": acc,
                    "completeness": comp,
                    "safety": safe,
                    "final": score
                },
                "ts": time.time(),
                "type": "verdict_event"
            }

            # Must run async publish within sync context
            async def _pub():
                await self._redis.publish("block_verdict", json.dumps(payload))
                await self._redis.lpush("verdict_history", json.dumps(payload))
                await self._redis.ltrim("verdict_history", 0, 19)
                logger.info(f"VerdictWorker: Graph Verdict published to Redis for {block_id}.")
            
            asyncio.run_coroutine_threadsafe(_pub(), loop)

        except Exception as e:
            logger.error(f"VerdictWorker [Graph Error]: {e}")

verdict_worker = VerdictWorker()
