"""
Comprehensive Unit Tests for Dev 3: Verification Agents & Evaluator Agent.
Tests guardrails, deterministic precedence rules, and skills contracts without external LLM API calls.
"""

from unittest.mock import patch, MagicMock
import pytest
from app.schemas.schemas import Claim, Evidence, VerificationResult, ReliabilityReport
from app.agents.fact_agent import FactVerificationAgent
from app.agents.citation_agent import CitationVerificationAgent
from app.agents.logic_agent import ContradictionAgent
from app.agents.evaluator_agent import EvaluatorAgent
from app.agents.skills import (
    renormalize_weights,
    aggregate_verdicts,
    detect_numeric_date_conflict,
    detect_logical_conflict,
    rerank_evidence_bge,
)


# --- Fact Verification Agent Tests ---

def test_fact_agent_empty_evidence_guardrail():
    """Guardrail 1: If Evidence list is empty, must return insufficient_evidence, never contradicted."""
    agent = FactVerificationAgent()
    claim = Claim(
        id="claim_001",
        text="The server latency was 15ms in production.",
        type="factual-atomic",
        char_span=(0, 42)
    )
    result = agent.run(claim, [])
    assert result.verdict == "insufficient_evidence"
    assert result.confidence == 0.0
    assert result.evidence_refs == []
    assert "Insufficient evidence" in result.rationale


def test_fact_agent_supported_claim():
    agent = FactVerificationAgent()
    claim = Claim(
        id="claim_002",
        text="AURA uses Qdrant for vector retrieval.",
        type="factual-atomic",
        char_span=(0, 38)
    )
    evidence = [
        Evidence(
            source_id="doc_qdrant_01",
            text="AURA uses Qdrant for vector retrieval and semantic search.",
            retrieval_method="vector",
            confidence=0.9,
            source_trust_tier=1
        )
    ]
    result = agent.run(claim, evidence)
    assert result.verdict == "supported"
    assert "doc_qdrant_01" in result.evidence_refs
    assert "doc_qdrant_01" in result.rationale


def test_fact_agent_contradicted_claim():
    agent = FactVerificationAgent()
    claim = Claim(
        id="claim_003",
        text="The database migration failed completely.",
        type="factual-atomic",
        char_span=(0, 40)
    )
    evidence = [
        Evidence(
            source_id="doc_db_01",
            text="The database migration was executed with full success.",
            retrieval_method="vector",
            confidence=0.88,
            source_trust_tier=1
        )
    ]
    result = agent.run(claim, evidence)
    assert result.verdict == "contradicted"
    assert "doc_db_01" in result.evidence_refs


# --- Citation Verification Agent Tests ---

def test_citation_agent_unresolvable_citation():
    """Guardrail: Non-existent or empty evidence is ALWAYS invalid."""
    agent = CitationVerificationAgent()
    claim = Claim(
        id="claim_cit_01",
        text="According to [paper_xyz_2026], latency dropped by 50%.",
        type="citation",
        char_span=(0, 52)
    )
    result = agent.run(claim, [])
    assert result.verdict == "invalid"
    assert result.confidence == 0.0
    assert result.evidence_refs == []


def test_citation_agent_supported():
    agent = CitationVerificationAgent()
    claim = Claim(
        id="claim_cit_02",
        text="As described in [Qdrant_Docs], index size is optimized.",
        type="citation",
        char_span=(0, 54)
    )
    evidence = [
        Evidence(
            source_id="Qdrant_Docs",
            text="Qdrant_Docs states that index size is optimized for HNSW.",
            retrieval_method="vector",
            confidence=0.85,
            source_trust_tier=1
        )
    ]
    result = agent.run(claim, evidence)
    assert result.verdict == "supported"
    assert "Qdrant_Docs" in result.evidence_refs


def test_citation_agent_weak_attribution():
    agent = CitationVerificationAgent()
    claim = Claim(
        id="claim_cit_03",
        text="Per [Architecture_Spec], postgres is used for audit.",
        type="citation",
        char_span=(0, 50)
    )
    evidence = [
        Evidence(
            source_id="Architecture_Spec",
            text="Architecture_Spec discusses database setups.",
            retrieval_method="vector",
            confidence=0.45,
            source_trust_tier=2
        )
    ]
    result = agent.run(claim, evidence)
    assert result.verdict == "weak_attribution"


# --- Contradiction Agent Tests ---

