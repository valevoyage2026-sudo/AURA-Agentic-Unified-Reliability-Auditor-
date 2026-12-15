"""
Unit Tests for LangGraph Workflow Skeleton & Bounded Loop Safety
"""

import pytest
from typing import Any
from app.core.state import create_initial_state
from app.graph.workflow import build_aura_graph, _get_val, stream_aura_events
from app.schemas.schemas import Claim, Evidence, ReliabilityReport, VerificationResult


def test_workflow_execution():
    graph = build_aura_graph()
    initial_state = create_initial_state(
        original_text="The Eiffel Tower was completed in 1889. It is located in Paris.",
        max_iterations=2,
    )

    final_state = graph.invoke(initial_state)

    claims = _get_val(final_state, "claims", [])
    reliability = _get_val(final_state, "reliability")
    iteration = _get_val(final_state, "iteration", 0)

    assert len(claims) > 0
    assert reliability is not None
    assert iteration <= 2


def test_iteration_cap_enforcement():
    """Verify that graph terminates when max_iterations is reached."""
    graph = build_aura_graph()
    initial_state = create_initial_state(
        original_text="This claim will trigger re-checks.",
        max_iterations=2,
    )

    final_state = graph.invoke(initial_state)
    iteration = _get_val(final_state, "iteration", 0)

    # Must terminate within max_iterations
    assert iteration <= 2


def test_zero_evidence_short_circuit():
    """Verify that zero evidence retrieved yields insufficient_evidence and unresolved claims."""
    graph = build_aura_graph()
    initial_state = create_initial_state(
        original_text="An obscure fact with no evidence in vector store.",
        max_iterations=1,
    )

    final_state = graph.invoke(initial_state)
    unresolved = _get_val(final_state, "unresolved_claims", [])
    verifications = _get_val(final_state, "verifications", {})

    assert len(unresolved) > 0
    for claim_id in unresolved:
        verification = verifications.get(claim_id) or verifications.get(f"{claim_id}_fact")
        assert verification is not None
        assert verification.verdict == "insufficient_evidence"


@pytest.mark.asyncio
async def test_stream_aura_events_emits_all_stages():
    """DEV1-R1: stream_aura_events emits structured stage/claim events in order."""
    claim = Claim(id="c1", text="CS 101 is required.", type="factual-atomic", char_span=(0, 19))
    ev = Evidence(source_id="doc1", text="CS 101 prereq", retrieval_method="vector", confidence=0.9, source_trust_tier=1)
    ver = VerificationResult(claim_id="c1", agent="fact", verdict="supported", confidence=0.9, evidence_refs=["doc1"], rationale="ok")
    rel = ReliabilityReport(score=0.9, bucket="reliable", contributing_agents=["fact"])

    class FakeGraph:
        async def astream(self, initial_state, stream_mode="updates"):
            yield {"plan": {"claims": [claim]}}
            yield {"retrieve": {"evidence": {"c1": [ev]}}}
            yield {"verify": {"verifications": {"c1_fact": ver}}}
            yield {"evaluate": {"reliability": rel}}
            yield {"repair": {"edits": [], "iteration": 1}}
            yield {"response": {"final_response": {"final_text": "CS 101 is required."}}}

    initial_state = create_initial_state(original_text="CS 101 is required.", max_iterations=2)
    events = [ev async for ev in stream_aura_events(initial_state, graph=FakeGraph())]

    stages = [e["stage"] for e in events]
    assert stages == ["planning", "retrieving", "verifying", "evaluating", "repairing", "completed"]
    assert events[0]["data"]["claims"][0]["id"] == "c1"
    assert events[1]["data"]["evidence_counts"] == {"c1": 1}
    assert events[2]["data"]["verifications"]["c1_fact"]["verdict"] == "supported"
    assert events[3]["data"]["reliability"]["bucket"] == "reliable"
    assert events[-1]["event"] == "completed"


def test_create_postgres_checkpointer_uses_postgres_when_available_and_falls_back():
    """DEV1-R4: Uses PostgresSaver when available and falls back cleanly to MemorySaver."""
    import sys
    import types
    from unittest.mock import MagicMock, patch
    from langgraph.checkpoint.memory import MemorySaver
    from app.orchestrator.graph import create_postgres_checkpointer

    fake_saver = MagicMock()
    pg_mod = types.ModuleType("langgraph.checkpoint.postgres")
    pg_mod.PostgresSaver = MagicMock()
    pg_mod.PostgresSaver.from_conn_string.return_value = fake_saver

    with patch.dict(sys.modules, {"langgraph.checkpoint.postgres": pg_mod}):
        saver = create_postgres_checkpointer(db_url="postgresql://user:pass@localhost:5432/test")
    assert saver is fake_saver
    fake_saver.setup.assert_called_once()

    # Without langgraph.checkpoint.postgres installed, falls back cleanly to MemorySaver
    fallback = create_postgres_checkpointer()
    assert isinstance(fallback, MemorySaver)


def test_checkpoint_mid_pipeline_recovery_and_rollback():
    """DEV1-R4: Interrupted run resumes from last persisted node transition without re-running retrieval."""
    from unittest.mock import MagicMock, patch
    from langgraph.checkpoint.memory import MemorySaver
    from app.orchestrator.graph import (
        build_checkpointed_graph,
        get_checkpoint_history,
        invoke_with_recovery,
        resume_from_checkpoint,
    )

    ckpt_graph = build_checkpointed_graph(checkpointer=MemorySaver())
    thread_id = "trace_recovery_001"
    ev = Evidence(
        source_id="doc_cal",
        text="Add/Drop deadline is September 12, 2025.",
        retrieval_method="vector",
        confidence=0.95,
        source_trust_tier=1,
    )
    mock_retriever = MagicMock()
    mock_retriever.retrieve.return_value = {"evidence": [ev]}

    mock_fact = MagicMock()
    mock_fact.execute.side_effect = [
        RuntimeError("Simulated mid-pipeline crash during verify"),
        VerificationResult(
            claim_id="c1",
            agent="fact",
            verdict="supported",
            confidence=0.95,
            evidence_refs=["doc_cal"],
            rationale="Supported by doc_cal.",
        ),
    ]

    initial_state = create_initial_state(
        original_text="The Fall 2025 add/drop deadline is September 12, 2025.",
        max_iterations=2,
        trace_id=thread_id,
    )

    with patch("app.graph.workflow.HybridRetriever", return_value=mock_retriever), \
         patch("app.graph.workflow.FactVerificationAgent", return_value=mock_fact):
        with pytest.raises(RuntimeError, match="Simulated mid-pipeline crash"):
            invoke_with_recovery(initial_state, thread_id=thread_id, graph=ckpt_graph)

        # Retrieval already ran once and was checkpointed before verify crashed
        assert mock_retriever.retrieve.call_count == 1

        history_before_resume = get_checkpoint_history(thread_id, graph=ckpt_graph)
        assert len(history_before_resume) >= 2
        assert any("verify" in h["next"] for h in history_before_resume)

        # Resume from the last persisted node transition (does NOT re-run retrieve)
        recovered = resume_from_checkpoint(thread_id, graph=ckpt_graph)

    assert mock_retriever.retrieve.call_count == 1
    assert _get_val(recovered, "final_response") is not None
    assert _get_val(recovered, "reliability") is not None
