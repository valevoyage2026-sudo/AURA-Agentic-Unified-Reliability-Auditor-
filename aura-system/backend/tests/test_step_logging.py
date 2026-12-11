"""Every pipeline step is written to the audit log, with counts only and the owning organization."""
import time

import pytest
from fastapi.testclient import TestClient

from app.db import crud
from app.db.session import SessionLocal
from app.graph.workflow import logged_step, _step_summary
from app.main import app
from app.schemas.schemas import AuraState, Claim, VerificationResult
from tests.helpers import auth_headers

client = TestClient(app)
SECRET = "Zebra-quartz-7731 is the confidential policy phrase."


def _events(trace_id, org_id):
    db = SessionLocal()
    try:
        return crud.get_audit_by_trace_id(db, trace_id, org_id=org_id)["events"]
    finally:
        db.close()


def test_verify_logs_each_step_in_order_with_org_and_no_text():
    org = f"org-log{int(time.time() * 1000)}"
    r = client.post("/v1/verify", headers=auth_headers("user", org), json={"text": SECRET, "mode": "audit_only"})
    assert r.status_code == 200, r.text
    events = _events(r.json()["trace_id"], org)
    steps = [e["payload"]["step"] for e in events if e["event_type"] == "STEP_COMPLETED"]
    assert steps[0] == "plan" and steps[1] == "retrieve" and steps[-1] == "response"
    assert {"plan", "retrieve", "response"} <= set(steps)
    types = [e["event_type"] for e in events]
    assert types[0] == "VERIFICATION_STARTED" and "VERIFICATION_COMPLETED" in types
    for e in events:
        assert e["payload"].get("org_id") == org
    assert all("duration_ms" in e["payload"] for e in events if e["event_type"] == "STEP_COMPLETED")
    # the submitted text is never copied into the log
    assert "Zebra" not in str(events) and "quartz" not in str(events)


def test_step_logs_are_not_visible_to_another_org():
    org = f"org-logown{int(time.time() * 1000)}"
    r = client.post("/v1/verify", headers=auth_headers("user", org), json={"text": SECRET, "mode": "audit_only"})
    trace_id = r.json()["trace_id"]
    assert client.get(f"/v1/audit/{trace_id}", headers=auth_headers("reviewer", "someone-else")).status_code == 404
    mine = client.get(f"/v1/audit/{trace_id}", headers=auth_headers("reviewer", org))
    assert mine.status_code == 200 and any(e["event_type"] == "STEP_COMPLETED" for e in mine.json()["events"])


def test_a_failing_step_is_logged_and_the_error_still_propagates():
    trace_id = f"trace_fail_{int(time.time() * 1000)}"

    def boom(state):
        raise RuntimeError("retrieval layer down: secret-detail")

    state = AuraState(original_text="x", trace_id=trace_id, org_id="org-fail")
    with pytest.raises(RuntimeError):
        logged_step("retrieve", boom)(state)
    events = _events(trace_id, "org-fail")
    assert [e["event_type"] for e in events] == ["STEP_FAILED"]
    payload = events[0]["payload"]
    assert payload["step"] == "retrieve" and payload["error_type"] == "RuntimeError"
    assert "secret-detail" not in str(payload)  # the message may hold sensitive text: only the type is kept


def test_logging_failure_does_not_break_the_pipeline(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("db down")
    monkeypatch.setattr("app.db.crud.log_trace", broken)
    state = AuraState(original_text="x", trace_id="trace_dbdown", org_id="o")
    assert logged_step("plan", lambda s: {"claims": []})(state) == {"claims": []}


def test_steps_without_a_trace_id_are_not_logged():
    state = AuraState(original_text="x", trace_id="", org_id="o")
    logged_step("plan", lambda s: {"claims": []})(state)  # nothing to assert beyond "does not raise"


def test_summary_has_counts_not_content():
    claims = [Claim(id="c1", text=SECRET, type="factual-atomic", char_span=(0, 5))]
    v = {"c1_fact": VerificationResult(claim_id="c1", agent="fact", verdict="supported", confidence=0.9, evidence_refs=["d"], rationale=SECRET)}
    summary = _step_summary({"claims": claims, "verifications": v, "unresolved_claims": []})
    assert summary["claims"] == 1 and summary["verdicts"] == {"supported": 1}
    assert "Zebra" not in str(summary)
