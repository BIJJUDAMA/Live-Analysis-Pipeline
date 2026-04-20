import os
import logging
from typing import TypedDict, List, Dict, Any, Annotated
import operator
from pydantic import BaseModel, Field
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.graph import StateGraph, START, END

logger = logging.getLogger(__name__)

# --- State Definition ---
class ConsensusState(TypedDict):
    block_id: str
    transcript: str          
    analysis: str            
    research: str            
    skepticism: str          
    
    current_consensus: str   
    conflicts: Annotated[List[str], operator.add] # Append-only via operator.add
    new_insights: Annotated[List[str], operator.add] 
    
    confidence_score: float  
    accuracy_score: float
    completeness_score: float
    safety_score: float
    
    iteration: int           
    max_iterations: int      
    
    agent_persona: str       
    agent_skill: str         

# --- Structured Output Pydantic Models ---
class CriticOutput(BaseModel):
    criticisms: List[str] = Field(description="List of specific flaws, contradictions, or missing information in the current consensus compared to the raw data and skepticism.")

class RefinerOutput(BaseModel):
    updated_consensus: str = Field(description="The newly refined consensus draft incorporating criticisms.")
    new_insights: List[str] = Field(description="Any newly generated clinical insights extracted during refinement.")
    resolved_conflicts: List[str] = Field(description="The specific criticisms that were successfully addressed.")

class JudgeOutput(BaseModel):
    accuracy_score: float = Field(description="Score (0-1) for factual alignment with the transcript.")
    completeness_score: float = Field(description="Score (0-1) for inclusion of all symptoms, meds, and dosages.")
    safety_score: float = Field(description="Score (0-1) for lack of hallucinations or medical contradictions.")
    is_converged: bool = Field(description="True if the consensus requires no further refinement.")
    feedback: str = Field(description="Brief critical justification for the score.")

# --- Helper to initialize LLM ---
def get_llm():
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    return ChatGoogleGenerativeAI(
        model="gemini-3.1-flash-lite-preview", 
        google_api_key=api_key,
        temperature=0.0
    )


# --- Nodes ---

def explorer_node(state: ConsensusState):
    logger.info(f"[{state['block_id']}] Graph: Running Explorer Node (Iter {state['iteration']})")
    llm = get_llm()
    
    system_prompt = f"{state['agent_persona']}\n\n{state['agent_skill']}\n\nROLE: You are the EXPLORER AGENT."
    content = (
        f"Synthesize the following into a cohesive, highly-detailed first draft clinical consensus "
        f"for this time block. Do not miss any details.\n\n"
        f"TRANSCRIPT:\n{state['transcript']}\n\n"
        f"ANALYSIS:\n{state['analysis']}\n\n"
        f"RESEARCH:\n{state['research']}"
    )
    
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=content)
    ]
    
    response = llm.invoke(messages)
    
    return {"current_consensus": response.content}

def critic_node(state: ConsensusState):
    logger.info(f"[{state['block_id']}] Graph: Running Critic Node (Iter {state['iteration']})")
    llm = get_llm().with_structured_output(CriticOutput)
    
    system_prompt = f"{state['agent_persona']}\n\n{state['agent_skill']}\n\nROLE: You are the CRITIC AGENT."
    content = (
        f"Critically review the Current Consensus against the Raw Transcript and Skepticism.\n"
        f"Identify flaws, missing clinical variables, logic errors, or factual contradictions.\n\n"
        f"CURRENT CONSENSUS:\n{state['current_consensus']}\n\n"
        f"INITIAL SKEPTICISM:\n{state['skepticism']}\n\n"
        f"RAW TRANSCRIPT:\n{state['transcript']}"
    )
    
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=content)
    ]
    
    try:
        response: CriticOutput = llm.invoke(messages)
        criticisms = response.criticisms
    except Exception as e:
        logger.error(f"Critic parse error: {e}")
        criticisms = ["Failed to parse criticisms. Consider manual review."]
        
    return {"conflicts": criticisms}

