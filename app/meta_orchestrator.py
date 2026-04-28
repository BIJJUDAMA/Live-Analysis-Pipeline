import os
import logging
import json
import time
import re
from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

class MetaOrchestrator:
    """
    Analyzes a transcript block and dynamically generates Agent.md and Skill.md
    files based on the content detected.
    """
    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        self.client = genai.Client(api_key=self.api_key, http_options={'api_version': 'v1alpha'})
        
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.prompts_dir = os.path.join(base_dir, "prompts")
        self.agent_file = os.path.join(self.prompts_dir, "Agent.md")
        self.skill_file = os.path.join(self.prompts_dir, "Skill.md")
        self._redis = None
        self.memory_key = "agentic:memory_stream"
        self.reflection_key = "agentic:active_reflection"
        self.knowledge_latest_key = "agentic:knowledge_state_latest"

    async def _ensure_redis(self):
        if not self._redis:
            redis_host = os.getenv("REDIS_HOST", "localhost")
            redis_port = os.getenv("REDIS_PORT", "6379")
            redis_url = f"redis://{redis_host}:{redis_port}"
            import redis.asyncio as redis_async
            self._redis = await redis_async.from_url(redis_url, decode_responses=True)

    async def orchestrate_block(self, block_text: str, block_id: str):
        """
        Main entry point: Analyzes the block, stores memory, synthesizing if needed, and writes 'active' prompt files.
        """
        await self._ensure_redis()
        logger.info(f"MetaOrchestrator: Processing {block_id}...")
        
        # Save to memory stream
        await self._redis.rpush(self.memory_key, block_text)
        
        # Get memory length
        memory_length = await self._redis.llen(self.memory_key)
        
        # Every 3 blocks, synthesize a new reflection
        if memory_length > 0 and memory_length % 3 == 0:
            await self._synthesize_reflection()
            
        # Fetch active reflection if it exists
        active_reflection = await self._redis.get(self.reflection_key)
        reflection_context = f"PAST CLINICAL REFLECTION:\n{active_reflection}\n\n" if active_reflection else ""
        recent_blocks_context = await self._get_recent_prior_blocks_context(memory_length)
        knowledge_state_context = await self._get_knowledge_state_context()

        prompt = (
            "You are a Senior Cardiology Professor and Meta-Prompt Engineer. "
            "You are evaluating a clinical case presentation delivered by medical students or residents. "
            "Analyze the following transcript block, the last two prior raw blocks, the structured state-of-knowledge JSON, and ANY past clinical reflections provided. "
            "You must generate three distinct sections: 'AGENT_PERSONA', 'AGENT_SKILL', and 'REASONING'.\n\n"
            "The AGENT_PERSONA must be an expert identity specialized in the specific cardiovascular topic being presented (e.g., Professor of Congenital Heart Disease, Advanced HF Specialist) who will presiding over the student's data.\n"
            "The AGENT_SKILL must define instructions for verifying the student's data, identifying omissions, and providing a superior expert-level synthesis of that transcript block.\n"
            "The REASONING must be a short explanation (1-2 sentences) of why you chose this specific expert persona for the student's presentation.\n"
            "IMPORTANT CONTINUITY RULE: If the current block is a continuation/correction of prior cut-off statements, prioritize the corrected/finalized interpretation and encode this in AGENT_SKILL.\n"
            "Keep the scope strictly confined to expert-level cardiovascular medicine evaluation.\n"
            f"\n{reflection_context}"
            f"{recent_blocks_context}\n"
            f"{knowledge_state_context}\n"
            "CURRENT STUDENT PRESENTATION BLOCK:\n"
            f"{block_text}\n\n"
            "OUTPUT FORMAT:\n"
            "---AGENT_PERSONA---\n[Expert Persona Name]\n"
            "---AGENT_SKILL---\n[Instructions for evaluating the student block]\n"
            "---REASONING---\n[Why this expert was chosen]"
        )

        try:
            response = await self.client.aio.models.generate_content(
                model="gemini-3.1-flash-lite-preview",
                contents=prompt
            )
            
            content = response.text
            await self._update_prompts(content, block_id)
            
        except Exception as e:
            logger.error(f"MetaOrchestrator: Failed to generate prompts: {e}")

    async def _synthesize_reflection(self):
        """Compresses the memory stream into a high-level clinical trajectory."""
        logger.info("MetaOrchestrator: Synthesizing clinical reflection...")
        try:
            blocks = await self._redis.lrange(self.memory_key, 0, -1)
            full_history = "\n---\n".join(blocks)
            
            prompt = (
                "You are a Senior Cardiologist. Review the following chronological sequence of clinical transcript blocks.\n"
                "Write a highly concise 'Clinical Trajectory Reflection' (max 3-4 sentences) summarizing the patient's cardiovascular presentation, progression, and suspected diagnoses so far.\n"
                "\nTRANSCRIPT HISTORY:\n"
                f"{full_history}"
            )
            
            response = await self.client.aio.models.generate_content(
                model="gemini-3.1-flash-lite-preview",
                contents=prompt
            )
            
            reflection = response.text.strip()
            await self._redis.set(self.reflection_key, reflection)
            
            payload = {
                "reflection": reflection,
                "ts": time.time(),
                "type": "reflection_event"
            }
            await self._redis.publish("prompt_updates", json.dumps(payload))
            logger.info("MetaOrchestrator: Clinical reflection synthesized and published.")
            
        except Exception as e:
            logger.error(f"MetaOrchestrator: Failed to synthesize reflection: {e}")

    async def _get_recent_prior_blocks_context(self, memory_length: int) -> str:
        """
        Returns up to the last two raw blocks prior to the current block.
        Memory stream already includes current block (just rpush'd), so we exclude it.
        """
        try:
            if memory_length <= 1:
                return "RECENT RAW CONTEXT:\nNo prior blocks available.\n"

            end_idx = memory_length - 2  # exclude current block at memory_length-1
            start_idx = max(0, end_idx - 1)  # keep up to two prior blocks
            recent_blocks = await self._redis.lrange(self.memory_key, start_idx, end_idx)

            if not recent_blocks:
                return "RECENT RAW CONTEXT:\nNo prior blocks available.\n"

            labeled_blocks = []
            for i, block in enumerate(recent_blocks, start=1):
                labeled_blocks.append(f"PRIOR BLOCK {i}:\n{block}")

            return "RECENT RAW CONTEXT (LAST 2 PRIOR BLOCKS):\n" + "\n\n---\n\n".join(labeled_blocks) + "\n"
        except Exception as e:
            logger.warning(f"MetaOrchestrator: Failed to fetch recent prior blocks: {e}")
            return "RECENT RAW CONTEXT:\nNo prior blocks available.\n"

    async def _get_knowledge_state_context(self) -> str:
        try:
            raw = await self._redis.get(self.knowledge_latest_key)
            if not raw:
                return "STRUCTURED STATE OF KNOWLEDGE (JSON):\n{}\n"
            parsed = json.loads(raw)
            return f"STRUCTURED STATE OF KNOWLEDGE (JSON):\n{json.dumps(parsed, ensure_ascii=True)}\n"
        except Exception as e:
            logger.warning(f"MetaOrchestrator: Failed to fetch knowledge state context: {e}")
            return "STRUCTURED STATE OF KNOWLEDGE (JSON):\n{}\n"

    async def _update_prompts(self, content: str, block_id: str):
        """Parses the meta-response, writes to files, and notifies system."""
        try:
            persona_match = re.search(r"---AGENT_PERSONA---[\n\r]*(.*?)---", content, re.DOTALL | re.IGNORECASE) or re.search(r"---AGENT_PERSONA---[\n\r]*(.*)", content, re.DOTALL | re.IGNORECASE)
            skill_match = re.search(r"---AGENT_SKILL---[\n\r]*(.*?)---", content, re.DOTALL | re.IGNORECASE) or re.search(r"---AGENT_SKILL---[\n\r]*(.*)", content, re.DOTALL | re.IGNORECASE)
            reasoning_match = re.search(r"---REASONING---[\n\r]*(.*?)---", content, re.DOTALL | re.IGNORECASE) or re.search(r"---REASONING---[\n\r]*(.*)", content, re.DOTALL | re.IGNORECASE)

            persona = persona_match.group(1).strip() if persona_match else ""
            skill = skill_match.group(1).strip() if skill_match else ""
            reasoning = reasoning_match.group(1).strip() if reasoning_match else ""

            if persona:
                with open(self.agent_file, "w", encoding="utf-8") as f:
                    f.write(persona)
            if skill:
                with open(self.skill_file, "w", encoding="utf-8") as f:
                    f.write(skill)
            
            if self._redis:
                payload = {
                    "block_id": block_id,
                    "persona": persona,
                    "skill": skill,
                    "reasoning": reasoning,
                    "agent_md": persona,
                    "skill_md": skill,
                    "ts": time.time(),
                    "type": "prompt_update"
                }
                await self._redis.publish("prompt_updates", json.dumps(payload))
                await self._redis.lpush("persona_history", json.dumps(payload))
                await self._redis.ltrim("persona_history", 0, 19)
                logger.info(f"MetaOrchestrator: Prompts updated and history stored for {block_id}.")
                    
        except Exception as e:
            logger.error(f"MetaOrchestrator: Error during update: {e}")

meta_orchestrator = MetaOrchestrator()
