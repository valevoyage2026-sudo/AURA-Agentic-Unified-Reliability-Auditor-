"""
Base Verification Agent interface as specified in AGENTS.md and Aura_Week1_Implementation_plan.md.
All verification agents inherit from BaseVerificationAgent and enforce a uniform interface.
"""

from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Callable, List, Optional
from app.schemas.schemas import Claim, Evidence, VerificationResult


AGENT_TIMEOUT_SECONDS = 60.0


class BaseVerificationAgent(ABC):
    """
    Abstract base class for all AURA Verification Agents (Fact, Citation, Contradiction).
    Enforces standard input (Claim, List[Evidence]) and output (VerificationResult) contracts.
    """

    def __init__(self, agent_name: str, model_name: Optional[str] = None) -> None:
        self.agent_name = agent_name
        self.model_name = model_name or "fixed-v1"

    @abstractmethod
    def run(self, claim: Claim, evidence: List[Evidence]) -> VerificationResult:
        """
        Executes verification logic for a given claim and retrieved evidence.
        Must return a valid VerificationResult and never raise an uncaught exception.
        """
        pass

    def failure_result(self, claim: Claim, reason: str) -> VerificationResult:
        """Defined failure value (AGENTS.md failure modes): never an exception, never a guessed verdict."""
        verdict = "insufficient_evidence" if self.agent_name == "fact" else "n/a"
        return VerificationResult(
            claim_id=claim.id,
            agent=self.agent_name,
            verdict=verdict,
            confidence=0.0,
            evidence_refs=[],
            rationale=reason,
        )

    def execute(
        self,
        claim: Claim,
        evidence: List[Evidence],
        on_event: Optional[Callable[[str, dict], None]] = None,
        timeout: float = AGENT_TIMEOUT_SECONDS,
        retries: int = 1,
    ) -> VerificationResult:
        """
        Guarded call to run(): timeout, one retry, result validation, defined failure value.
        Every fallback is reported through on_event(event_name, payload) for the audit trace.
        The timed-out worker thread cannot be killed; it finishes in the background.
        """
        reason = "infra_failure"
        for attempt in range(retries + 1):
            pool = ThreadPoolExecutor(max_workers=1)
            try:
                result = pool.submit(self.run, claim, evidence).result(timeout=timeout)
                if (
                    isinstance(result, VerificationResult)
                    and result.claim_id == claim.id
                    and result.agent == self.agent_name
                ):
                    if result.rationale.startswith("verification_error") and on_event:
                        on_event("AGENT_FALLBACK", {"agent": self.agent_name, "claim_id": claim.id, "reason": "verification_error"})
                    return result
                reason = "infra_failure: invalid agent output"
            except FutureTimeout:
                reason = f"infra_failure: timeout after {timeout:.0f}s"
            except Exception as err:
                reason = f"infra_failure: {type(err).__name__}"
            finally:
                pool.shutdown(wait=False)
            if on_event:
                on_event("AGENT_RETRY" if attempt < retries else "AGENT_FALLBACK",
                         {"agent": self.agent_name, "claim_id": claim.id, "reason": reason})
        return self.failure_result(claim, reason)
