import os
import logging

logger = logging.getLogger(__name__)

class PromptManager:
    """
    Manages loading and combining Agent.md and Skill.md prompts.
    """
    def __init__(self, prompts_dir: str = "prompts"):
        # Determine absolute path to prompts directory relative to this file
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.prompts_dir = os.path.join(base_dir, prompts_dir)
        
        self.agent_file = os.path.join(self.prompts_dir, "Agent.md")
        self.skill_file = os.path.join(self.prompts_dir, "Skill.md")

    def _read_file(self, path: str) -> str:
        if not os.path.exists(path):
            logger.warning(f"Prompt file not found: {path}")
            return ""
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read().strip()
        except Exception as e:
            logger.error(f"Error reading prompt file {path}: {e}")
            return ""

    def get_system_instruction(self) -> str:
        """Combines Agent.md and Skill.md into a single system instruction."""
        agent_content = self._read_file(self.agent_file)
        skill_content = self._read_file(self.skill_file)
        
        combined = []
        if agent_content:
            combined.append(agent_content)
        if skill_content:
            combined.append(skill_content)
            
        return "\n\n---\n\n".join(combined)

    def get_analysis_prompt(self, transcript_content: str) -> str:
        """Combines Skill.md with the transcript for analysis worker."""
        skill_content = self._read_file(self.skill_file)
        
        prompt = (
            f"INSTRUCTIONS:\n{skill_content}\n\n"
            f"TRANSCRIPT TO ANALYZE:\n"
            f"{transcript_content}"
        )
        return prompt

    def get_research_prompt(self, analysis_result: str) -> str:
        """Combines Skill.md with the analysis result for research worker."""
        skill_content = self._read_file(self.skill_file)
        
        prompt = (
            f"INSTRUCTIONS:\n{skill_content}\n\n"
            f"ANALYSIS SUMMARY TO RESEARCH:\n"
            f"{analysis_result}"
        )
        return prompt

# Global instance
prompt_manager = PromptManager()
