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
    assert deterministic_check("The cap is 4 courses.", "insufficient_evidence", _ev("limited to 3 courses"))[0] == "insufficient_evidence"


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
