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
        self._pending_data = {} # block_id -> {transcript, analysis, research, skeptic, arrived_at}
        self._inflight_blocks = set()
        self._timeout_tasks = {} # block_id -> Task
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
                
                # Update arrival time if this is the first piece of data for this block
                if "arrived_at" not in self._pending_data[block_id]:
                    self._pending_data[block_id]["arrived_at"] = time.time()
                    # Start a timeout timer for this block
                    self._timeout_tasks[block_id] = asyncio.create_task(self._wait_for_block_timeout(block_id))
                
                # Require full data context before launching verdict.
                keys_needed = ["transcript", "analysis", "research", "skepticism"]
                has_all_inputs = all(k in self._pending_data[block_id] for k in keys_needed)
                transcript_ready = bool(self._pending_data[block_id].get("transcript", "").strip())

                if has_all_inputs and transcript_ready and block_id not in self._inflight_blocks:
                    # Cancel the timeout task since we have everything
                    if block_id in self._timeout_tasks:
                        self._timeout_tasks[block_id].cancel()
                        del self._timeout_tasks[block_id]
                    
                    self._inflight_blocks.add(block_id)
                    asyncio.create_task(self._run_graph_in_thread(block_id))
            except Exception as e:
                logger.error(f"VerdictWorker [Error loop]: {e}")

    async def _wait_for_block_timeout(self, block_id):
        """Waits 45 seconds for all inputs, then triggers with whatever is available."""
        try:
            await asyncio.sleep(45)
            if block_id in self._pending_data and block_id not in self._inflight_blocks:
                data = self._pending_data[block_id]
                transcript_ready = bool(data.get("transcript", "").strip())
                if transcript_ready:
                    logger.warning(f"VerdictWorker: Block {block_id} timed out waiting for agents. Triggering fallback.")
                    # Fill missing pieces
                    if "analysis" not in data: data["analysis"] = "[AGENT TIMEOUT: Semantic analysis failed or was slow]"
                    if "research" not in data: data["research"] = "[AGENT TIMEOUT: Research retrieval failed or was slow]"
                    if "skepticism" not in data: data["skepticism"] = "[AGENT TIMEOUT: Skeptic agent failed or was slow]"
                    
                    self._inflight_blocks.add(block_id)
                    await self._run_graph_in_thread(block_id)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"VerdictWorker [Timeout Error] for {block_id}: {e}")
        finally:
            if block_id in self._timeout_tasks:
                del self._timeout_tasks[block_id]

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
        history_context = await self._build_prior_blocks_context(block_id)
        knowledge_snapshot = await self._get_knowledge_snapshot(block_id)
        if block_id in self._pending_data:
            self._pending_data[block_id]["prior_blocks_context"] = history_context
            self._pending_data[block_id]["knowledge_state_json"] = knowledge_snapshot["knowledge_state_json"]
            self._pending_data[block_id]["knowledge_state_version"] = knowledge_snapshot["knowledge_state_version"]
            self._pending_data[block_id]["knowledge_inconsistencies"] = knowledge_snapshot["knowledge_inconsistencies"]

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._issue_verdict_sync, block_id, loop)

    async def _build_prior_blocks_context(self, current_block_id: str) -> str:
        """
        Build a compact, raw cross-block context from recent block history.
        Uses last 8 blocks (excluding current block) so contradictions can be detected
        even if memory reflection omitted a detail.
        """
        try:
            history_blocks = await self._redis.lrange("block_history", 0, 20)
            if not history_blocks:
                return "No prior blocks available."

            snippets = []
            for block_json in history_blocks:
                try:
                    payload = json.loads(block_json)
                except Exception:
                    continue

                block_id = payload.get("block_id")
                if not block_id or block_id == current_block_id:
                    continue

                content = (payload.get("content") or "").strip()
                if not content:
                    continue

                compact = content[:700]
                snippets.append(f"[{block_id}]\n{compact}")
                if len(snippets) >= 8:
                    break

            if not snippets:
                return "No prior blocks available."

            return "\n\n---\n\n".join(reversed(snippets))
        except Exception as e:
            logger.warning(f"VerdictWorker: Failed to build prior block context for {current_block_id}: {e}")
            return "No prior blocks available."

    async def _get_knowledge_snapshot(self, block_id: str):
        fallback = {
            "knowledge_state_json": "{}",
            "knowledge_state_version": 0,
            "knowledge_inconsistencies": [],
        }
        try:
            by_block_key = f"agentic:knowledge_state:block:{block_id}"
            raw = await self._redis.get(by_block_key)
            if not raw:
                raw = await self._redis.get("agentic:knowledge_state_latest")
            if not raw:
                return fallback

            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                return fallback

            return {
                "knowledge_state_json": json.dumps(parsed, ensure_ascii=True),
                "knowledge_state_version": int(parsed.get("version", 0)),
                "knowledge_inconsistencies": parsed.get("inconsistencies", []) if isinstance(parsed.get("inconsistencies", []), list) else [],
            }
        except Exception as e:
            logger.warning(f"VerdictWorker: Failed to fetch knowledge snapshot for {block_id}: {e}")
            return fallback

    def _issue_verdict_sync(self, block_id, loop):
        model_name = "gemini-3.1-flash-lite-preview"
        logger.info(f"VerdictWorker: [AGENT STARTING] block_id={block_id} | model={model_name}")
        
        try:
            data = self._pending_data.pop(block_id, {})

            transcript_text = data.get("transcript", "").strip()
            if not transcript_text:
                logger.warning(f"VerdictWorker: Skipping block {block_id} due to empty transcript.")
                return

            persona, skill = self._get_dynamic_prompts()
            configured_max_iterations = int(os.getenv("CONSENSUS_MAX_ITERATIONS", "4"))

            initial_state = {
                "block_id": block_id,
                "transcript": transcript_text,
                "prior_blocks_context": data.get("prior_blocks_context", "No prior blocks available."),
                "analysis": data.get("analysis", ""),
                "research": data.get("research", ""),
                "skepticism": data.get("skepticism", ""),
                "knowledge_state_json": data.get("knowledge_state_json", "{}"),
                "knowledge_state_version": data.get("knowledge_state_version", 0),
                "knowledge_inconsistencies": data.get("knowledge_inconsistencies", []),
                "current_consensus": "",
                "conflicts": [],
                "new_insights": [],
                "confidence_score": 0.0,
                "accuracy_score": 0.0,
                "completeness_score": 0.0,
                "safety_score": 0.0,
                "target_threshold": 0.0,
                "transcript_quality": 0.0,
                "high_risk_case": False,
                "cross_block_flags": [],
                "cross_block_consistency_score": 1.0,
                "iteration": 1,
                "max_iterations": configured_max_iterations,
                "agent_persona": persona,
                "agent_skill": skill
            }

            # Execute the compiled graph
            final_state = self.graph.invoke(initial_state)
            
            # Format output beautifully for the frontend
            score = final_state.get('confidence_score', 0)
            iters = final_state.get('iteration', 1)
            raw_text = final_state.get('current_consensus', '')
            
            acc = final_state.get('accuracy_score', 0)
            comp = final_state.get('completeness_score', 0)
            safe = final_state.get('safety_score', 0)
            threshold = final_state.get('target_threshold', 0)
            transcript_quality = final_state.get('transcript_quality', 0)
            high_risk_case = final_state.get('high_risk_case', False)
            cross_block_flags = final_state.get('cross_block_flags', []) or []
            cross_block_consistency = final_state.get('cross_block_consistency_score', 1.0)
            knowledge_version = final_state.get('knowledge_state_version', data.get("knowledge_state_version", 0))
            knowledge_inconsistencies = final_state.get('knowledge_inconsistencies', data.get("knowledge_inconsistencies", [])) or []
            knowledge_inconsistency_hits = len(knowledge_inconsistencies)
            cross_block_summary = "; ".join(cross_block_flags) if cross_block_flags else "None detected"
            knowledge_summary = "; ".join(knowledge_inconsistencies[:4]) if knowledge_inconsistencies else "None detected"
            
            verdict_text = (
                f"**Final Confidence Score:** {score:.2f} *(Converged in {iters-1} iterations)*\n\n"
                f"{raw_text}\n\n"
                f"---\n"
                f"**Clinical Audit Breakdown:**\n"
                f"- Accuracy: {acc:.2f} | Completeness: {comp:.2f} | Safety: {safe:.2f}\n"
                f"- Cross-Block Consistency: {cross_block_consistency:.2f}\n"
                f"- Knowledge State Version: {knowledge_version} | Knowledge Inconsistency Hits: {knowledge_inconsistency_hits}\n"
                f"- Target Threshold: {threshold:.2f} | Transcript Quality: {transcript_quality:.2f} | High-Risk Case: {bool(high_risk_case)}\n"
                f"- Cross-Block Flags: {cross_block_summary}\n"
                f"- Knowledge Inconsistencies: {knowledge_summary}"
            )
            
            payload = {
                "block_id": block_id,
                "verdict": verdict_text,
                "metrics": {
                    "accuracy": acc,
                    "completeness": comp,
                    "safety": safe,
                    "final": score,
                    "target_threshold": threshold,
                    "transcript_quality": transcript_quality,
                    "high_risk_case": bool(high_risk_case),
                    "cross_block_flags": cross_block_flags,
                    "cross_block_consistency": cross_block_consistency,
                    "knowledge_state_version": knowledge_version,
                    "knowledge_inconsistency_hits": knowledge_inconsistency_hits,
                    "knowledge_inconsistencies": knowledge_inconsistencies,
                },
                "ts": time.time(),
                "type": "verdict_event"
            }

            # Must run async publish within sync context
            async def _pub():
                await self._redis.publish("block_verdict", json.dumps(payload))
                await self._redis.lpush("verdict_history", json.dumps(payload))
                await self._redis.ltrim("verdict_history", 0, 19)
                logger.info(f"VerdictWorker: [AGENT FINISHED] block_id={block_id}")
            
            asyncio.run_coroutine_threadsafe(_pub(), loop)

        except Exception as e:
            logger.error(f"VerdictWorker [Graph Error]: {e}")
        finally:
            self._inflight_blocks.discard(block_id)

verdict_worker = VerdictWorker()
