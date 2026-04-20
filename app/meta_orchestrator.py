import os
import logging
import json
import time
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

    async def _ensure_redis(self):
        if not self._redis:
            redis_host = os.getenv("REDIS_HOST", "localhost")
            redis_port = os.getenv("REDIS_PORT", "6379")
            redis_url = f"redis://{redis_host}:{redis_port}"
            import redis.asyncio as redis_async
            self._redis = await redis_async.from_url(redis_url, decode_responses=True)

    async def orchestrate_block(self, block_text: str):
        """
        Main entry point: Analyzes the block and writes the 'active' prompt files.
        """
        await self._ensure_redis()
        logger.info("MetaOrchestrator: Analyzing block to generate dynamic prompts...")
        
        prompt = (
            "You are a Meta-Prompt Engineer. Analyze the following transcript block and "
            "generate two distinct sections: 'AGENT_PERSONA' and 'AGENT_SKILL'.\n"
            "The AGENT_PERSONA should define the identity (e.g., Medical Expert, Tech Reviewer).\n"
            "The AGENT_SKILL should define the specific instructions for analyzing THIS block.\n"
            "Be specific to the content (if they talk about medicine, involve medical skills).\n"
            "\nTRANSCRIPT BLOCK:\n"
            f"{block_text}\n\n"
            "OUTPUT FORMAT:\n"
            "---AGENT_PERSONA---\n[Content for Agent.md]\n"
            "---AGENT_SKILL---\n[Content for Skill.md]"
        )

        try:
            response = await self.client.aio.models.generate_content(
                model="gemini-3.1-flash-lite-preview",
                contents=prompt
            )
            
            content = response.text
            await self._update_prompts(content)
            logger.info("MetaOrchestrator: Dynamic prompts updated successfully.")
            
        except Exception as e:
            logger.error(f"MetaOrchestrator: Failed to generate prompts: {e}")

    async def _update_prompts(self, content: str):
        """Parses the meta-response, writes to files, and notifies system."""
        try:
            parts = content.split("---")
            persona = ""
            skill = ""
            
            for part in parts:
                if "AGENT_PERSONA" in part:
                    persona = part.replace("AGENT_PERSONA---", "").strip()
                elif "AGENT_SKILL" in part:
                    skill = part.replace("AGENT_SKILL---", "").strip()

            updated = False
            if persona:
                with open(self.agent_file, "w", encoding="utf-8") as f:
                    f.write(persona)
                updated = True
            if skill:
                with open(self.skill_file, "w", encoding="utf-8") as f:
                    f.write(skill)
                updated = True
            
            if updated and self._redis:
                payload = {
                    "persona": persona,
                    "skill": skill,
                    "ts": time.time(),
                    "type": "prompt_update"
                }
                await self._redis.publish("prompt_updates", json.dumps(payload))
                logger.info("MetaOrchestrator: Published 'prompt_updates' to Redis.")
                    
        except Exception as e:
            logger.error(f"MetaOrchestrator: Error during update: {e}")

meta_orchestrator = MetaOrchestrator()