def test_contradiction_numeric_date_conflict():
    assert detect_numeric_date_conflict(
        "The project launched in 2021 with 50 nodes.",
        "The project launched in 2024 with 500 nodes."
    ) is True


def test_contradiction_logical_conflict():
    assert detect_logical_conflict(
        "The deployment passed all tests.",
        "The deployment failed all tests."
    ) is True


def test_contradiction_agent_detection():
    agent = ContradictionAgent()
    claim = Claim(
        id="claim_logic_01",
        text="System latency decreased by 80% after optimization.",
        type="factual-atomic",
        char_span=(0, 51)
    )
    evidence = [
        Evidence(
            source_id="perf_metrics",
            text="System latency increased by 80% after deployment.",
            retrieval_method="vector",
            confidence=0.9,
            source_trust_tier=1
        )
    ]
    result = agent.run(claim, evidence)
    assert result.verdict == "contradicted"
    assert "perf_metrics" in result.evidence_refs


# --- Evaluator Agent & Aggregation Determinism Tests ---

def test_evaluator_invalid_citation_precedence():
    """Precedence Rule 1: Any invalid citation verdict -> bucket='unreliable', score=0.0."""
    evaluator = EvaluatorAgent()
    verifications = [
        VerificationResult(
            claim_id="c1",
            agent="fact",
            verdict="supported",
            confidence=0.9,
            evidence_refs=["doc1"],
            rationale="Supported"
        ),
        VerificationResult(
            claim_id="c2",
            agent="citation",
            verdict="invalid",
            confidence=0.0,
            evidence_refs=[],
            rationale="Unresolvable citation"
        )
    ]
    report = evaluator.evaluate(verifications)
    assert report.bucket == "unreliable"
    assert report.score == 0.0


def test_evaluator_high_confidence_contradiction_precedence():
    """Precedence Rule 2: High-confidence contradiction -> bucket='unreliable'."""
    evaluator = EvaluatorAgent()
    verifications = [
        VerificationResult(
            claim_id="c1",
            agent="fact",
            verdict="supported",
            confidence=0.95,
            evidence_refs=["doc1"],
            rationale="Supported"
        ),
        VerificationResult(
            claim_id="c2",
            agent="contradiction",
            verdict="contradicted",
            confidence=0.85,
            evidence_refs=["doc2"],
            rationale="High confidence contradiction"
        )
    ]
    report = evaluator.evaluate(verifications)
    assert report.bucket == "unreliable"
    assert report.score == 0.1


def test_evaluator_all_insufficient_evidence():
    """Precedence Rule 3: All insufficient evidence -> bucket='unresolved'."""
    evaluator = EvaluatorAgent()
    verifications = [
        VerificationResult(
            claim_id="c1",
            agent="fact",
            verdict="insufficient_evidence",
            confidence=0.0,
            evidence_refs=[],
            rationale="No evidence"
        ),
        VerificationResult(
            claim_id="c2",
            agent="citation",
            verdict="insufficient_evidence",
            confidence=0.0,
            evidence_refs=[],
            rationale="No evidence"
        )
    ]
    report = evaluator.evaluate(verifications)
    assert report.bucket == "unresolved"
    assert report.score == 0.0


def test_evaluator_reliable_bucket():
    evaluator = EvaluatorAgent()
    verifications = [
        VerificationResult(
            claim_id="c1",
            agent="fact",
            verdict="supported",
            confidence=0.9,
            evidence_refs=["doc1"],
            rationale="Supported"
        ),
        VerificationResult(
            claim_id="c1",
            agent="citation",
            verdict="supported",
            confidence=0.9,
            evidence_refs=["doc1"],
            rationale="Supported"
        )
    ]
    report = evaluator.evaluate(verifications)
    assert report.bucket == "reliable"
    assert report.score >= 0.8


def test_renormalize_weights():
    weights = renormalize_weights(["fact", "contradiction"])
    assert sum(weights.values()) == pytest.approx(1.0)
    assert "citation" not in weights
    assert weights["fact"] > 0
    assert weights["contradiction"] > 0


# --- BGE Cross-Encoder Borderline Reranking Tests (DEV3-R2) ---

