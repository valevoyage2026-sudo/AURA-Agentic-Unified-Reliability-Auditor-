import pytest
from app.core.compliance_service import compliance_service, INGESTED_DOCUMENTS_STORE
from app.schemas.schemas import DocumentIngestRequest

CLAIM = "Students may replace grades in at most 4 courses."


def _ingest(org, title, text):
    return compliance_service.ingest_document(
        DocumentIngestRequest(title=title, domain="academic", content=text), org_id=org)


def _cleanup(org):
    for k in [k for k, d in INGESTED_DOCUMENTS_STORE.items() if d.get("org_id") == org]:
        del INGESTED_DOCUMENTS_STORE[k]


def test_superseded_policy_is_never_evidence_but_stays_listed():
    org = "org_sup_a"
    try:
        old = _ingest(org, "Grading", "Students may replace grades in at most 4 courses.")
        new = _ingest(org, "Grading Revised", "Students may replace grades in at most 3 courses.")
        assert {e.source_id for e in compliance_service.find_policy_evidence(CLAIM, org)} == {old.doc_id, new.doc_id}
        compliance_service.set_superseded_by(old.doc_id, new.doc_id, org)
        assert {e.source_id for e in compliance_service.find_policy_evidence(CLAIM, org)} == {new.doc_id}
        listed = {p["doc_id"]: p for p in compliance_service.list_policies(org, {})}
        assert listed[old.doc_id]["superseded_by"] == new.doc_id and listed[new.doc_id]["superseded_by"] is None
        compliance_service.set_superseded_by(old.doc_id, None, org)  # active again
        assert old.doc_id in {e.source_id for e in compliance_service.find_policy_evidence(CLAIM, org)}
    finally:
        _cleanup(org)


def test_supersession_is_validated_and_org_scoped():
    org = "org_sup_b"
    try:
        a = _ingest(org, "A", "Students may replace grades in at most 4 courses.")
        b = _ingest(org, "B", "Students may replace grades in at most 3 courses.")
        with pytest.raises(ValueError):
            compliance_service.set_superseded_by(a.doc_id, a.doc_id, org)
        with pytest.raises(ValueError):
            compliance_service.set_superseded_by(a.doc_id, "missing", org)
        with pytest.raises(ValueError):
            compliance_service.set_superseded_by(a.doc_id, b.doc_id, "other_org")
        compliance_service.set_superseded_by(a.doc_id, b.doc_id, org)
        with pytest.raises(ValueError):  # loop: B replaced by A while A is replaced by B
            compliance_service.set_superseded_by(b.doc_id, a.doc_id, org)
    finally:
        _cleanup(org)
