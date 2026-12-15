"""
LangGraph StateGraph Workflow for AURA pipeline.
Implements:
- Audit-only mode (document auditing); generate-and-audit was removed in v1
- All Verification Agents: FactVerificationAgent, CitationVerificationAgent, ContradictionAgent
- Bounded re-check loops, zero-evidence short-circuiting, self-repair, and response generation
Enforces guardrails from AGENTS.md §1, §4, §5, §6, §8, §9 and Architecture.md §3.1.
"""

import functools
import logging
import time
from collections import Counter
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Union
from langgraph.graph import StateGraph, START, END

from app.schemas.schemas import AuraState, Claim, Evidence, VerificationResult, ReliabilityReport
from app.graph.planner import decompose_claims
from app.graph.evaluator import evaluate_node, route_after_evaluate
from app.graph.repair import repair_node, route_after_repair
from app.agents.fact_agent import FactVerificationAgent
from app.agents.citation_agent import CitationVerificationAgent
from app.agents.logic_agent import ContradictionAgent
from app.agents.evaluator_agent import EvaluatorAgent
from app.agents.self_repair import SelfRepairAgent
from app.agents.response_generator import ResponseGenerator

try:
    from app.retrieval.hybrid_retriever import HybridRetriever
except ImportError:
    # Fallback placeholder if retrieval dependencies (fastembed) are not present in test environment
    class HybridRetriever:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass

        def retrieve(self, query_text: str, **kwargs) -> Dict[str, Any]:
            return {"evidence": [], "partial_retrieval": True}


logger = logging.getLogger(__name__)


def _step_summary(update: Any) -> Dict[str, Any]:
    """Counts and ids only. Claim text and evidence text never go into the audit log."""
    if not isinstance(update, dict):
        return {}
    out: Dict[str, Any] = {}
    if update.get("claims") is not None:
        out["claims"] = len(update["claims"])
        out["claim_types"] = dict(Counter(_get_val(c, "type") for c in update["claims"]))
    if isinstance(update.get("evidence"), dict):
        counts = [len(v) for v in update["evidence"].values()]
        out["evidence_items"] = sum(counts)
        out["claims_without_evidence"] = sum(1 for c in counts if c == 0)
    if isinstance(update.get("verifications"), dict):
        out["verdicts"] = dict(Counter(_get_val(v, "verdict") for v in update["verifications"].values()))
    if update.get("reliability") is not None:
        out["reliability_score"] = _get_val(update["reliability"], "score")
        out["reliability_bucket"] = _get_val(update["reliability"], "bucket")
    if update.get("unresolved_claims") is not None:
        out["unresolved_claims"] = len(update["unresolved_claims"])
    if update.get("edits") is not None:
        out["edits"] = len(update["edits"])
    if update.get("iteration") is not None:
        out["iteration"] = update["iteration"]
    return out


def _record_step(state: Any, event_type: str, payload: Dict[str, Any]) -> None:
    """Persists one pipeline transition. Logging must never break the pipeline."""
    trace_id = _get_val(state, "trace_id", "")
    if not trace_id:
        return
    try:
        from app.db.session import SessionLocal
        from app.db.crud import log_trace
        db = SessionLocal()
        try:
            log_trace(db, trace_id, event_type, {**payload, "org_id": _get_val(state, "org_id", "")})
        finally:
            db.close()
    except Exception as err:
        logger.warning(f"Could not record {event_type} for {trace_id}: {err}")


def logged_step(name: str, fn: Callable) -> Callable:
    """Wraps a pipeline node so each run, its outcome and its duration are written to the audit log."""
    @functools.wraps(fn)
    def wrapper(state):
        started = time.perf_counter()
        try:
            update = fn(state)
        except Exception as err:
            _record_step(state, "STEP_FAILED", {
                "step": name, "error_type": type(err).__name__,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            })
            raise
        _record_step(state, "STEP_COMPLETED", {
            "step": name, "duration_ms": round((time.perf_counter() - started) * 1000, 1), **_step_summary(update),
        })
        return update
    return wrapper


def _get_val(state: Any, key: str, default: Any = None) -> Any:
    """Helper to read property from either dict/TypedDict or Pydantic BaseModel."""
    if isinstance(state, dict):
        return state.get(key, default)
    return getattr(state, key, default)


def plan_node(state: AuraState) -> Dict[str, Any]:
    """
    Plan Node: Decomposes original_text into atomic typed claims.
    """
    claims = decompose_claims(state.original_text)
    return {"claims": claims}


def _policy_library():
    """Lazy import: the compliance service imports this package, so a top-level import would be circular."""
    from app.core.compliance_service import compliance_service
    return compliance_service


