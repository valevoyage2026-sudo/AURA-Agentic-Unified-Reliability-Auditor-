from app.core.compliance_service import compliance_service, INGESTED_DOCUMENTS_STORE
from app.schemas.schemas import AuditReportRequest, DocumentIngestRequest

ORG = "org_ctx_test"


def test_evidence_details_carry_the_surrounding_section():
    try:
        compliance_service.ingest_document(
            DocumentIngestRequest(
                title="Refunds", domain="academic",
                content="Refund rules. The late registration fee is 50 dollars per course. Fees are due in week one."),
            org_id=ORG)
        report = compliance_service.audit_report(
            AuditReportRequest(title="t", domain="academic", document_text="The late registration fee is 50 dollars per course."),
            org_id=ORG)
        ev = report.claims_breakdown[0]["evidence_details"][0]
        assert ev["title"] == "Refunds"
        assert ev["snippet"] in ev["context"]
        assert "Refund rules." in ev["context"]  # more of the section than the matched sentence
    finally:
        for k in [k for k, d in INGESTED_DOCUMENTS_STORE.items() if d.get("org_id") == ORG]:
            del INGESTED_DOCUMENTS_STORE[k]
