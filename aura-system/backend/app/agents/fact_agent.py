"""
Fact Verification Agent for AURA pipeline.
Determines whether a claim is supported, contradicted, or unsupported by retrieved evidence.
Enforces guardrails from AGENTS.md §4.
"""

import re
from typing import List
from app.agents.base import BaseVerificationAgent
from app.agents.skills import check_entailment, deterministic_check, rerank_evidence_bge
from app.schemas.schemas import Claim, Evidence, VerificationResult

RERANK_CONFIDENCE_LOW = 0.45
RERANK_CONFIDENCE_HIGH = 0.65


_NAMED_AWARD_RE = re.compile(
    r"\b(?:The\s+)?([A-Z][A-Za-z'’\-]+(?:\s+[A-Z][A-Za-z'’\-]+)*\s+(?:Scholarship|Award|Grant))\b"
)


def _filter_applicable_award_evidence(verify_text: str, evidence: List[Evidence]) -> tuple[List[Evidence], str | None]:
    """If the claim names a specific award, keep only evidence rows/passages for that award."""
    m = _NAMED_AWARD_RE.search(verify_text)
    if not m:
        return evidence, None
    award_name = re.sub(r"\s+", " ", m.group(1)).strip()
    pat = re.compile(r"(?<![A-Za-z'’\-]\s)\b" + re.escape(award_name) + r"\b", re.IGNORECASE)
    matched = [ev for ev in evidence if pat.search(ev.text)]
    return matched, award_name


def _filter_applicable_course_evidence(verify_text: str, evidence: List[Evidence]) -> tuple[List[Evidence], set[str]]:
    """If the claim names specific course code(s), keep only evidence mentioning at least one of them."""
    from app.agents.skills import extract_course_codes

    claim_codes = extract_course_codes(verify_text)
    if not claim_codes:
        return evidence, set()
    matched = [ev for ev in evidence if claim_codes & extract_course_codes(ev.text)]
    return matched, claim_codes


class FactVerificationAgent(BaseVerificationAgent):
    """
    Fact Verification Agent.
    Evaluates factual atomic/compound claims against retrieved vector/graph evidence.
    """

    def __init__(
        self,
        model_name: str = "fixed-v1",
        rerank_low: float = RERANK_CONFIDENCE_LOW,
        rerank_high: float = RERANK_CONFIDENCE_HIGH,
    ):
        super().__init__(agent_name="fact", model_name=model_name)
        self.rerank_low = rerank_low
        self.rerank_high = rerank_high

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

            verify_text = claim.resolved_text or claim.text
            evidence, named_award = _filter_applicable_award_evidence(verify_text, evidence)
            if named_award and not evidence:
                return VerificationResult(
                    claim_id=claim.id,
                    agent="fact",
                    verdict="insufficient_evidence",
                    confidence=0.0,
                    evidence_refs=[],
                    rationale=f"Insufficient evidence: No retrieved evidence applies to '{named_award}'."
                )

            evidence, course_codes = _filter_applicable_course_evidence(verify_text, evidence)
            if course_codes and not evidence:
                return VerificationResult(
                    claim_id=claim.id,
                    agent="fact",
                    verdict="insufficient_evidence",
                    confidence=0.0,
                    evidence_refs=[],
                    rationale=f"Insufficient evidence: No retrieved evidence applies to course code(s) {', '.join(sorted(course_codes))}."
                )

            # Perform evidence-bound entailment check
            verdict, confidence, evidence_refs, rationale = check_entailment(verify_text, evidence)

            # Borderline confidence band [rerank_low, rerank_high]: rerank existing evidence and re-assess
            if self.rerank_low <= confidence <= self.rerank_high:
                try:
                    reranked_evidence = rerank_evidence_bge(verify_text, evidence)
                    if reranked_evidence and reranked_evidence != evidence:
                        verdict, confidence, evidence_refs, rationale = check_entailment(
                            verify_text, reranked_evidence
                        )
                except Exception:
                    # Retain original verification result if optional reranker is unavailable or fails
                    pass

            # Deterministic numeric/unit check: the LLM may not keep a "supported" the numbers contradict
            verdict, note = deterministic_check(verify_text, verdict, evidence)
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