def retrieve_node(state: AuraState) -> Dict[str, Any]:
    """
    Retrieve Node: Fetches evidence for each claim using HybridRetriever.
    """
    retriever = HybridRetriever()
    evidence_map: Dict[str, List[Evidence]] = {}

    for claim in state.claims:
        res = retriever.retrieve(query_text=claim.text, org_id=state.org_id)
        evidence_list = list(res.get("evidence", []))
        # The organization's own policy library (empty when org_id is empty).
        evidence_list.extend(_policy_library().find_policy_evidence(claim.text, state.org_id))
        evidence_map[claim.id] = evidence_list

    return {"evidence": evidence_map}


def check_evidence_availability(state: AuraState) -> str:
    """
    Conditional edge: Checks if any evidence was retrieved across all claims.
    If zero evidence across all claims -> short_circuit directly to unresolved.
    """
    if not state.claims:
        return "zero_evidence"

    total_evidence_count = sum(len(evs) for evs in state.evidence.values())
    if total_evidence_count == 0:
        return "zero_evidence"

    return "has_evidence"


def short_circuit_node(state: AuraState) -> Dict[str, Any]:
    """
    Short Circuit Node: Bypasses LLM verification when zero evidence exists across all claims.
    Marks all claims as insufficient_evidence and overall reliability as unresolved.
    """
    verification_map: Dict[str, VerificationResult] = {}
    unresolved_ids = []
    for claim in state.claims:
        key = f"{claim.id}_fact"
        verification_map[key] = VerificationResult(
            claim_id=claim.id,
            agent="fact",
            verdict="insufficient_evidence",
            confidence=0.0,
            evidence_refs=[],
            rationale="Zero evidence retrieved across all sources (short-circuit)."
        )
        unresolved_ids.append(claim.id)

    report = ReliabilityReport(
        score=0.0,
        bucket="unresolved",
        contributing_agents=["fact"]
    )
    return {
        "verifications": verification_map,
        "reliability": report,
        "unresolved_claims": unresolved_ids,
    }


def verify_node(state: AuraState) -> Dict[str, Any]:
    """
    Verify Node: Evaluates claims against retrieved evidence using specific agents.
    Invokes FactVerificationAgent, CitationVerificationAgent, and ContradictionAgent (AGENTS.md §4, §5, §6).
    Skips subjective and unverifiable claims.
    """
    verification_map: Dict[str, VerificationResult] = {}
    fact_agent = FactVerificationAgent()
    citation_agent = CitationVerificationAgent()
    contradiction_agent = ContradictionAgent()

    # 1. Claim-level checks against evidence
    for claim in state.claims:
        ev_list = state.evidence.get(claim.id, [])
        if claim.type == "citation":
            result = citation_agent.execute(claim, ev_list)
            key = f"{claim.id}_{result.agent}"
            verification_map[key] = result
        elif claim.type in ("factual-atomic", "factual-compound"):
            result = fact_agent.execute(claim, ev_list)
            key = f"{claim.id}_{result.agent}"
            verification_map[key] = result

            # Contradiction check: claim vs evidence numeric/date/logical conflicts
            if ev_list:
                c_res = contradiction_agent.execute(claim, ev_list)
                if c_res.verdict == "contradicted":
                    verification_map[f"{claim.id}_{c_res.agent}"] = c_res
        elif claim.type in ("subjective", "unverifiable"):
            continue

    # 2. Relational pairwise contradiction check across all claims in set (AGENTS.md §6)
    if len(state.claims) > 1:
        for i in range(len(state.claims)):
            for j in range(i + 1, len(state.claims)):
                pair_res = contradiction_agent.run_pair_check(state.claims[i], state.claims[j])
                if pair_res:
                    verification_map[f"{state.claims[i].id}_{state.claims[j].id}_contradiction"] = pair_res

    return {"verifications": verification_map}


def response_node(state: AuraState) -> Dict[str, Any]:
    """
    Response Node: Produces final user-facing text plus visible reliability summary
    and annotations, ensuring caveats are never stripped (AGENTS.md §9).
    """
    generator = ResponseGenerator()
    refined = state.refined_text or state.original_text
    response_payload = generator.generate_response(
        state=state,
        refined_text=refined,
        edits=state.edits
    )

    response_payload["mode"] = state.mode

    return {
        "final_response": response_payload,
        "refined_text": refined
    }


# ==============================================================================
# LangGraph Workflow Definition & Compilation
# ==============================================================================

workflow = StateGraph(AuraState)

# Register Nodes
workflow.add_node("plan", logged_step("plan", plan_node))
workflow.add_node("retrieve", logged_step("retrieve", retrieve_node))
workflow.add_node("short_circuit", logged_step("short_circuit", short_circuit_node))
workflow.add_node("verify", logged_step("verify", verify_node))
workflow.add_node("evaluate", logged_step("evaluate", evaluate_node))
workflow.add_node("repair", logged_step("repair", repair_node))
workflow.add_node("response", logged_step("response", response_node))

# Linear entry edges: START -> plan -> retrieve
workflow.add_edge(START, "plan")
workflow.add_edge("plan", "retrieve")

