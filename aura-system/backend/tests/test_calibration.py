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


def test_threshold_sweep_boundaries_abstention_and_reproducibility():
    """Threshold sweep varies MIN_COVERAGE/borderline without mutating production defaults, preserving numeric checks."""
    from app.agents.fact_agent import RERANK_CONFIDENCE_HIGH, RERANK_CONFIDENCE_LOW
    from app.agents.skills import MIN_COVERAGE
    from app.schemas.schemas import Evidence
    from benchmarks.calibrate_weights import (
        ThresholdConfig,
        compute_threshold_metrics,
        sweep_thresholds,
    )

    assert MIN_COVERAGE == 0.6
    assert RERANK_CONFIDENCE_LOW == 0.45
    assert RERANK_CONFIDENCE_HIGH == 0.65

    # 3 of 5 content terms match (coverage = 0.60): supported at 0.55, abstains at 0.70
    signals = [
        {
            "id": "s1",
            "claim": "Fall semester classes begin August 25.",
            "expected": "supported",
            "evidence": [Evidence(source_id="cal", text="Fall classes begin August 25.", retrieval_method="vector", confidence=0.9, source_trust_tier=1)],
            "policy_conflict": False,
            "llm_verdict": None,
        },
        {
            "id": "s2",
            "claim": "Graduation requires 100 total credits.",
            "expected": "contradicted",
            "evidence": [Evidence(source_id="grad", text="Graduation requires 120 total credits.", retrieval_method="vector", confidence=0.9, source_trust_tier=1)],
            "policy_conflict": False,
            "llm_verdict": None,
        },
        {
            "id": "s3",
            "claim": "Cafeteria serves breakfast at 7 a.m.",
            "expected": "insufficient_evidence",
            "evidence": [],
            "policy_conflict": False,
            "llm_verdict": None,
        },
    ]

    grid = [
        ThresholdConfig(name="lenient", min_coverage=0.55, min_applicable_cov=0.40),
        ThresholdConfig(name="strict", min_coverage=0.90, min_applicable_cov=0.90),
    ]
    r1 = sweep_thresholds(grid=grid, signals=signals)
    r2 = sweep_thresholds(grid=grid, signals=signals)
    assert r1 == r2
    assert r1["recommended"] is None  # < 20 cases -> insufficient calibration evidence

    by_name = {r["config"]["name"]: r for r in r1["results"]}
    assert by_name["lenient"]["accuracy"] == 1.0
    assert by_name["lenient"]["macro_f1"] == 1.0
    assert by_name["lenient"]["conflict_recall"] == 1.0
    assert by_name["lenient"]["abstention_rate"] == round(1 / 3, 4)
    assert by_name["strict"]["abstention_rate"] == round(2 / 3, 4)
    assert by_name["strict"]["over_abstention_rate"] == 0.5
    assert by_name["strict"]["conflict_recall"] == 1.0

    m = compute_threshold_metrics([
        {"expected": "supported", "predicted": "supported"},
        {"expected": "contradicted", "predicted": "insufficient_evidence"},
    ])
    assert m["false_contradiction_rate"] == 0.0
    assert m["over_abstention_rate"] == 0.5


def test_borderline_band_and_rerank_band_sensitivity():
    """Borderline and rerank bands genuinely alter bucket assignment and rerank trigger status."""
    from app.agents.skills import aggregate_verdicts
    from app.schemas.schemas import Evidence
    from benchmarks.calibrate_weights import ThresholdConfig, recompute_case_decision

    # 1. Borderline band genuinely changes bucket for score=0.75
    v = [VerificationResult(claim_id="c1", agent="fact", verdict="supported", confidence=0.75, evidence_refs=["d1"], rationale="ok")]
    assert aggregate_verdicts(v).bucket == "borderline"  # default 0.50-0.80
    assert aggregate_verdicts(v, borderline_low=0.50, borderline_high=0.70).bucket == "reliable"
    assert aggregate_verdicts(v, borderline_low=0.80, borderline_high=0.90).bucket == "unreliable"

    # 2. Rerank band reports unevaluated when no reranker is cached (never downloads models)
    sig = {
        "id": "r1",
        "claim": "CS 101 is worth 4 credits.",
        "expected": "supported",
        "evidence": [Evidence(source_id="cat", text="CS 101 is worth 4 credits.", retrieval_method="vector", confidence=0.55, source_trust_tier=1)],
        "policy_conflict": False,
        "llm_verdict": "supported",
        "llm_confidence": 0.55,
    }
    in_band = ThresholdConfig(name="in", rerank_low=0.45, rerank_high=0.65)
    out_band = ThresholdConfig(name="out", rerank_low=0.70, rerank_high=0.80)
    # Force NLI neutral/None via monkeypatch not needed: check direct rerank status with llm fallback path
    from unittest.mock import patch
    with patch("app.agents.skills.predict_nli_entailment", return_value=None):
        d_in = recompute_case_decision(sig, in_band)
        d_out = recompute_case_decision(sig, out_band)
        assert d_in["rerank_status"] == "unevaluated"
        assert d_out["rerank_status"] == "not_triggered"


