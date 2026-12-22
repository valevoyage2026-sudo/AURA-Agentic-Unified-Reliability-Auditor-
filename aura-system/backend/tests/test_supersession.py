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


def test_term_scoped_calendars_do_not_cross_match():
    """Fall 2025 calendar must not validate a Fall 2026 claim when Fall 2026 calendar contradicts it."""
    from app.agents.skills import assess_claim_against_evidence
    from app.schemas.schemas import Evidence

    ev_2025 = Evidence(
        source_id="cal_2025",
        text="Academic_Calendar_2025-2026.pdf | Fall Semester 2025: Last day to withdraw with a W grade Friday, October 31, 2025",
        retrieval_method="vector",
        confidence=0.9,
        source_trust_tier=1,
    )
    ev_2026 = Evidence(
        source_id="cal_2026",
        text="Academic_Calendar_2026-2027.pdf | Fall Semester 2026: Last day to withdraw with a W grade Friday, October 30, 2026",
        retrieval_method="vector",
        confidence=0.9,
        source_trust_tier=1,
    )
    verdict, refs, _ = assess_claim_against_evidence(
        "The last day to withdraw from a course with a W in Fall 2026 is October 31, 2025.",
        [ev_2025, ev_2026],
    )
    assert verdict == "contradicted"
    assert refs == ["cal_2026"]

    verdict_2025, refs_2025, _ = assess_claim_against_evidence(
        "The last day to withdraw from a course with a W in Fall 2025 is October 31, 2025.",
        [ev_2025, ev_2026],
    )
    assert verdict_2025 == "supported"
    assert refs_2025 == ["cal_2025"]


def test_active_policy_conflict_is_flagged_and_cites_both():
    """When two active (non-superseded) policies disagree on the same rule, flag contradiction and cite both."""
    from app.agents.skills import assess_claim_against_evidence
    from app.schemas.schemas import Evidence

    ev_exam = Evidence(
        source_id="exam_rules",
        text="Examination_and_Makeup_Exam_Rules.pdf | A makeup exam must be requested within 5 business days of the missed exam.",
        retrieval_method="vector",
        confidence=0.9,
        source_trust_tier=1,
    )
    ev_att = Evidence(
        source_id="attendance_policy",
        text="Attendance_and_Absence_Policy.pdf | A makeup exam must be requested within 10 calendar days of returning to class.",
        retrieval_method="vector",
        confidence=0.9,
        source_trust_tier=1,
    )
    verdict, refs, rationale = assess_claim_against_evidence(
        "A makeup exam must be requested within 5 business days of the missed exam.",
        [ev_exam, ev_att],
    )
    assert verdict == "contradicted"
    assert set(refs) == {"exam_rules", "attendance_policy"}
    assert "Conflicting active policies" in rationale


def test_effective_date_metadata_preserved_and_optional():
    """Policies with and without effective_date metadata ingest cleanly and remain searchable."""
    from app.core.compliance_service import compliance_service, INGESTED_DOCUMENTS_STORE
    from app.schemas.schemas import DocumentIngestRequest

    r1 = compliance_service.ingest_document(
        DocumentIngestRequest(
            title="Policy_With_Date.md",
            content="Students may appeal a grade within 10 calendar days.",
            domain="academic",
            metadata={"effective_date": "2026-08-24"},
        ),
        org_id="eff_test_org",
    )
    r2 = compliance_service.ingest_document(
        DocumentIngestRequest(
            title="Policy_No_Date.md",
            content="Library books incur a $0.25 per day overdue fine.",
            domain="academic",
        ),
        org_id="eff_test_org",
    )
    assert INGESTED_DOCUMENTS_STORE[r1.doc_id]["metadata"]["effective_date"] == "2026-08-24"
    assert INGESTED_DOCUMENTS_STORE[r2.doc_id]["metadata"].get("effective_date") is None


