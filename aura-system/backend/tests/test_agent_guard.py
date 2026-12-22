"""Guardrail 1: BaseVerificationAgent.execute() timeout, retry, validation and fallback."""
import time

from app.agents.base import BaseVerificationAgent
from app.schemas.schemas import Claim, VerificationResult


def _claim():
    return Claim(id="c1", text="Fees are due in May.", type="factual-atomic", span=(0, 20))


class _Agent(BaseVerificationAgent):
    def __init__(self, name, behaviours):
        super().__init__(agent_name=name)
        self.behaviours = list(behaviours)
        self.calls = 0

    def run(self, claim, evidence):
        self.calls += 1
        b = self.behaviours.pop(0)
        if callable(b):
            return b(claim)
        return b


def _ok(claim, agent="fact"):
    return VerificationResult(claim_id=claim.id, agent=agent, verdict="supported", confidence=0.9, evidence_refs=["e1"], rationale="e1")


def test_retry_then_success():
    events = []
    a = _Agent("fact", [lambda c: (_ for _ in ()).throw(RuntimeError("x")), lambda c: _ok(c)])
    res = a.execute(_claim(), [], lambda n, p: events.append(n))
    assert res.verdict == "supported" and a.calls == 2 and events == ["AGENT_RETRY"]


def test_exhausted_returns_defined_failure_value():
    events = []
    boom = lambda c: (_ for _ in ()).throw(RuntimeError("x"))
    fact = _Agent("fact", [boom, boom])
    assert fact.execute(_claim(), [], lambda n, p: events.append(n)).verdict == "insufficient_evidence"
    assert events == ["AGENT_RETRY", "AGENT_FALLBACK"]
    contra = _Agent("contradiction", [boom, boom])
    res = contra.execute(_claim(), [])
    assert res.verdict == "n/a" and res.rationale.startswith("infra_failure")


def test_timeout_falls_back():
    slow = lambda c: time.sleep(0.5) or _ok(c)
    a = _Agent("fact", [slow, slow])
    res = a.execute(_claim(), [], timeout=0.05)
    assert res.verdict == "insufficient_evidence" and "timeout" in res.rationale


def test_invalid_output_rejected():
    a = _Agent("fact", [None, _ok(_claim(), agent="citation")])
    res = a.execute(_claim(), [])
    assert res.rationale.startswith("infra_failure: invalid")


# --- deterministic numeric / unit check (guardrail 2) ---
from app.agents.skills import deterministic_check, extract_values, split_segments
from app.schemas.schemas import Evidence


def _ev(text):
    return [Evidence(source_id="d1", text=text, retrieval_method="vector", confidence=0.9,
                     source_trust_tier=1, last_verified="2026-01-01")]


def test_spelled_out_numbers_match_digits():
    assert "3" in extract_values("limited to three (3) courses")


def test_wrong_number_with_same_unit_is_contradicted():
    v, _ = deterministic_check("Grades may be replaced in at most 4 courses.", "supported",
                               _ev("Grade replacement is limited to three (3) courses."))
    assert v == "contradicted"


def test_business_vs_calendar_days_is_contradicted():
    v, _ = deterministic_check("Appeal within 10 business days.", "supported", _ev("within 10 calendar days of the decision"))
    assert v == "contradicted"


def test_absent_number_downgrades_to_insufficient():
    v, _ = deterministic_check("The fee is $75.", "supported", _ev("Fees are listed in the schedule."))
    assert v == "insufficient_evidence"


def test_matching_numbers_keep_supported_and_never_upgrade():
    assert deterministic_check("The cap is 3 courses.", "supported", _ev("limited to three (3) courses"))[0] == "supported"
    # A differing number in applicable evidence is a contradiction, but the check never upgrades to "supported".
    assert deterministic_check("The cap is 4 courses.", "insufficient_evidence", _ev("limited to 3 courses"))[0] == "contradicted"


def test_title_line_is_not_evidence():
    segs = split_segments("Grading, GPA and Repeat Courses Policy (Revised)\n\nGrade replacement is limited to 3 courses.")
    assert all("limited to 3" in s for s in segs)


def test_page_running_header_is_not_evidence():
    segs = split_segments("KVU-ACAD-006  |  Grading Policy (Revised)  |  Version 2.1 Page 1\nGrade replacement is limited to 3 courses.")
    assert all("Page 1" not in s for s in segs)


# --- Guardrail 2: LLM verdict validation ---
import json as _json
from app.agents.skills import validate_llm_verdict


def _raw(**kw):
    base = {"verdict": "supported", "confidence": 0.9, "evidence_refs": ["p1"], "rationale": "matches p1"}
    base.update(kw)
    return _json.dumps(base)


