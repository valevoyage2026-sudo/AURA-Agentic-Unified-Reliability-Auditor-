from app.core.compliance_service import compliance_service, INGESTED_DOCUMENTS_STORE
from app.schemas.schemas import DocumentIngestRequest


def _ingest(org, title, text, category=None):
    meta = {"category_id": category} if category else {}
    return compliance_service.ingest_document(
        DocumentIngestRequest(title=title, domain="academic", content=text, metadata=meta), org_id=org)


def test_evidence_is_limited_to_chosen_categories():
    org = "org_cat_test"
    try:
        _ingest(org, "fees", "The late registration fee is 50 dollars per course.", "cat_a")
        _ingest(org, "exams", "The late registration fee is 75 dollars per course.", "cat_b")
        claim = "The late registration fee is 50 dollars per course."
        both = compliance_service.find_policy_evidence(claim, org)
        only_a = compliance_service.find_policy_evidence(claim, org, category_ids=["cat_a"])
        assert {e.source_id for e in both} != {e.source_id for e in only_a}
        assert len(only_a) == 1 and "50 dollars" in only_a[0].text
        assert compliance_service.find_policy_evidence(claim, org, category_ids=["cat_none"]) == []
    finally:
        for k in [k for k, d in INGESTED_DOCUMENTS_STORE.items() if d.get("org_id") == org]:
            del INGESTED_DOCUMENTS_STORE[k]


def test_set_document_category_is_org_scoped():
    org = "org_cat_move"
    try:
        doc = _ingest(org, "a", "Attendance must stay above 75 percent in every course.")
        assert compliance_service.set_document_category(doc.doc_id, "cat_x", org) is True
        assert INGESTED_DOCUMENTS_STORE[doc.doc_id]["metadata"]["category_id"] == "cat_x"
        assert compliance_service.set_document_category(doc.doc_id, "cat_x", "other_org") is False
        assert compliance_service.set_document_category(doc.doc_id, None, org) is True
        assert "category_id" not in INGESTED_DOCUMENTS_STORE[doc.doc_id]["metadata"]
    finally:
        INGESTED_DOCUMENTS_STORE.pop(doc.doc_id, None)


def test_policy_preview_is_org_scoped():
    mine, other = "org_prev_a", "org_prev_b"
    try:
        doc = _ingest(mine, "Fees", "The late registration fee is 50 dollars per course.")
        assert compliance_service.get_policy(doc.doc_id, mine, {})["content"].startswith("The late")
        assert compliance_service.get_policy(doc.doc_id, other, {}) is None
        assert [p["title"] for p in compliance_service.list_policies(mine, {})] == ["Fees"]
        assert compliance_service.list_policies(other, {}) == []
    finally:
        INGESTED_DOCUMENTS_STORE.pop(doc.doc_id, None)