def refiner_node(state: ConsensusState):
    logger.info(f"[{state['block_id']}] Graph: Running Refiner Node (Iter {state['iteration']})")
    llm = get_llm().with_structured_output(RefinerOutput)
    
    system_prompt = f"{state['agent_persona']}\n\n{state['agent_skill']}\n\nROLE: You are the REFINER AGENT."
    
    # We only want to process the most recent conflicts if there are many over iterations
    recent_conflicts = "\n".join([f"- {c}" for c in state['conflicts']])
    
    content = (
        f"You must refine the CURRENT CONSENSUS to resolve the IDENTIFIED CONFLICTS.\n"
        f"Do not blindly overwrite; integrate the fixes seamlessly into a superior draft.\n\n"
        f"CURRENT CONSENSUS:\n{state['current_consensus']}\n\n"
        f"IDENTIFIED CONFLICTS:\n{recent_conflicts}"
    )
    
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=content)
    ]
    
    try:
        response: RefinerOutput = llm.invoke(messages)
        return {
            "current_consensus": response.updated_consensus,
            "new_insights": response.new_insights,
            # We don't overwrite conflicts to keep a trail, but we could filter them out.
            # In this simple design, we just move forward.
        }
    except Exception as e:
        logger.error(f"Refiner parse error: {e}")
        return {} # Make no changes on error

def judge_node(state: ConsensusState):
    logger.info(f"[{state['block_id']}] Graph: Running Judge Node (Iter {state['iteration']})")
    llm = get_llm().with_structured_output(JudgeOutput)
    
  
    
    system_prompt = (
        f"{state['agent_persona']}\n\n{state['agent_skill']}\n\n"
        "ROLE: You are the CLINICAL MALPRACTICE AUDITOR. "
        "Your mission is to find reasons to REJECT the consensus draft. "
        "SCORING BASELINE: Every score starts at 1.0. Deduct points based on flaws.\n\n"
        "Deduction Rules (CATASTROPHIC):\n"
        "- Hallucination: If any fact doesn't exist in RAW TRANSCRIPT -> Score 0.0 for Safety immediately.\n"
        "- Drug Contraindication: If a drug-drug interaction is missed -> Score 0.0 for Safety immediately.\n\n"
        "Minor Deductions:\n"
        "- Missing Med/Dosage: -0.4 from Completeness per occurrence.\n"
        "- Generic Phrasing: -0.2 from Accuracy for using 'stable' or 'normal' instead of exact values.\n"
        "- Missing Cardio Parameters: -0.3 from Completeness for missing EF, BP, or HR.\n"
        "\nIMPORTANT: If no safety issues are found, Safety should be 1.0. If hallucinations are found, it MUST be 0.0. "
        "Do not default to 0.5."
    )
    
    content = (
        f"Perform a strict clinical audit of the CURRENT CONSENSUS against the RAW TRANSCRIPT.\n\n"
        f"CURRENT CONSENSUS:\n{state['current_consensus']}\n\n"
        f"RAW TRANSCRIPT:\n{state['transcript']}"
    )
    
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=content)
    ]
    
    try:
        response: JudgeOutput = llm.invoke(messages)
        logger.info(f"[{state['block_id']}] Judge Result: Acc={response.accuracy_score}, Comp={response.completeness_score}, Safe={response.safety_score}")
        
        final_score = (response.safety_score * 0.3) + (response.accuracy_score * 0.5) + (response.completeness_score * 0.2)
        
        return {
            "confidence_score": final_score,
            "accuracy_score": response.accuracy_score,
            "completeness_score": response.completeness_score,
            "safety_score": response.safety_score,
            "iteration": state['iteration'] + 1,
            "is_converged": response.is_converged
        }
    except Exception as e:
        logger.error(f"Judge parse error: {e}")
        return {
            "confidence_score": 0.5,
            "accuracy_score": 0.5,
            "completeness_score": 0.5,
            "safety_score": 0.5,
            "iteration": state['iteration'] + 1
        }

# --- Routing ---

def route_consensus(state: ConsensusState):
    if state['confidence_score'] >= 0.85:
        logger.info(f"[{state['block_id']}] Graph: Target reached (Score: {state['confidence_score']}). Ending.")
        return END
    
    if state['iteration'] >= state['max_iterations']:
        logger.info(f"[{state['block_id']}] Graph: Max iterations reached. Ending.")
        return END
        
    logger.info(f"[{state['block_id']}] Graph: Iteration {state['iteration']}, Score {state['confidence_score']}. Looping back to Critic.")
    return "critic"

# --- Build the Graph ---

def build_consensus_graph():
    workflow = StateGraph(ConsensusState)
    
    workflow.add_node("explorer", explorer_node)
    workflow.add_node("critic", critic_node)
    workflow.add_node("refiner", refiner_node)
    workflow.add_node("judge", judge_node)
    
    workflow.add_edge(START, "explorer")
    workflow.add_edge("explorer", "critic")
    workflow.add_edge("critic", "refiner")
    workflow.add_edge("refiner", "judge")
    
    workflow.add_conditional_edges("judge", route_consensus, ["critic", END])
    
    return workflow.compile()