def test_valid_verdict_accepted_and_confidence_clamped():
    out = validate_llm_verdict(_raw(confidence=7), ["p1", "p2"])
    assert out == ("supported", 1.0, ["p1"], "matches p1")


def test_rejects_bad_output():
    for raw in ["", "not json", "[]", _raw(verdict="maybe"), _raw(confidence="high"),
                _raw(rationale=" "), _raw(evidence_refs=[]), _raw(evidence_refs=["ghost"]),
                _raw(verdict="contradicted", evidence_refs=None)]:
        assert validate_llm_verdict(raw, ["p1"]) is None


def test_insufficient_needs_no_refs():
    out = validate_llm_verdict(_raw(verdict="insufficient_evidence", evidence_refs=[]), ["p1"])
    assert out and out[0] == "insufficient_evidence"


from app.agents.skills import deterministic_check
from app.schemas.schemas import Evidence


def _evp(text, sid="p1"):
    return Evidence(source_id=sid, text=text, retrieval_method="vector", confidence=0.9, source_trust_tier=1)


def test_day_type_judged_against_best_matching_passage():
    claim = "A student has 10 business days from the date the decision was sent to file an appeal."
    ev = [_evp("Appeal within 10 calendar days of the date the decision was sent", "a"),
          _evp("Decisions may be appealed within 10 business days", "b")]
    assert deterministic_check(claim, "supported", ev)[0] == "contradicted"


def test_rate_unit_must_sit_next_to_the_amount():
    claim = "The late return fee for laptops is $15.00 per day."
    ev = [_evp("A $15.00 processing fee is charged"), _evp("Laptops .... $5.00 per day")]
    assert deterministic_check(claim, "supported", ev)[0] == "insufficient_evidence"
    ok = [_evp("Laptops .... $15.00 per day")]
    assert deterministic_check(claim, "supported", ok)[0] == "supported"


from app.agents.skills import assess_claim_against_evidence


def test_passage_matching_three_values_beats_looser_conflicting_passages():
    claim = "The scholarship requires a GPA of 3.30, 15 credits per term, and pays $4,000 per term for up to 6 terms."
    ev = [_evp("scholarship: STEM | minimum cumulative gpa: 3.30 | minimum credits per term: 15 | award per term usd: 4000 | renewal limit terms: 6", "csv"),
          _evp("The Dean's Merit Scholarship awards $3,500 per term: Recipients must keep a cumulative GPA of at least 3.30 and complete at least 15 credits each term", "pdf")]
    assert assess_claim_against_evidence(claim, ev)[0] == "supported"


def test_numbers_in_unrelated_passages_do_not_satisfy_a_claim():
    claim = "Graduation requires 100 total credits and a cumulative GPA of at least 2.00."
    ev = [_evp("A minimum cumulative GPA of 2.00 is required for graduation", "a"),
          _evp("Maximum fine per item is $100.00 for devices", "b")]
    assert deterministic_check(claim, "supported", ev)[0] == "insufficient_evidence"


def test_out_of_scope_subject_and_population_abstain_even_if_llm_opines(monkeypatch):
    """Q31n, N03n, N04n must return insufficient_evidence even if LLM returns a confident verdict."""
    from app.agents import skills

    monkeypatch.setattr(
        skills.llm_client,
        "generate",
        lambda *a, **kw: _raw(verdict="contradicted", evidence_refs=["d1"], rationale="LLM opinion"),
    )

    # Q31n: parking fine vs library fine
    v_q31, _, _, _ = skills.check_entailment(
        "The fine for parking in a faculty space is $180.",
        _ev("OVERDUE FINES: General collection books $0.25 per day, maximum fine $20.00."),
    )
    assert v_q31 == "insufficient_evidence"

    # N03n: graduate degree vs undergraduate course repeat
    v_n03, _, _, _ = skills.check_entailment(
        "Students may replace grades in at most 2 courses after completing a graduate degree.",
        _ev("A student may repeat a course a maximum of two times, for three attempts in total."),
    )
    assert v_n03 == "insufficient_evidence"

    # N04n: athletes vs general need-based grant
    v_n04, _, _, _ = skills.check_entailment(
        "A scholarship requires a cumulative GPA of 2.50 and pays $1,000 per term for athletes.",
        _ev("Founders Need-Based Grant requires a cumulative GPA of at least 2.50 and awards $2,000 per term."),
    )
    assert v_n04 == "insufficient_evidence"

    # Control: applicable evidence genuinely contradicts the claim
    v_ctrl, _, _, _ = skills.check_entailment(
        "Students may replace grades in at most 4 courses under the revised grading policy.",
        _ev("Grade replacement is limited to 3 courses under the revised grading policy."),
    )
    assert v_ctrl == "contradicted"