def test_deterministic_date_conflict_detection():
    """Full calendar-date conflict detection across formats, cross-year dates, terms, and ranges."""
    from app.agents.skills import detect_date_conflict, deterministic_check, extract_full_dates
    from app.schemas.schemas import Evidence

    # 1. Matching dates across formats
    assert extract_full_dates("September 2, 2025") == {(2025, 9, 2)}
    assert extract_full_dates("Sep. 2, 2025") == {(2025, 9, 2)}
    assert extract_full_dates("2025-09-02") == {(2025, 9, 2)}
    assert extract_full_dates("2 September 2025") == {(2025, 9, 2)}

    # 2. h-11 regression (same year, different month/day)
    ev_h11 = [Evidence(source_id="cal", text="2025 2026 Academic Calendar: Section 1: Fall 2025 Semester Key Deadlines. Classes Begin: Monday, August 25, 2025.", retrieval_method="vector", confidence=0.91, source_trust_tier=1)]
    v11, n11 = deterministic_check("Fall 2025 classes begin on September 2, 2025.", "supported", ev_h11)
    assert v11 == "contradicted" and "2025-09-02" in n11 and "2025-08-25" in n11

    # 3. h-13 regression (cross-year conflict)
    ev_h13 = [Evidence(source_id="cal", text="2025 2026 Academic Calendar: Section 1: Fall 2025 Semester Key Deadlines. Official Degree Conferral Date: December 20, 2025.", retrieval_method="vector", confidence=0.78, source_trust_tier=1)]
    v13, n13 = deterministic_check("Degree conferral for Fall 2025 occurs on January 5, 2026.", "supported", ev_h13)
    assert v13 == "contradicted" and "2026-01-05" in n13 and "2025-12-20" in n13

    # 4. Matching date in different format -> stays supported
    v_ok, n_ok = deterministic_check("Fall 2025 classes begin on 2025-08-25.", "supported", ev_h11)
    assert v_ok == "supported" and n_ok == ""

    # 5. Different academic term -> no false contradiction
    ev_spring = [Evidence(source_id="cal", text="Spring 2026 Semester Key Deadlines. Classes Begin: January 12, 2026.", retrieval_method="vector", confidence=0.9, source_trust_tier=1)]
    assert detect_date_conflict("Fall 2025 classes begin on August 25, 2025.", ev_spring) is None

    # 6. Date range / multi-date passage -> no false contradiction
    ev_range = [Evidence(source_id="cal", text="Fall 2025 final exams are held December 8, 2025 through December 13, 2025.", retrieval_method="vector", confidence=0.9, source_trust_tier=1)]
    assert detect_date_conflict("Fall 2025 final exams are held December 10, 2025.", ev_range) is None


def test_course_code_normalization_and_applicability_guard():
    """Course codes normalize identically, block wrong-course verdicts, and preserve multi-course prereqs."""
    from app.agents.fact_agent import FactVerificationAgent
    from app.agents.skills import content_terms, extract_course_codes
    from app.schemas.schemas import Claim, Evidence

    assert extract_course_codes("CS 480") == {"cs480"}
    assert extract_course_codes("CS480") == {"cs480"}
    assert extract_course_codes("CS-480") == {"cs480"}
    assert "cs480" in content_terms("CS 480 is worth 3 credits.")
    assert extract_course_codes("September 2, 2025") == set()
    assert extract_course_codes("Fall 2025 Week 3") == set()

    agent = FactVerificationAgent()
    ev_cs201 = [Evidence(source_id="cat", text="CS 201: Data Structures & Algorithms (4 Credits).", retrieval_method="vector", confidence=0.7, source_trust_tier=1)]
    res_mismatch = agent.execute(Claim(id="m1", text="CS 480 is worth 3 credits.", type="factual-atomic", char_span=(0, 26)), ev_cs201)
    assert res_mismatch.verdict == "insufficient_evidence"

    # Multi-course prerequisite reference preserved
    ev_prereq = [Evidence(source_id="cat", text="CS 201 requires CS 101 with a grade of C or better.", retrieval_method="vector", confidence=0.9, source_trust_tier=1)]
    from app.agents.fact_agent import _filter_applicable_course_evidence
    matched, codes = _filter_applicable_course_evidence("CS 201 requires CS 101.", ev_prereq)
    assert codes == {"cs201", "cs101"} and len(matched) == 1


