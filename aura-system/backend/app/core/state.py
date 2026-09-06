"""
AURA Core State Definitions & Helpers
"""

from app.schemas import AuraState, Claim, Evidence, VerificationResult, ReliabilityReport, EditItem

__all__ = [
    "AuraState",
    "Claim",
    "Evidence",
    "VerificationResult",
    "ReliabilityReport",
    "EditItem",
    "create_initial_state",
]


def create_initial_state(
    original_text: str,
    mode: str = "audit_only",
    max_iterations: int = 2,
    trace_id: str = "",
) -> AuraState:
    """Helper to initialize a clean AuraState object."""
    return AuraState(
        mode=mode,  # type: ignore
        original_text=original_text,
        claims=[],
        evidence={},
        verifications={},
        reliability=None,
        iteration=0,
        max_iterations=max_iterations,
        trace_id=trace_id,
        unresolved_claims=[],
        refined_text=None,
        edits=[],
    )