def test_q24_value_match_passes_scope_gate(monkeypatch):
    """Q24+ ('late return fee' vs 'OVERDUE FINES') must pass the scope gate via value match."""
    from app.agents import skills

    monkeypatch.setattr(skills, "predict_nli_entailment", lambda *a, **kw: None)
    monkeypatch.setattr(
        skills.llm_client,
        "generate",
        lambda *a, **kw: _raw(verdict="supported", evidence_refs=["d1"], rationale="matches $5/day and $100 max"),
    )
    ev = _ev(
        "OVERDUE FINES General collection books $0.25 per day Laptops and tablets $5.00 per day Maximum fine per item $20.00 for books; $100.00 for devices"
    )
    v, _, _, _ = skills.check_entailment("The late return fee is $5.00 per day, up to a maximum of $100.00.", ev)
    assert v == "supported"


def test_paired_week_scope_q08_week3_vs_week1():
    """Week 3 rule supports 60% and contradicts 100%; Week 1 row (100%) must do neither for a Week 3 claim."""
    from app.agents import skills

    ev_both = [
        Evidence(
            source_id="refund",
            text="Withdrawal_and_Refund_Schedule_2026-2027.pdf | Week of term Fall 2026 dates Tuition refund: Week 3 Sep 7 - Sep 13 60%",
            retrieval_method="vector",
            confidence=0.9,
            source_trust_tier=1,
        ),
        Evidence(
            source_id="refund",
            text="Withdrawal_and_Refund_Schedule_2026-2027.pdf | Week of term Fall 2026 dates Tuition refund: Week 1 Aug 24 - Aug 30 100%",
            retrieval_method="vector",
            confidence=0.9,
            source_trust_tier=1,
        ),
    ]
    v_pos, _, _, _ = skills.check_entailment(
        "A student who withdraws in week 3 of Fall 2026 receives a 60% tuition refund.",
        ev_both,
    )
    assert v_pos == "supported"

    v_neg, _, _, _ = skills.check_entailment(
        "A student who withdraws in week 3 of Fall 2026 receives a 100% tuition refund.",
        ev_both,
    )
    assert v_neg == "contradicted"

    # Week 1 row alone must not settle a Week 3 claim
    v_week1_only, _, _, _ = skills.check_entailment(
        "A student who withdraws in week 3 of Fall 2026 receives a 100% tuition refund.",
        [ev_both[1]],
    )
    assert v_week1_only == "insufficient_evidence"


def test_q28_inclusive_limit_and_q11_compound_passages(monkeypatch):
    """Q28+ ('up to 15%') must not be contradicted by complementary 'above 15%'; Q11+ compound clauses hand off to LLM."""
    from app.agents import skills

    ev_q28 = [
        Evidence(
            source_id="thesis",
            text="Thesis_and_Research_Requirements.pdf | Length and Format: A similarity score up to 15% (excluding references and quoted material) is accepted without further review.",
            retrieval_method="vector",
            confidence=0.9,
            source_trust_tier=1,
        ),
        Evidence(
            source_id="thesis",
            text="Thesis_and_Research_Requirements.pdf | Length and Format: A score above 15% requires a written review by the advisor.",
            retrieval_method="vector",
            confidence=0.9,
            source_trust_tier=1,
        ),
    ]
    # Ensure Q28+ hands off to LLM (not contradicted by 'above 15%')
    monkeypatch.setattr(
        skills.llm_client,
        "generate",
        lambda *a, **kw: _raw(verdict="supported", evidence_refs=["thesis"], rationale="up to 15% accepted"),
    )
    v_q28, _, _, _ = skills.check_entailment(
        "Up to 15% similarity is accepted in a thesis without further review.",
        ev_q28,
    )
    assert v_q28 == "supported"

    ev_q11 = [
        Evidence(
            source_id="transfer",
            text="Transfer_Credit_Policy.pdf | Only courses completed with a grade of C (2.0) or higher are accepted.",
            retrieval_method="vector",
            confidence=0.9,
            source_trust_tier=1,
        ),
        Evidence(
            source_id="transfer",
            text="Transfer_Credit_Policy.pdf | A maximum of 60 credits may be transferred toward a bachelor's degree.",
            retrieval_method="vector",
            confidence=0.9,
            source_trust_tier=1,
        ),
    ]
    assert skills.predict_nli_entailment(
        "A student may transfer in at most 60 credits, and the minimum accepted grade is C (2.0).",
        ev_q11,
    ) is None
    monkeypatch.setattr(
        skills.llm_client,
        "generate",
        lambda *a, **kw: _raw(verdict="supported", evidence_refs=["transfer"], rationale="60 credits and C (2.0) supported"),
    )
    v_q11, _, _, _ = skills.check_entailment(
        "A student may transfer in at most 60 credits, and the minimum accepted grade is C (2.0).",
        ev_q11,
    )
    assert v_q11 == "supported"