# Conditional edge after retrieval: zero-evidence short-circuit vs verification
workflow.add_conditional_edges(
    "retrieve",
    check_evidence_availability,
    {
        "zero_evidence": "short_circuit",
        "has_evidence": "verify"
    }
)

# Verify proceeds to evaluate
workflow.add_edge("verify", "evaluate")

# Route after short-circuit: repair hedges unverified claims, or goes to response if capped
workflow.add_conditional_edges(
    "short_circuit",
    route_after_evaluate,
    {
        "to_repair": "repair",
        "to_response": "response"
    }
)

# Route after evaluation: reliable routes to response, unreliable/borderline routes to repair
workflow.add_conditional_edges(
    "evaluate",
    route_after_evaluate,
    {
        "to_repair": "repair",
        "to_response": "response"
    }
)

# Route after repair: loop back to plan for re-check if within iteration cap, else response
workflow.add_conditional_edges(
    "repair",
    route_after_repair,
    {
        "to_recheck": "plan",
        "to_response": "response"
    }
)

# Terminal edge
workflow.add_edge("response", END)

# Compiled LangGraph state machine
app_graph = workflow.compile()


def build_aura_graph():
    """Backward compatibility accessor for app_graph."""
    return app_graph


NODE_TO_STAGE: Dict[str, str] = {
    "plan": "planning",
    "retrieve": "retrieving",
    "short_circuit": "evaluating",
    "verify": "verifying",
    "evaluate": "evaluating",
    "repair": "repairing",
    "response": "completed",
}


def _serialize_stage_update(node_name: str, update: Any) -> Dict[str, Any]:
    """Serialize a LangGraph node update into a JSON-safe stage/claim payload."""
    if not isinstance(update, dict):
        return {}

    payload: Dict[str, Any] = {}
    if "claims" in update and update["claims"] is not None:
        payload["claims"] = [
            {
                "id": _get_val(c, "id"),
                "text": _get_val(c, "text"),
                "type": _get_val(c, "type"),
            }
            for c in update["claims"]
        ]
    if "evidence" in update and isinstance(update["evidence"], dict):
        payload["evidence_counts"] = {
            cid: len(evs) for cid, evs in update["evidence"].items()
        }
    if "verifications" in update and isinstance(update["verifications"], dict):
        payload["verifications"] = {
            key: {
                "claim_id": _get_val(res, "claim_id"),
                "agent": _get_val(res, "agent"),
                "verdict": _get_val(res, "verdict"),
                "confidence": _get_val(res, "confidence"),
            }
            for key, res in update["verifications"].items()
        }
    if "reliability" in update and update["reliability"] is not None:
        rel = update["reliability"]
        payload["reliability"] = {
            "score": _get_val(rel, "score"),
            "bucket": _get_val(rel, "bucket"),
        }
    if "edits" in update and update["edits"] is not None:
        payload["edits_count"] = len(update["edits"])
    if "final_response" in update and update["final_response"] is not None:
        payload["final_response"] = update["final_response"]
    if "iteration" in update and update["iteration"] is not None:
        payload["iteration"] = update["iteration"]

    return payload


async def stream_aura_events(
    initial_state: Union[AuraState, Dict[str, Any]],
    graph: Any = None,
) -> AsyncIterator[Dict[str, Any]]:
    """
    Asynchronous streaming state generator (DEV1-R1).
    Yields structured stage/claim progress events across:
    planning, retrieving, verifying, evaluating, repairing, completed.
    """
    target_graph = graph or app_graph
    trace_id = _get_val(initial_state, "trace_id", "")
    iteration = _get_val(initial_state, "iteration", 0)
    emitted_completed = False

    if hasattr(target_graph, "astream"):
        async for chunk in target_graph.astream(initial_state, stream_mode="updates"):
            if not isinstance(chunk, dict):
                continue
            for node_name, update in chunk.items():
                stage = NODE_TO_STAGE.get(node_name, node_name)
                if isinstance(update, dict) and "iteration" in update:
                    iteration = update["iteration"]
                data = _serialize_stage_update(node_name, update)
                if stage == "completed":
                    emitted_completed = True
                yield {
                    "event": "completed" if stage == "completed" else "stage_update",
                    "stage": stage,
                    "node": node_name,
                    "trace_id": trace_id,
                    "iteration": iteration,
                    "data": data,
                }
    else:
        final_state = target_graph.invoke(initial_state)
        yield {
            "event": "completed",
            "stage": "completed",
            "node": "response",
            "trace_id": trace_id,
            "iteration": _get_val(final_state, "iteration", iteration),
            "data": _serialize_stage_update("response", final_state),
        }
        emitted_completed = True

    if not emitted_completed:
        yield {
            "event": "completed",
            "stage": "completed",
            "node": "response",
            "trace_id": trace_id,
            "iteration": iteration,
            "data": {},
        }
