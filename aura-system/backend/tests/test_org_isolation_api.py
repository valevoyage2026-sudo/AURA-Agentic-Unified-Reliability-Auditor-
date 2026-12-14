"""API-level tenant isolation: traces, pipeline config and /v1/verify evidence scope."""
import time
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.db import crud
from app.db.session import SessionLocal
from app.main import app
from app.schemas.schemas import AuraState
from tests.helpers import auth_headers

client = TestClient(app)


def _uniq(prefix):
    return f"{prefix}{int(time.time() * 1000)}"


def test_verify_passes_caller_org_into_pipeline():
    org = _uniq("org-v")
    seen = {}

    def fake_invoke(state):
        seen["org_id"] = state["org_id"]
        return AuraState(**state).model_dump()

    with patch("app.api.v1.endpoints.verify.app_graph.invoke", side_effect=fake_invoke):
        r = client.post("/v1/verify", headers=auth_headers("user", org), json={"text": "CS 101 is required.", "mode": "audit_only"})
    assert r.status_code == 200, r.text
    assert seen["org_id"] == org


def test_trace_audit_visible_only_to_owning_org():
    owner, other = _uniq("org-own"), _uniq("org-oth")
    with patch("app.api.v1.endpoints.verify.app_graph.invoke", side_effect=lambda s: AuraState(**s).model_dump()):
        r = client.post("/v1/verify", headers=auth_headers("user", owner), json={"text": "CS 101 is required.", "mode": "audit_only"})
    trace_id = r.json()["trace_id"]
    assert client.get(f"/v1/audit/{trace_id}", headers=auth_headers("reviewer", owner)).status_code == 200
    assert client.get(f"/v1/audit/{trace_id}", headers=auth_headers("reviewer", other)).status_code == 404


def test_trace_with_no_recorded_owner_is_not_served():
    """Fail closed: a trace whose events carry no org_id must not be readable by any organization."""
    db = SessionLocal()
    try:
        trace_id = _uniq("trace_orphan")
        crud.log_trace(db, trace_id, "SOMETHING", {"note": "no owner recorded"})
        assert crud.get_audit_by_trace_id(db, trace_id, org_id="any-org")["events"] == []
    finally:
        db.close()


def test_pipeline_config_is_per_org():
    a, b = _uniq("org-ca"), _uniq("org-cb")
    ha, hb = auth_headers("reviewer", a), auth_headers("reviewer", b)
    default = client.get("/v1/config/pipeline", headers=hb).json()
    changed = {**default, "evaluator": {**default["evaluator"], "threshold_reliable": 0.99}}
    assert changed != default
    assert client.post("/v1/config/pipeline", headers=ha, json=changed).status_code == 200
    assert client.get("/v1/config/pipeline", headers=hb).json() == default
    assert client.get("/v1/config/pipeline", headers=ha).json()["evaluator"]["threshold_reliable"] == 0.99