def test_word_number_neutral_guard_and_close_policy_conflict():
    """Word-form numbers matching claim values do not short-circuit on NLI neutral; loose secondary policies do not trigger fake conflicts."""
    from app.agents.skills import assess_claim_against_evidence, predict_nli_entailment
    from app.schemas.schemas import Evidence

    # 1. Word-form number ("eighteen" == "18") prevents NLI neutral short-circuit
    ev_q12 = [Evidence(source_id="reg", text="Course_Registration_and_Credit_Load_Policy.pdf: The standard maximum load is eighteen credits per term.", retrieval_method="vector", confidence=0.95, source_trust_tier=1)]
    nli_res = predict_nli_entailment("The standard maximum credit load is 18 credits per term.", ev_q12)
    assert nli_res is None or nli_res[0] == "supported"

    # 2. Loosely related secondary policy (cov < top - 0.15) must not trigger false 'Conflicting active policies'
    ev_q14 = [
        Evidence(source_id="att", text="Attendance_and_Absence_Policy.pdf: A student may be dropped from a course after eight absences in a term.", retrieval_method="vector", confidence=0.88, source_trust_tier=1),
        Evidence(source_id="wdr", text="Withdrawal_and_Refund_Schedule_2026-2027.pdf: Refunds apply to tuition and the course-related lab fee for full-term (15-week) courses dropped or withdrawn through the student portal", retrieval_method="vector", confidence=0.86, source_trust_tier=1),
    ]
    verdict, refs, _ = assess_claim_against_evidence("A student may be dropped from a course after eight absences in a term.", ev_q14)
    assert verdict == "supported"
    assert refs == ["att"]


def test_skills_safety_regressions():
    """Safety checks for numeric/unit isolation, word-number conflicts, genuine policy conflicts, and date/course guards."""
    from app.agents.fact_agent import FactVerificationAgent
    from app.agents.skills import (
        _has_applicable_evidence,
        assess_claim_against_evidence,
        check_entailment,
        deterministic_check,
        extract_course_codes,
    )
    from app.schemas.schemas import Claim, Evidence

    # 1. Matching numeric value with unrelated policy context must not produce supported
    ev_unrel = [Evidence(source_id="parking", text="Parking permit renewal costs $18 per month for staff.", retrieval_method="vector", confidence=0.8, source_trust_tier=1)]
    assert _has_applicable_evidence("The standard maximum credit load is 18 credits per term.", ev_unrel) is False
    v_unrel, _, _, _ = check_entailment("The standard maximum credit load is 18 credits per term.", ev_unrel)
    assert v_unrel == "insufficient_evidence"

    # 2. Different units with identical numbers (business vs calendar days)
    ev_days = [Evidence(source_id="appeals", text="A student has 10 calendar days from the date the decision was sent to file an appeal.", retrieval_method="vector", confidence=0.9, source_trust_tier=1)]
    v_days, n_days = deterministic_check("A student has 10 business days from the date the decision was sent to file an appeal.", "supported", ev_days)
    assert v_days == "contradicted" and "business days" in n_days and "calendar days" in n_days

    # 3. Incorrect number expressed in words ("twenty-one" vs "eighteen")
    ev_load = [Evidence(source_id="reg", text="The standard maximum credit load is eighteen credits per term.", retrieval_method="vector", confidence=0.95, source_trust_tier=1)]
    v_word, refs_word, _ = assess_claim_against_evidence("The standard maximum credit load is twenty-one credits per term.", ev_load)
    assert v_word == "contradicted" and refs_word == ["reg"]

    # 4. Genuine conflicting active policies (comparable coverage) must still be detected
    ev_conflict = [
        Evidence(source_id="pol_a", text="The Merit stipend requires a cumulative GPA of 3.25 for undergraduate students.", retrieval_method="vector", confidence=0.9, source_trust_tier=1),
        Evidence(source_id="pol_b", text="The Merit stipend requires a cumulative GPA of 3.50 for undergraduate students.", retrieval_method="vector", confidence=0.9, source_trust_tier=1),
    ]
    v_conf, refs_conf, rat_conf = assess_claim_against_evidence("The Merit stipend requires a cumulative GPA of 3.25 for undergraduate students.", ev_conflict)
    assert v_conf == "contradicted"
    assert set(refs_conf) == {"pol_a", "pol_b"}
    assert "Conflicting active policies" in rat_conf

    # 5. Lower-ranked unrelated evidence must not generate false contradictions
    ev_low = [
        Evidence(source_id="att", text="A student may be dropped from a course after eight absences in a term.", retrieval_method="vector", confidence=0.9, source_trust_tier=1),
        Evidence(source_id="fees", text="Late registration fee is $75 for courses dropped after week 2.", retrieval_method="vector", confidence=0.5, source_trust_tier=1),
    ]
    v_low, refs_low, _ = assess_claim_against_evidence("A student may be dropped from a course after eight absences in a term.", ev_low)
    assert v_low == "supported" and refs_low == ["att"]

    # 6. NLI neutral fallback with empty evidence remains evidence-bound (insufficient_evidence)
    res_empty = FactVerificationAgent().execute(Claim(id="e1", text="Quiet hours start at 10 p.m.", type="factual-atomic", char_span=(0, 27)), [])
    assert res_empty.verdict == "insufficient_evidence"

    # 7. Existing date and course-code fixes remain intact
    assert extract_course_codes("CS-480") == {"cs480"}
    ev_date = [Evidence(source_id="cal", text="Fall 2025 Classes Begin: Monday, August 25, 2025.", retrieval_method="vector", confidence=0.9, source_trust_tier=1)]
    v_date, _ = deterministic_check("Fall 2025 classes begin on September 2, 2025.", "supported", ev_date)
    assert v_date == "contradicted"