def test_dated_claim_uses_policy_effective_on_that_date():
    """A dated claim before replacement effective_date uses the old policy; after effective_date uses the replacement."""
    from app.core.compliance_service import compliance_service, INGESTED_DOCUMENTS_STORE
    from app.schemas.schemas import AuditReportRequest, DocumentIngestRequest

    org = "eff_date_branch_org"
    old_res = compliance_service.ingest_document(
        DocumentIngestRequest(
            title="Grading_v20.md",
            content="Students may replace grades in at most 4 courses.",
            domain="academic",
            metadata={"effective_date": "2024-08-01"},
        ),
        org_id=org,
    )
    new_res = compliance_service.ingest_document(
        DocumentIngestRequest(
            title="Grading_v21.md",
            content="Students may replace grades in at most 3 courses.",
            domain="academic",
            metadata={"effective_date": "2026-08-24"},
        ),
        org_id=org,
    )
    INGESTED_DOCUMENTS_STORE[old_res.doc_id]["metadata"]["superseded_by"] = new_res.doc_id

    before = compliance_service.audit_report(
        AuditReportRequest(
            title="before",
            domain="academic",
            document_text="As of July 1, 2026, students may replace grades in at most 4 courses.",
        ),
        org_id=org,
    )
    cb_before = before.claims_breakdown[0]
    assert cb_before["verdict"] == "supported"
    assert old_res.doc_id in cb_before["evidence_refs"]

    after = compliance_service.audit_report(
        AuditReportRequest(
            title="after",
            domain="academic",
            document_text="As of September 1, 2026, students may replace grades in at most 4 courses.",
        ),
        org_id=org,
    )
    cb_after = after.claims_breakdown[0]
    assert cb_after["verdict"] == "contradicted"
    assert new_res.doc_id in cb_after["evidence_refs"]


def test_audit_report_surfaces_active_policy_conflict_with_both_sources():
    """audit_report surfaces active policy disagreement in rationale and human_explanation with both sources cited."""
    from app.core.compliance_service import compliance_service
    from app.schemas.schemas import AuditReportRequest, DocumentIngestRequest

    org = "conflict_api_org"
    d1 = compliance_service.ingest_document(
        DocumentIngestRequest(
            title="Exam_Rules.md",
            content="A makeup exam must be requested within 5 business days of the missed exam.",
            domain="academic",
        ),
        org_id=org,
    )
    d2 = compliance_service.ingest_document(
        DocumentIngestRequest(
            title="Attendance_Policy.md",
            content="A makeup exam for a missed exam must be requested within 10 calendar days.",
            domain="academic",
        ),
        org_id=org,
    )
    rep = compliance_service.audit_report(
        AuditReportRequest(
            title="conflict",
            domain="academic",
            document_text="A makeup exam must be requested within 5 business days of the missed exam.",
        ),
        org_id=org,
    )
    cb = rep.claims_breakdown[0]
    assert cb["verdict"] == "contradicted"
    assert set(cb["evidence_refs"]) >= {d1.doc_id, d2.doc_id}
    assert "Conflicting active policies" in cb["rationale"]
    assert "disagree" in cb["human_explanation"].lower()


def test_effective_date_is_read_from_policy_header_unless_uploader_sets_it():
    from app.core.compliance_service import compliance_service, INGESTED_DOCUMENTS_STORE, _effective_date_from_text
    from app.schemas.schemas import DocumentIngestRequest

    header = "Transfer Credit Policy\nPolicy number: KVU-REG-007    Version: 1.4\nIssued: February 12, 2026    Effective: August 1, 2026\n"
    assert _effective_date_from_text(header + "Body.") == "2026-08-01"
    assert _effective_date_from_text("Policy text effective 2026-09-01 for all terms.") == "2026-09-01"
    assert _effective_date_from_text("Issued: February 12, 2026. No effective line.") is None
    assert _effective_date_from_text("Takes effect when the dean signs.") is None

    r = compliance_service.ingest_document(
        DocumentIngestRequest(title="T.txt", content=header + "A maximum of 60 credits may be transferred.", domain="academic"),
        org_id="eff_hdr_org",
    )
    assert INGESTED_DOCUMENTS_STORE[r.doc_id]["metadata"]["effective_date"] == "2026-08-01"
    r2 = compliance_service.ingest_document(
        DocumentIngestRequest(title="T2.txt", content=header + "Another body.", domain="academic",
                              metadata={"effective_date": "2026-09-15"}),
        org_id="eff_hdr_org",
    )
    assert INGESTED_DOCUMENTS_STORE[r2.doc_id]["metadata"]["effective_date"] == "2026-09-15"
