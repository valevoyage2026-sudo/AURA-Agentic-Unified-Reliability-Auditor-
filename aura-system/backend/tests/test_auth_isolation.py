"""Authentication, role checks, organization isolation and the reviewer queue."""

import time
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core import auth
from app.core.compliance_service import compliance_service
from app.db.session import SessionLocal
from app.db import crud
from app.main import app
from app.schemas.schemas import AuditReportRequest
from tests.helpers import auth_headers

client = TestClient(app)


def test_requests_without_token_are_rejected():
    assert client.get("/v1/audit/metrics").status_code == 401
    assert client.post("/v1/audit/report", json={"title": "t", "domain": "academic", "document_text": "x"}).status_code == 401
    assert client.post("/v1/verify", json={"text": "x", "mode": "audit_only"}).status_code == 401


def test_forged_and_expired_tokens_rejected():
    good = auth_headers("reviewer")["Authorization"]
    forged = good[:-3] + ("AAA" if not good.endswith("AAA") else "BBB")
    assert client.get("/v1/audit/metrics", headers={"Authorization": forged}).status_code == 401
    expired = auth.create_access_token("u", "e@x.io", "E", "reviewer", "default", ttl_minutes=-1)
    assert client.get("/v1/audit/metrics", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    # the old header trick no longer grants a role
    assert client.get("/v1/audit/metrics", headers={"X-AURA-Role": "officer"}).status_code == 401


def test_user_cannot_use_reviewer_routes():
    h = auth_headers("user")
    assert client.get("/v1/reviews", headers=h).status_code == 403
    assert client.get("/v1/audit/metrics", headers=h).status_code == 403


def test_password_hashing_roundtrip():
    stored = auth.hash_password("correct horse")
    assert auth.verify_password("correct horse", stored)
    assert not auth.verify_password("wrong", stored)


def test_login_and_me():
    db = SessionLocal()
    try:
        crud.ensure_default_org(db)
        email = f"login{int(time.time() * 1000)}@example.com"
        crud.create_user(db, email, "Lena", "reviewer", "default", password_hash=auth.hash_password("pw-12345"))
    finally:
        db.close()
    bad = client.post("/v1/auth/login", json={"email": email, "password": "nope"})
    assert bad.status_code == 401
    ok = client.post("/v1/auth/login", json={"email": email, "password": "pw-12345"})
    assert ok.status_code == 200
    body = ok.json()
    assert body["user"]["role"] == "reviewer" and body["organization"]["org_id"] == "default"
    me = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200 and me.json()["user"]["email"] == email


def test_demo_login_disabled_by_default():
    assert client.post("/v1/auth/demo", json={"role": "user"}).status_code == 404


def test_organizations_are_isolated():
    a, b = auth_headers("reviewer", "org-alpha"), auth_headers("reviewer", "org-beta")
    up = client.post("/v1/documents/ground_truth/upload", headers=a,
                     data={"domain": "academic"}, files={"file": ("p.txt", b"Library fines are $5 per day.", "text/plain")})
    assert up.status_code == 200
    doc_id = up.json()["doc_id"]
    assert doc_id in [d["doc_id"] for d in client.get("/v1/documents/ground_truth/list", headers=a).json()["documents"]]
    assert doc_id not in [d["doc_id"] for d in client.get("/v1/documents/ground_truth/list", headers=b).json()["documents"]]
    assert client.get(f"/v1/documents/ground_truth/{doc_id}", headers=b).status_code == 404

    report = compliance_service.audit_report(
        AuditReportRequest(title="t", domain="academic", document_text="Library fines are $5 per day."), org_id="org-alpha")
    assert client.post("/v1/audit/export", headers=b, json={"trace_id": report.trace_id, "format": "json"}).status_code == 404
    assert client.post("/v1/audit/export", headers=a, json={"trace_id": report.trace_id, "format": "json"}).status_code == 200
    assert all(r["trace_id"] != report.trace_id for r in client.get("/v1/audit/reports", headers=b).json()["reports"])


def test_reviewer_queue_and_decision():
    org = f"org-q{int(time.time() * 1000)}"
    h = auth_headers("reviewer", org)
    report = compliance_service.audit_report(
        AuditReportRequest(title="Queue", domain="academic", document_text="The moon is made of cheese."), org_id=org)
    queue = client.get("/v1/reviews", headers=h).json()
    assert queue["total"] >= 1
    item = queue["items"][0]
    assert client.get("/v1/reviews", headers=auth_headers("reviewer", "other-org")).json()["total"] == 0
    # override without a reason is rejected
    bad = client.post(f"/v1/reviews/{item['trace_id']}/{item['claim_id']}", headers=h, json={"decision": "override"})
    assert bad.status_code == 422
    ok = client.post(f"/v1/reviews/{item['trace_id']}/{item['claim_id']}", headers=h, json={"decision": "confirm"})
    assert ok.status_code == 200
    assert client.get("/v1/reviews", headers=h).json()["total"] == queue["total"] - 1
    assert client.post(f"/v1/reviews/{item['trace_id']}/{item['claim_id']}", headers=auth_headers("reviewer", "other-org"),
                       json={"decision": "confirm"}).status_code == 404


def test_register_org_and_add_member():
    stamp = int(time.time() * 1000)
    body = {"org_name": f"Acme Records {stamp}", "name": "Ada", "email": f"ada{stamp}@acme.io", "password": "longenough1"}
    r = client.post("/v1/auth/register-org", json=body)
    assert r.status_code == 201
    data = r.json()
    assert data["user"]["role"] == "reviewer" and data["organization"]["name"].startswith("Acme")
    org_id = data["organization"]["org_id"]
    h = {"Authorization": f"Bearer {data['access_token']}"}
    assert client.post("/v1/auth/register-org", json=body).status_code == 409
    assert client.post("/v1/auth/register-org", json={**body, "email": "x@y.io", "password": "short"}).status_code == 422
    m = client.post("/v1/auth/members", headers=h, json={"name": "Bo", "email": f"bo{stamp}@acme.io", "role": "user", "password": "longenough1"})
    assert m.status_code == 201 and m.json()["org_id"] == org_id
    assert client.post("/v1/auth/members", headers=auth_headers("user"), json={"name": "C", "email": "c@acme.io", "password": "longenough1"}).status_code == 403
    login = client.post("/v1/auth/login", json={"email": f"bo{stamp}@acme.io", "password": "longenough1"})
    assert login.json()["organization"]["org_id"] == org_id


def test_report_lists_referenced_documents_with_dates_and_no_web_sources():
    org = f"org-ref{int(time.time() * 1000)}"
    h = auth_headers("reviewer", org)
    client.post("/v1/documents/ground_truth/upload", headers=h, data={"domain": "academic"},
                files={"file": ("fees.txt", b"Library fines are $5 per day.", "text/plain")})
    report = compliance_service.audit_report(
        AuditReportRequest(title="R", domain="academic", document_text="Library fines are $5 per day. The moon is made of cheese."), org_id=org)
    assert report.referenced_documents, "supported statement should cite its policy"
    ref = report.referenced_documents[0]
    assert ref["title"] == "fees.txt" and ref["last_updated"] and ref["version"] == 1
    blob = str(report.claims_breakdown).lower()
    assert "wikipedia" not in blob and "duckduckgo" not in blob and "arxiv" not in blob
