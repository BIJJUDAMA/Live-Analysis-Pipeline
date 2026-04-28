import os
import logging
import re
from typing import TypedDict, List, Dict, Any, Annotated
import operator
from pydantic import BaseModel, Field
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.graph import StateGraph, START, END

logger = logging.getLogger(__name__)

SCORING_MODE = os.getenv("SCORING_MODE", "realworld").strip().lower()
STRICT_MODE = SCORING_MODE == "strict"
BASE_THRESHOLD = float(os.getenv("CONSENSUS_BASE_THRESHOLD", "0.85"))
MIN_THRESHOLD = float(os.getenv("CONSENSUS_MIN_THRESHOLD", "0.70"))
MAX_THRESHOLD = float(os.getenv("CONSENSUS_MAX_THRESHOLD", "0.85"))

# --- State Definition ---
class ConsensusState(TypedDict):
    block_id: str
    transcript: str          
    prior_blocks_context: str
    knowledge_state_json: str
    knowledge_state_version: int
    knowledge_inconsistencies: List[str]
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
    target_threshold: float
    transcript_quality: float
    high_risk_case: bool
    cross_block_flags: List[str]
    cross_block_consistency_score: float
    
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


def _clamp_01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _derive_transcript_quality(transcript: str) -> Dict[str, Any]:
    text = (transcript or "").strip()
    length = len(text)
    numeric_mentions = len(re.findall(r"\b\d+(?:\.\d+)?\b", text))
    # Generic clinical measurements: things with units or specific clinical formats
    clinical_mentions = len(re.findall(r"\b\d+(?:\s?)(mg|mcg|ml|kg|%|mmhg|bpm|/|:)\b", text, flags=re.IGNORECASE))

    high_risk_terms = bool(
        re.search(
            r"\b(stemi|nstemi|shock|cardiac arrest|ventricular tachycardia|vt|vf|asystole|hypotension|syncope)\b",
            text,
            flags=re.IGNORECASE,
        )
    )

    quality = 0.0
    quality += min(1.0, length / 700.0) * 0.55
    quality += min(1.0, numeric_mentions / 10.0) * 0.25
    quality += min(1.0, clinical_mentions / 5.0) * 0.20

    return {
        "length": length,
        "numeric_mentions": numeric_mentions,
        "clinical_mentions": clinical_mentions,
        "quality_score": _clamp_01(quality),
        "high_risk_terms": high_risk_terms,
    }


def _compute_dynamic_threshold(state: ConsensusState) -> float:
    if STRICT_MODE:
        return _clamp_01(BASE_THRESHOLD)

    quality = _derive_transcript_quality(state.get("transcript", ""))
    threshold = MAX_THRESHOLD - (1.0 - quality["quality_score"]) * 0.15

    # Keep a tighter gate for higher-risk scenarios.
    if quality["high_risk_terms"]:
        threshold += 0.03

    return max(MIN_THRESHOLD, min(MAX_THRESHOLD, threshold))


def _detect_allergy_contradictions(prior_blocks_context: str, current_text: str) -> List[str]:
    prior = (prior_blocks_context or "").lower()
    current = (current_text or "").lower()
    flags: List[str] = []

    no_allergy_prior = bool(re.search(r"\b(no known allergies|nkda|no allergies|denies allergies)\b", prior))
    has_allergy_prior = bool(re.search(r"\b(allergic to|allergy to)\b", prior))

    no_allergy_current = bool(re.search(r"\b(no known allergies|nkda|no allergies|denies allergies)\b", current))
    has_allergy_current = bool(re.search(r"\b(allergic to|allergy to)\b", current))

    if no_allergy_prior and has_allergy_current:
        flags.append("Cross-block allergy contradiction: prior block indicated no allergies, current block indicates an allergy.")
    if has_allergy_prior and no_allergy_current:
        flags.append("Cross-block allergy contradiction: prior block indicated an allergy, current block indicates no allergies.")

    return flags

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
        f"for this time block. Do not miss any details.\n"
        f"Maintain cross-block consistency where possible and explicitly call out genuine contradictions.\n\n"
        f"TRANSCRIPT:\n{state['transcript']}\n\n"
        f"PRIOR BLOCKS CONTEXT:\n{state['prior_blocks_context']}\n\n"
        f"ANALYSIS:\n{state['analysis']}\n\n"
        f"RESEARCH:\n{state['research']}"
    )
    
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=content)
    ]
    
    response = llm.invoke(messages)
    
    return {"current_consensus": response.content}

def safety_critic_node(state: ConsensusState):
    logger.info(f"[{state['block_id']}] Graph: Running Safety Critic Node")
    llm = get_llm().with_structured_output(CriticOutput)
    
    system_prompt = f"{state['agent_persona']}\n\nROLE: You are the SAFETY CRITIC AGENT."
    content = (
        f"CRITICAL MISSION: Find life-threatening safety risks, drug contraindications, or dosage errors.\n\n"
        f"CURRENT CONSENSUS:\n{state['current_consensus']}\n\n"
        f"RAW TRANSCRIPT:\n{state['transcript']}"
    )
    
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=content)]
    try:
        response: CriticOutput = llm.invoke(messages)
        return {"conflicts": [f"[SAFETY] {c}" for c in response.criticisms]}
    except Exception as e:
        logger.error(f"Safety Critic error: {e}")
        return {"conflicts": []}