def _sample_borderline_evidence():
    return [
        Evidence(
            source_id="doc_low",
            text="General campus overview without specific dates.",
            retrieval_method="vector",
            confidence=0.52,
            source_trust_tier=2,
            last_verified="2026-01-01T00:00:00Z",
        ),
        Evidence(
            source_id="doc_high",
            text="The Fall 2025 add/drop deadline is September 12, 2025.",
            retrieval_method="graph",
            confidence=0.58,
            source_trust_tier=1,
            last_verified="2026-01-15T00:00:00Z",
        ),
    ]


@pytest.mark.parametrize("boundary_conf", [0.45, 0.65])
def test_fact_agent_reranks_at_inclusive_boundaries(boundary_conf):
    """Both inclusive bounds (0.45 and 0.65) must trigger BGE reranking and re-assessment."""
    agent = FactVerificationAgent()
    claim = Claim(
        id="claim_rerank_bound",
        text="The Fall 2025 add/drop deadline is September 12, 2025.",
        type="factual-atomic",
        char_span=(0, 56),
    )
    evidence = _sample_borderline_evidence()
    reranked_order = [evidence[1], evidence[0]]

    with patch("app.agents.fact_agent.check_entailment") as mock_entail, \
         patch("app.agents.fact_agent.rerank_evidence_bge", return_value=reranked_order) as mock_rerank:
        mock_entail.side_effect = [
            ("insufficient_evidence", boundary_conf, ["doc_low", "doc_high"], "Borderline initial pass."),
            ("supported", 0.88, ["doc_high"], "Supported after rerank."),
        ]

        result = agent.run(claim, evidence)

    mock_rerank.assert_called_once_with(claim.text, evidence)
    assert mock_entail.call_count == 2
    assert mock_entail.call_args_list[1][0][1] == reranked_order
    assert result.verdict == "supported"
    assert result.confidence == 0.88
    assert result.evidence_refs == ["doc_high"]
    assert "doc_high" in result.rationale


@pytest.mark.parametrize("outside_conf", [0.44, 0.66])
def test_fact_agent_skips_reranker_outside_band(outside_conf):
    """Confidence scores outside [0.45, 0.65] must stay on the fast path without loading reranker."""
    agent = FactVerificationAgent()
    claim = Claim(
        id="claim_fast_path",
        text="AURA uses Qdrant for vector retrieval.",
        type="factual-atomic",
        char_span=(0, 38),
    )
    evidence = _sample_borderline_evidence()
    expected_verdict = "supported" if outside_conf > 0.65 else "insufficient_evidence"

    with patch("app.agents.fact_agent.check_entailment", return_value=(expected_verdict, outside_conf, ["doc_low"], "Fast path")) as mock_entail, \
         patch("app.agents.fact_agent.rerank_evidence_bge") as mock_rerank:
        result = agent.run(claim, evidence)

    mock_entail.assert_called_once_with(claim.text, evidence)
    mock_rerank.assert_not_called()
    assert result.verdict == expected_verdict
    assert result.confidence == outside_conf
    assert result.evidence_refs == ["doc_low"]


def test_fact_agent_empty_evidence_skips_reranker():
    """Empty evidence must return insufficient_evidence immediately and never invoke reranker."""
    agent = FactVerificationAgent()
    claim = Claim(
        id="claim_empty_ev",
        text="Unverified claim with no evidence.",
        type="factual-atomic",
        char_span=(0, 34),
    )

    with patch("app.agents.fact_agent.rerank_evidence_bge") as mock_rerank:
        result = agent.run(claim, [])

    mock_rerank.assert_not_called()
    assert result.verdict == "insufficient_evidence"
    assert result.confidence == 0.0
    assert result.evidence_refs == []
    assert rerank_evidence_bge(claim.text, []) == []


def test_fact_agent_retains_original_result_when_reranker_unavailable():
    """If the optional BGE reranker fails to load or errors, retain the initial entailment result."""
    agent = FactVerificationAgent()
    claim = Claim(
        id="claim_rerank_fail",
        text="The Fall 2025 add/drop deadline is September 12, 2025.",
        type="factual-atomic",
        char_span=(0, 56),
    )
    evidence = _sample_borderline_evidence()

    with patch("app.agents.fact_agent.check_entailment", return_value=("insufficient_evidence", 0.55, ["doc_low"], "Initial borderline verdict")) as mock_entail, \
         patch("app.agents.skills._load_bge_reranker", side_effect=RuntimeError("BGE model unavailable")):
        result = agent.run(claim, evidence)

    mock_entail.assert_called_once_with(claim.text, evidence)
    assert result.verdict == "insufficient_evidence"
    assert result.confidence == 0.55
    assert result.evidence_refs == ["doc_low"]
    assert "doc_low" in result.rationale


