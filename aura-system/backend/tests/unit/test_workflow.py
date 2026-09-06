"""
Unit Tests for LangGraph Workflow Skeleton & Bounded Loop Safety
"""

import pytest
from app.core.state import create_initial_state
from app.graph.workflow import build_aura_graph


def test_workflow_execution():
    graph = build_aura_graph()
    initial_state = create_initial_state(
        original_text="The Eiffel Tower was completed in 1889. It is located in Paris.",
        max_iterations=2,
    )

    final_state = graph.invoke(initial_state)

    assert len(final_state["claims"]) > 0
    assert final_state["reliability"] is not None
    assert final_state["iteration"] <= 2


def test_iteration_cap_enforcement():
    """Verify that graph terminates when max_iterations is reached."""
    graph = build_aura_graph()
    initial_state = create_initial_state(
        original_text="This claim will trigger re-checks.",
        max_iterations=2,
    )

    final_state = graph.invoke(initial_state)

    # Must terminate within max_iterations
    assert final_state["iteration"] <= 2


def test_zero_evidence_short_circuit():
    """Verify that zero evidence retrieved yields insufficient_evidence and unresolved claims."""
    graph = build_aura_graph()
    initial_state = create_initial_state(
        original_text="An obscure fact with no evidence in vector store.",
        max_iterations=1,
    )

    final_state = graph.invoke(initial_state)

    assert len(final_state["unresolved_claims"]) > 0
    for claim_id in final_state["unresolved_claims"]:
        verification = final_state["verifications"].get(claim_id)
        assert verification is not None
        assert verification.verdict == "insufficient_evidence"