def accuracy_critic_node(state: ConsensusState):
    logger.info(f"[{state['block_id']}] Graph: Running Accuracy Critic Node")
    llm = get_llm().with_structured_output(CriticOutput)
    
    system_prompt = f"{state['agent_persona']}\n\nROLE: You are the ACCURACY CRITIC AGENT."
    content = (
        f"CRITICAL MISSION: Verify every fact against the transcript. Find hallucinations or omissions.\n\n"
        f"CURRENT CONSENSUS:\n{state['current_consensus']}\n\n"
        f"RAW TRANSCRIPT:\n{state['transcript']}"
    )
    
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=content)]
    try:
        response: CriticOutput = llm.invoke(messages)
        return {"conflicts": [f"[ACCURACY] {c}" for c in response.criticisms]}
    except Exception as e:
        logger.error(f"Accuracy Critic error: {e}")
        return {"conflicts": []}

def continuity_critic_node(state: ConsensusState):
    logger.info(f"[{state['block_id']}] Graph: Running Continuity Critic Node")
    llm = get_llm().with_structured_output(CriticOutput)
    
    system_prompt = f"{state['agent_persona']}\n\nROLE: You are the CONTINUITY CRITIC AGENT."
    content = (
        f"CRITICAL MISSION: Check against prior session context and skepticism.\n\n"
        f"CURRENT CONSENSUS:\n{state['current_consensus']}\n\n"
        f"PRIOR BLOCKS CONTEXT:\n{state['prior_blocks_context']}\n\n"
        f"INITIAL SKEPTICISM:\n{state['skepticism']}"
    )
    
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=content)]
    try:
        response: CriticOutput = llm.invoke(messages)
        return {"conflicts": [f"[CONTINUITY] {c}" for c in response.criticisms]}
    except Exception as e:
        logger.error(f"Continuity Critic error: {e}")
        return {"conflicts": []}

def refiner_node(state: ConsensusState):
    logger.info(f"[{state['block_id']}] Graph: Running Refiner Node (Iter {state['iteration']})")
    llm = get_llm().with_structured_output(RefinerOutput)
    
    system_prompt = f"{state['agent_persona']}\n\n{state['agent_skill']}\n\nROLE: You are the REFINER AGENT."
    
    recent_conflicts = "\n".join([f"- {c}" for c in state['conflicts']])
    
    content = (
        f"You must refine the CURRENT CONSENSUS to resolve the IDENTIFIED CONFLICTS from parallel critics.\n\n"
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
            "conflicts": [] # Clear conflicts for next iteration
        }
    except Exception as e:
        logger.error(f"Refiner parse error: {e}")
        return {"conflicts": []}

def judge_node(state: ConsensusState):
    logger.info(f"[{state['block_id']}] Graph: Running Judge Node (Iter {state['iteration']})")
    llm = get_llm().with_structured_output(JudgeOutput)
    
    transcript_quality = _derive_transcript_quality(state.get("transcript", ""))
    threshold_hint = _compute_dynamic_threshold(state)
    allergy_flags = _detect_allergy_contradictions(
        state.get("prior_blocks_context", ""),
        f"{state.get('transcript', '')}\n{state.get('current_consensus', '')}",
    )
    incoming_knowledge_flags = state.get("knowledge_inconsistencies", []) or []

    system_prompt = (
        f"{state['agent_persona']}\n\n{state['agent_skill']}\n\n"
        "ROLE: You are the CLINICAL AUDITOR. Score the consensus based on Safety, Accuracy, and Completeness."
    )
    
    content = (
        f"Perform a {SCORING_MODE} clinical audit.\n\n"
        f"CURRENT CONSENSUS:\n{state['current_consensus']}\n\n"
        f"RAW TRANSCRIPT:\n{state['transcript']}"
    )
    
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=content)]
    
    try:
        response: JudgeOutput = llm.invoke(messages)
        final_score = (response.safety_score * 0.3) + (response.accuracy_score * 0.5) + (response.completeness_score * 0.2)
        
        return {
            "confidence_score": final_score,
            "accuracy_score": response.accuracy_score,
            "completeness_score": response.completeness_score,
            "safety_score": response.safety_score,
            "target_threshold": threshold_hint,
            "transcript_quality": transcript_quality["quality_score"],
            "high_risk_case": transcript_quality["high_risk_terms"],
            "cross_block_flags": list(set(allergy_flags)),
            "iteration": state['iteration'] + 1,
            "is_converged": response.is_converged
        }
    except Exception:
        return {"iteration": state['iteration'] + 1}

# --- Routing ---

def route_consensus(state: ConsensusState):
    target_threshold = state.get("target_threshold") or 0.85
    if state['confidence_score'] >= target_threshold or state['iteration'] >= state['max_iterations']:
        return END
    return "safety_critic" # Loop back to parallel critics

# --- Build the Graph ---

def build_consensus_graph():
    workflow = StateGraph(ConsensusState)
    
    workflow.add_node("explorer", explorer_node)
    workflow.add_node("safety_critic", safety_critic_node)
    workflow.add_node("accuracy_critic", accuracy_critic_node)
    workflow.add_node("continuity_critic", continuity_critic_node)
    workflow.add_node("refiner", refiner_node)
    workflow.add_node("judge", judge_node)
    
    workflow.add_edge(START, "explorer")
    
    # Parallel Fan-out
    workflow.add_edge("explorer", "safety_critic")
    workflow.add_edge("explorer", "accuracy_critic")
    workflow.add_edge("explorer", "continuity_critic")
    
    # Fan-in
    workflow.add_edge("safety_critic", "refiner")
    workflow.add_edge("accuracy_critic", "refiner")
    workflow.add_edge("continuity_critic", "refiner")
    
    workflow.add_edge("refiner", "judge")
    workflow.add_conditional_edges("judge", route_consensus, ["safety_critic", "accuracy_critic", "continuity_critic", END])
    
    return workflow.compile()
