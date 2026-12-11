"""Policies and reports survive a restart: the loader rebuilds the in-memory caches from the audit store."""
from app.core import compliance_service as cs
from app.db import session as db_session
from app.schemas.schemas import DocumentIngestRequest, AuditReportRequest


def test_restart_restores_policies_and_reports(monkeypatch):
    org = "restore_org"
    doc = cs.compliance_service.ingest_document(
        DocumentIngestRequest(title="Late Policy", content="Late work loses 10% per day.", domain="academic"),
        org_id=org,
    )
    report = cs.compliance_service.audit_report(
        AuditReportRequest(title="R", document_text="Late work loses 10% per day.", domain="academic"), org_id=org,
    )

    # Simulate a restart: empty caches, then reload from the (here SQLite) store.
    cs.INGESTED_DOCUMENTS_STORE.clear()
    cs.COMPLIANCE_AUDIT_STORE.clear()
    monkeypatch.setattr(db_session, "PERSISTENT", True)
    loaded = cs.load_state_from_db()

    assert loaded["policies"] >= 1 and loaded["reports"] >= 1
    assert doc.doc_id in cs.INGESTED_DOCUMENTS_STORE
    restored = cs.COMPLIANCE_AUDIT_STORE[report.trace_id]
    assert restored.org_id == org
    assert restored.audit_hash == report.audit_hash
    assert restored.policy_versions == report.policy_versions
