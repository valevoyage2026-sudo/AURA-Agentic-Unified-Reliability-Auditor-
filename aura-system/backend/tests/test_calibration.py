"""
Focused Unit Tests for Evaluator Weight Calibration (DEV3-R3).
Verifies:
- Production defaults (0.50/0.30/0.20) and guardrail precedence are preserved
- Expected labels are separated from inputs in calibration
- university_benchmarks.json weight-sensitivity count and tie behavior
- Multi-agent fixture validation distinguishes candidate weight configurations
"""

import pytest

from app.agents.evaluator_agent import EvaluatorAgent
from app.agents.skills import aggregate_verdicts
from app.schemas.schemas import VerificationResult
from benchmarks.calibrate_weights import (
    CURRENT_DEFAULT_WEIGHTS,
    SPRINT_PLAN_WEIGHTS,
    classify_case_sensitivity,
    load_university_cases,
    run_calibration,
)


def test_production_defaults_unchanged():
    """Calling aggregate_verdicts / EvaluatorAgent without base_weights uses 0.50/0.30/0.20."""
    verifs = [
        VerificationResult(
            claim_id="c1", agent="fact", verdict="supported",
            confidence=0.90, evidence_refs=["d1"], rationale="Supported"
        ),
        VerificationResult(
            claim_id="c1", agent="citation", verdict="weak_attribution",
            confidence=0.80, evidence_refs=["d1"], rationale="Weak"
        ),
        VerificationResult(
            claim_id="c1", agent="contradiction", verdict="n/a",
            confidence=0.80, evidence_refs=["d1"], rationale="No conflict"
        ),
    ]
    evaluator = EvaluatorAgent()
    default_report = evaluator.evaluate(verifs)
    explicit_report = aggregate_verdicts(verifs, base_weights=CURRENT_DEFAULT_WEIGHTS)
    assert default_report == explicit_report
    assert default_report.score == 0.67
    assert default_report.bucket == "borderline"


def test_guardrail_precedence_preserved_for_all_weights():
    """Guardrail Rules 1, 2, and 3 must override any candidate weight configuration."""
    invalid_cit = [
        VerificationResult(
            claim_id="c1", agent="fact", verdict="supported",
            confidence=0.99, evidence_refs=["d1"], rationale="Supported"
        ),
        VerificationResult(
            claim_id="c1", agent="citation", verdict="invalid",
            confidence=0.0, evidence_refs=[], rationale="Invalid"
        ),
    ]
    high_contra = [
        VerificationResult(
            claim_id="c2", agent="fact", verdict="supported",
            confidence=0.99, evidence_refs=["d1"], rationale="Supported"
        ),
        VerificationResult(
            claim_id="c2", agent="contradiction", verdict="contradicted",
            confidence=0.75, evidence_refs=["d1"], rationale="Contradicted"
        ),
    ]
    all_insuff = [
        VerificationResult(
            claim_id="c3", agent="fact", verdict="insufficient_evidence",
            confidence=0.0, evidence_refs=[], rationale="Insufficient"
        ),
        VerificationResult(
            claim_id="c3", agent="citation", verdict="n/a",
            confidence=0.0, evidence_refs=[], rationale="N/A"
        ),
    ]

    for weights in (CURRENT_DEFAULT_WEIGHTS, SPRINT_PLAN_WEIGHTS, {"fact": 0.9, "citation": 0.05, "contradiction": 0.05}):
        r1 = aggregate_verdicts(invalid_cit, base_weights=weights)
        assert r1.bucket == "unreliable" and r1.score == 0.0

        r2 = aggregate_verdicts(high_contra, base_weights=weights)
        assert r2.bucket == "unreliable" and r2.score == 0.1

        r3 = aggregate_verdicts(all_insuff, base_weights=weights)
        assert r3.bucket == "unresolved" and r3.score == 0.0


def test_university_inputs_strip_expected_labels():
    """BenchmarkInput objects must not carry expected_verdict or expected_bucket."""
    inputs, labels = load_university_cases()
    assert len(inputs) == 12
    assert len(labels) == 12
    for inp in inputs:
        assert not hasattr(inp, "expected_verdict")
        assert not hasattr(inp, "expected_bucket")


def test_calibration_reports_university_ties_and_fixture_validation():
    """
    Verifies that:
    - university_benchmarks.json has 0 weight-sensitive cases (all tied across weights)
    - fixture_validation has 4 weight-sensitive cases and distinguishes candidate weights
    """
    report = run_calibration()

    univ = report["university_benchmarks"]
    assert univ["total_cases"] == 12
    assert univ["weight_sensitive_cases"] == 0
    assert univ["distinguishes_weights"] is False
    assert "current_default" in univ["tied_top_configs"]
    assert "sprint_plan" in univ["tied_top_configs"]

    fixtures = report["fixture_validation"]
    assert fixtures["total_cases"] == 4
    assert fixtures["weight_sensitive_cases"] == 4
    assert fixtures["distinguishes_weights"] is True
    assert classify_case_sensitivity([
        VerificationResult(
            claim_id="x", agent="fact", verdict="supported",
            confidence=0.8, evidence_refs=["d"], rationale="ok"
        )
    ]) == "single_agent_only"

