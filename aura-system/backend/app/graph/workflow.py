"""
LangGraph Orchestrator Workflow State Machine
"""

import logging
from typing import Dict, Any, Literal
from langgraph.graph import StateGraph, END
from app.schemas import AuraState, ReliabilityReport, VerificationResult
from app.graph.planner import ClaimPlanner, get_verifiable_claims

logger = logging.getLogger(__name__)


def planner_node(state: AuraState) -> Dict[str, Any]:
    """Node 1: Extract atomic claims with verbatim character spans."""
    planner = ClaimPlanner()
    claims = planner.decompose(state["original_text"])
    return {"claims": claims}


def retrieval_node(state: AuraState) -> Dict[str, Any]:
    """Node 2: Retrieve evidence for verifiable claims (Stub for Dev 2 integration)."""
    verifiable = get_verifiable_claims(state["claims"])
    evidence_map = dict(state.get("evidence", {}))
    
    # Initialize empty evidence list per claim if not present
    for claim in verifiable:
        if claim.id not in evidence_map:
            evidence_map[claim.id] = []
            
    return {"evidence": evidence_map}


def verification_node(state: AuraState) -> Dict[str, Any]:
    """Node 3: Execute specialized verification agents (Stub for Dev 3 integration)."""
    verifications = dict(state.get("verifications", {}))
    verifiable = get_verifiable_claims(state["claims"])
    evidence_map = state.get("evidence", {})

    for claim in verifiable:
        if claim.id not in verifications:
            claim_evidence = evidence_map.get(claim.id, [])
            if not claim_evidence:
                # Zero-evidence guardrail rule: absence of evidence is insufficient_evidence
                verifications[claim.id] = VerificationResult(
                    claim_id=claim.id,
                    agent="fact",
                    verdict="insufficient_evidence",
                    confidence=0.0,
                    evidence_refs=[],
                    rationale="zero_evidence_retrieved",
                )
            else:
                verifications[claim.id] = VerificationResult(
                    claim_id=claim.id,
                    agent="fact",
                    verdict="supported",
                    confidence=0.9,
                    evidence_refs=[e.source_id for e in claim_evidence],
                    rationale="evidence_supports_claim",
                )
    return {"verifications": verifications}


def evaluation_node(state: AuraState) -> Dict[str, Any]:
    """Node 4: Evaluate reliability and increment iteration counter."""
    current_iteration = state.get("iteration", 0) + 1
    verifications = state.get("verifications", {})
    claims = state.get("claims", [])
    
    unresolved = []
    unreliable_count = 0
    
    for claim in claims:
        res = verifications.get(claim.id)
        if not res or res.verdict in ("insufficient_evidence", "n/a"):
            unresolved.append(claim.id)
        elif res.verdict in ("contradicted", "invalid"):
            unreliable_count += 1

    total_claims = len(claims) or 1
    unresolved_ratio = len(unresolved) / total_claims
    
    if unreliable_count > 0:
        bucket = "unreliable"
        score = 0.4
    elif unresolved_ratio > 0.5:
        bucket = "unresolved"
        score = 0.5
    elif unresolved_ratio > 0:
        bucket = "borderline"
        score = 0.7
    else:
        bucket = "reliable"
        score = 0.95

    report = ReliabilityReport(
        score=score,
        bucket=bucket,  # type: ignore
        contributing_agents=["fact"],
    )

    return {
        "iteration": current_iteration,
        "reliability": report,
        "unresolved_claims": unresolved,
    }


def refinement_node(state: AuraState) -> Dict[str, Any]:
    """Node 5: Self-repair unsupported/unreliable claims (Stub for Dev 4 integration)."""
    return {"refined_text": state.get("original_text")}


def should_continue(state: AuraState) -> Literal["refinement", "__end__"]:
    """
    Conditional routing logic:
    - If bucket is 'reliable', terminate.
    - If max_iterations reached, terminate (loop safety cap).
    - Otherwise proceed to refinement pass.
    """
    reliability = state.get("reliability")
    iteration = state.get("iteration", 0)
    max_iterations = state.get("max_iterations", 2)

    if reliability and reliability.bucket == "reliable":
        return END  # type: ignore

    if iteration >= max_iterations:
        logger.info(f"Reached max_iterations cap ({max_iterations}). Terminating workflow.")
        return END  # type: ignore

    return "refinement"


def build_aura_graph() -> StateGraph:
    """Builds and compiles the LangGraph StateGraph workflow."""
    builder = StateGraph(AuraState)

    # Add nodes
    builder.add_node("planner", planner_node)
    builder.add_node("retrieval", retrieval_node)
    builder.add_node("verification", verification_node)
    builder.add_node("evaluation", evaluation_node)
    builder.add_node("refinement", refinement_node)

    # Set entry point
    builder.set_entry_point("planner")

    # Add standard edges
    builder.add_edge("planner", "retrieval")
    builder.add_edge("retrieval", "verification")
    builder.add_edge("verification", "evaluation")

    # Add conditional edge from evaluation
    builder.add_conditional_edges(
        "evaluation",
        should_continue,
        {
            "refinement": "refinement",
            END: END,
        },
    )

    # Refinement routes back to verification for re-check pass
    builder.add_edge("refinement", "verification")

    return builder.compile()