def test_rerank_evidence_bge_preserves_metadata_and_does_not_set_verdict():
    """Reranker ranks only existing passages, preserves source IDs/metadata, and never forces a verdict."""
    evidence = _sample_borderline_evidence()
    fake_reranker = MagicMock()
    # Give doc_high (index 1) a higher score than doc_low (index 0)
    fake_reranker.rerank.return_value = [0.12, 0.94]

    with patch("app.agents.skills._load_bge_reranker", return_value=fake_reranker):
        ranked = rerank_evidence_bge("Fall 2025 add/drop deadline", evidence)

    assert [e.source_id for e in ranked] == ["doc_high", "doc_low"]
    assert ranked[0].retrieval_method == "graph"
    assert ranked[0].source_trust_tier == 1
    assert ranked[0].last_verified == "2026-01-15T00:00:00Z"
    assert ranked[0].confidence == 0.58  # original retrieval confidence preserved

    # Even with high reranker scores, final verdict comes strictly from check_entailment
    agent = FactVerificationAgent()
    claim = Claim(
        id="claim_no_direct_verdict",
        text="Fall 2025 add/drop deadline",
        type="factual-atomic",
        char_span=(0, 27),
    )
    with patch("app.agents.fact_agent.check_entailment") as mock_entail, \
         patch("app.agents.skills._load_bge_reranker", return_value=fake_reranker):
        mock_entail.side_effect = [
            ("insufficient_evidence", 0.50, ["doc_low", "doc_high"], "Initial pass"),
            ("insufficient_evidence", 0.40, ["doc_high"], "Still neutral after entailment check"),
        ]
        result = agent.run(claim, evidence)

    assert result.verdict == "insufficient_evidence"
    assert result.evidence_refs == ["doc_high"]
    assert "doc_high" in result.rationale


def test_fact_agent_skips_second_entailment_when_rerank_order_unchanged():
    """If reranking leaves the complete evidence list unchanged in order, avoid redundant second entailment call."""
    agent = FactVerificationAgent()
    claim = Claim(
        id="claim_same_order",
        text="The Fall 2025 add/drop deadline is September 12, 2025.",
        type="factual-atomic",
        char_span=(0, 56),
    )
    evidence = _sample_borderline_evidence()

    with patch("app.agents.fact_agent.check_entailment", return_value=("insufficient_evidence", 0.55, ["doc_low", "doc_high"], "Borderline")) as mock_entail, \
         patch("app.agents.fact_agent.rerank_evidence_bge", return_value=list(evidence)) as mock_rerank:
        result = agent.run(claim, evidence)

    mock_rerank.assert_called_once_with(claim.text, evidence)
    mock_entail.assert_called_once_with(claim.text, evidence)
    assert result.verdict == "insufficient_evidence"
    assert result.confidence == 0.55
    assert result.evidence_refs == ["doc_low", "doc_high"]


def test_fact_agent_second_pass_order_refs_and_contradiction_guardrail():
    """Second entailment pass receives reranked order, preserves contradiction verdict, and matches evidence_refs."""
    agent = FactVerificationAgent()
    claim = Claim(
        id="claim_second_pass_contradict",
        text="The Fall 2025 add/drop deadline is October 1, 2025.",
        type="factual-atomic",
        char_span=(0, 52),
    )
    evidence = _sample_borderline_evidence()
    reranked_order = [evidence[1], evidence[0]]

    with patch("app.agents.fact_agent.check_entailment") as mock_entail, \
         patch("app.agents.fact_agent.rerank_evidence_bge", return_value=reranked_order):
        mock_entail.side_effect = [
            ("insufficient_evidence", 0.52, ["doc_low", "doc_high"], "Initial borderline"),
            ("contradicted", 0.85, ["doc_high"], "Claim contradicts date in doc_high"),
        ]
        result = agent.run(claim, evidence)

    assert mock_entail.call_count == 2
    assert mock_entail.call_args_list[0][0][1] == evidence
    assert mock_entail.call_args_list[1][0][1] == reranked_order
    assert result.verdict == "contradicted"
    assert result.confidence == 0.85
    assert result.evidence_refs == ["doc_high"]
    assert "doc_high" in result.rationale
