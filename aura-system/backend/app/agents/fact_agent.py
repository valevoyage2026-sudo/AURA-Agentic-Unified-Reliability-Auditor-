"""
Fact Verification Agent for AURA pipeline.
Determines whether a claim is supported, contradicted, or unsupported by retrieved evidence.
Enforces guardrails from AGENTS.md §4.
"""

from typing import List
from app.agents.base import BaseVerificationAgent
from app.agents.skills import check_entailment, deterministic_check, rerank_evidence_bge
from app.schemas.schemas import Claim, Evidence, VerificationResult

RERANK_CONFIDENCE_LOW = 0.45
RERANK_CONFIDENCE_HIGH = 0.65


class FactVerificationAgent(BaseVerificationAgent):
    """
    Fact Verification Agent.
    Evaluates factual atomic/compound claims against retrieved vector/graph evidence.
    """

    def __init__(self, model_name: str = "fixed-v1"):
        super().__init__(agent_name="fact", model_name=model_name)

    def run(self, claim: Claim, evidence: List[Evidence]) -> VerificationResult:
        """
        Runs factual verification on claim using retrieved evidence.
        """
        try:
            # Guardrail 1: Empty evidence list -> MUST return insufficient_evidence, NEVER contradicted.
            if not evidence:
                return VerificationResult(
                    claim_id=claim.id,
                    agent="fact",
                    verdict="insufficient_evidence",
                    confidence=0.0,
                    evidence_refs=[],
                    rationale="Insufficient evidence: No retrieved evidence available to verify claim."
                )

            # Perform evidence-bound entailment check
            verdict, confidence, evidence_refs, rationale = check_entailment(claim.text, evidence)

            # Borderline confidence band [0.45, 0.65]: rerank existing evidence and re-assess
            if RERANK_CONFIDENCE_LOW <= confidence <= RERANK_CONFIDENCE_HIGH:
                try:
                    reranked_evidence = rerank_evidence_bge(claim.text, evidence)
                    if reranked_evidence and reranked_evidence != evidence:
                        verdict, confidence, evidence_refs, rationale = check_entailment(
                            claim.text, reranked_evidence
                        )
                except Exception:
                    # Retain original verification result if optional reranker is unavailable or fails
                    pass

            # Deterministic numeric/unit check: the LLM may not keep a "supported" the numbers contradict
            verdict, note = deterministic_check(claim.text, verdict, evidence)
            if note:
                rationale = f"{note} (LLM said: {rationale})"
                confidence = min(confidence, 0.5) if verdict == "insufficient_evidence" else max(confidence, 0.9)

            # Guardrail 2: rationale must cite specific evidence_refs if refs are present
            if evidence_refs and not any(ref in rationale for ref in evidence_refs):
                rationale = f"{rationale} (Evidence refs: {', '.join(evidence_refs)})"

            return VerificationResult(
                claim_id=claim.id,
                agent="fact",
                verdict=verdict,
                confidence=confidence,
                evidence_refs=evidence_refs,
                rationale=rationale
            )

        except Exception as err:
            # Fallback mode on malformed execution
            return VerificationResult(
                claim_id=claim.id,
                agent="fact",
                verdict="insufficient_evidence",
                confidence=0.0,
                evidence_refs=[],
                rationale=f"verification_error: {str(err)}"
            )