def test_normalization_qualifiers_and_q19_compound_same_policy():
    """ISO vs text dates normalize equal; same-policy compound passages (Q19+) pass scope gate without mixing sources."""
    from app.agents import skills

    assert skills.extract_values("2026-10-30") == skills.extract_values("October 30, 2026")
    assert skills.extract_values("4,000.00") == skills.extract_values("4000")

    # Q19+: two segments from the same policy jointly satisfy 120 credits + 2.00 GPA
    ev_q19 = [
        Evidence(
            source_id="grad_policy",
            text="Graduation_Requirements_Policy.pdf: Credit Requirements A minimum of 120 credits in total.",
            retrieval_method="vector",
            confidence=0.9,
            source_trust_tier=1,
        ),
        Evidence(
            source_id="grad_policy",
            text="Graduation_Requirements_Policy.pdf: A minimum cumulative GPA of 2.00 and a minimum GPA of 2.25 in major courses.",
            retrieval_method="vector",
            confidence=0.9,
            source_trust_tier=1,
        ),
    ]
    assert skills._has_applicable_evidence(
        "Graduation requires 120 total credits and a cumulative GPA of at least 2.00.",
        ev_q19,
    ) is True

    # Splitting across DIFFERENT policies must NOT satisfy the compound same-source check
    ev_mixed = [
        Evidence(source_id="doc_a", text="Graduation_Requirements_Policy.pdf: A minimum of 120 credits in total.", retrieval_method="vector", confidence=0.9, source_trust_tier=1),
        Evidence(source_id="doc_b", text="Academic_Probation_Policy.pdf: A cumulative GPA of 2.00.", retrieval_method="vector", confidence=0.9, source_trust_tier=1),
    ]
    assert skills._has_applicable_evidence(
        "Graduation requires 120 total credits and a cumulative GPA of at least 2.00.",
        ev_mixed,
    ) is False


def test_degraded_mode_is_visible_in_report_and_certificate():
    from app.agents.skills import DEGRADED_NOTE, is_degraded
    from app.core.certificate_pdf import build_certificate_pdf
    from app.schemas.schemas import ComplianceAuditReport

    assert is_degraded(f"neutral. [{DEGRADED_NOTE}]") and is_degraded("verification_error")
    assert not is_degraded("Claim matches the passage.")
    base = dict(trace_id="t1", document_title="d", domain="general", overall_score=0.5, bucket="borderline",
                total_claims=2, reliable_claims_count=1, borderline_claims_count=1, unreliable_claims_count=0,
                audit_hash="h", timestamp="2026-12-22T00:00:00+00:00")
    claim = {"claim_id": "c", "text": "x", "verdict": "supported", "confidence": 0.9, "evidence_details": []}
    report = ComplianceAuditReport(**base, claims_breakdown=[claim, {**claim, "claim_id": "d", "degraded": True}])
    assert report.degraded_claims_count == 1
    assert report.model_dump()["degraded_claims_count"] == 1  # present in the API payload
    assert build_certificate_pdf(report).startswith(b"%PDF")


def test_duration_units_and_date_formats_are_normalised():
    from app.agents.skills import compare_claim_to_segment, extract_full_dates, extract_values

    assert extract_values("within 2 weeks") == extract_values("within 14 calendar days")
    assert extract_values("48 hours") == extract_values("2 days")
    assert extract_values("10 business days") == extract_values("10 calendar days")  # told apart by the day-type check
    assert extract_full_dates("on 10/30/2026") == extract_full_dates("October 30th, 2026") == {(2026, 10, 30)}
    seg = "Appeals: A student has 14 calendar days to file an appeal of a grade decision."
    assert compare_claim_to_segment("A student has 2 weeks to file an appeal of a grade decision.", seg)[0] == "supported"
    assert compare_claim_to_segment("A student has 3 weeks to file an appeal of a grade decision.", seg)[0] == "contradicted"


def test_units_and_magnitudes_are_normalised():
    from app.agents.skills import compare_claim_to_segment, extract_values

    for a, b in [("$4k", "$4,000"), ("4 thousand dollars", "4000 usd"), ("$1.5 million", "1500000"),
                 ("90 minutes", "1.5 hours"), ("5280 feet", "1 mile"), ("2 km", "2000 meters"),
                 ("1 gigabyte", "1000 MB"), ("3 feet", "36 inches"), ("15%", "fifteen percent")]:
        assert extract_values(a) == extract_values(b), (a, b)
    assert extract_values("2 km") != extract_values("3 km")
    seg = "Fees: The scholarship pays $4,000 per term to eligible students."
    assert compare_claim_to_segment("The scholarship pays $4k per term to eligible students.", seg)[0] == "supported"
    assert compare_claim_to_segment("The scholarship pays $5k per term to eligible students.", seg)[0] == "contradicted"
