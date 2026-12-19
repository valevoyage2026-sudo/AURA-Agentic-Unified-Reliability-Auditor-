"""Focused tests for reviewer-override feedback DB integration, CLI, deduplication, org isolation, and evaluation."""

import json
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.override_feedback import (
    approve_override_candidate,
    build_override_candidate,
    collect_override_candidates_from_db,
    export_override_candidates,
    list_candidates,
    load_approved_benchmark_cases,
    main as override_cli_main,
)
from app.db.crud import save_review_decision
from app.db.models import Base, ComplianceAuditReportDB
from benchmarks import run_benchmark


def _make_memory_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


def test_override_candidate_export_dedup_and_holdout_separation(tmp_path):
    holdout_path = Path(__file__).resolve().parents[1] / "benchmarks" / "academic_holdout.json"
    holdout_before = holdout_path.read_text(encoding="utf-8") if holdout_path.is_file() else None

    cand = build_override_candidate(
        trace_id="trace_abc123",
        claim_id="claim_1",
        claim_text="Graduation requires 100 total credits.",
        original_verdict="insufficient_evidence",
        corrected_verdict="contradicted",
        rationale="Policy states 120 credits in total.",
        supporting_evidence=[{"source_id": "grad_policy", "text": "A minimum of 120 credits in total."}],
        reviewer="reviewer@example.com",
        org_id="org-alpha",
    )
    assert cand["source_audit_id"] == "trace_abc123"
    assert cand["org_id"] == "org-alpha"
    assert cand["claim"] == "Graduation requires 100 total credits."
    assert cand["corrected_verdict"] == "contradicted"
    assert cand["label_status"] == "pending_review"
    assert len(cand["supporting_evidence"]) == 1

    out_file = tmp_path / "override_candidates.json"
    res1 = export_override_candidates([cand], out_path=out_file)
    assert res1["added"] == 1
    assert res1["skipped_duplicates"] == 0
    assert res1["total_candidates"] == 1

    res2 = export_override_candidates([cand], out_path=out_file)
    assert res2["added"] == 0
    assert res2["skipped_duplicates"] == 1
    assert res2["total_candidates"] == 1

    approved = approve_override_candidate(cand["case_key"], out_path=out_file)
    assert approved["label_status"] == "approved"
    res3 = export_override_candidates([cand], out_path=out_file)
    assert res3["added"] == 0
    assert res3["skipped_duplicates"] == 1
    saved_after = json.loads(out_file.read_text(encoding="utf-8"))
    assert saved_after[0]["label_status"] == "approved"

    if holdout_before is not None:
        assert holdout_path.read_text(encoding="utf-8") == holdout_before


def test_db_to_candidate_conversion_org_isolation_and_conflict_handling(tmp_path):
    db = _make_memory_session()
    try:
        db.add(
            ComplianceAuditReportDB(
                trace_id="trace_org_a",
                org_id="org-a",
                policy_versions={},
                document_title="Audit A",
                domain="academic",
                overall_score=0.5,
                bucket="borderline",
                total_claims=1,
                reliable_claims_count=0,
                borderline_claims_count=1,
                unreliable_claims_count=0,
                claims_breakdown=[
                    {
                        "claim_id": "c_1",
                        "text": "Graduation requires 100 total credits.",
                        "verdict": "insufficient_evidence",
                        "rationale": "Initial",
                        "evidence_details": [{"source_id": "grad_doc", "snippet": "120 credits in total."}],
                    }
                ],
                audit_hash="hash_a",
                timestamp="2026-12-18T00:00:00+00:00",
            )
        )
        db.add(
            ComplianceAuditReportDB(
                trace_id="trace_org_b",
                org_id="org-b",
                policy_versions={},
                document_title="Audit B",
                domain="academic",
                overall_score=0.5,
                bucket="borderline",
                total_claims=1,
                reliable_claims_count=0,
                borderline_claims_count=1,
                unreliable_claims_count=0,
                claims_breakdown=[{"claim_id": "c_b", "text": "Org B claim.", "verdict": "supported"}],
                audit_hash="hash_b",
                timestamp="2026-12-18T00:00:00+00:00",
            )
        )
        db.commit()

        # Conflicting overrides for same (trace_org_a, c_1): latest must win
        save_review_decision(
            db, trace_id="trace_org_a", claim_id="c_1", reviewer="r1@a.com",
            original_verdict="insufficient_evidence", decision="override",
            reason="First pass", new_verdict="supported", org_id="org-a",
        )
        save_review_decision(
            db, trace_id="trace_org_a", claim_id="c_1", reviewer="r2@a.com",
            original_verdict="insufficient_evidence", decision="override",
            reason="Policy requires 120 credits.", new_verdict="contradicted", org_id="org-a",
        )
        # Missing report/claim must be skipped safely
        save_review_decision(
            db, trace_id="trace_missing", claim_id="c_x", reviewer="r1@a.com",
            original_verdict="supported", decision="override",
            reason="Missing trace", new_verdict="contradicted", org_id="org-a",
        )
        # Confirmations are not overrides
        save_review_decision(
            db, trace_id="trace_org_a", claim_id="c_1", reviewer="r1@a.com",
            original_verdict="insufficient_evidence", decision="confirm",
            reason="ok", org_id="org-a",
        )
        # Org B override must stay isolated from Org A
        save_review_decision(
            db, trace_id="trace_org_b", claim_id="c_b", reviewer="r@b.com",
            original_verdict="supported", decision="override",
            reason="Org B reason", new_verdict="contradicted", org_id="org-b",
        )

        cands_a = collect_override_candidates_from_db(db, org_id="org-a")
        assert len(cands_a) == 1
        assert cands_a[0]["org_id"] == "org-a"
        assert cands_a[0]["corrected_verdict"] == "contradicted"
        assert cands_a[0]["rationale"] == "Policy requires 120 credits."
        assert len(cands_a[0]["supporting_evidence"]) == 1

        cands_b = collect_override_candidates_from_db(db, org_id="org-b")
        assert len(cands_b) == 1
        assert cands_b[0]["org_id"] == "org-b"
    finally:
        db.close()


def test_synthetic_lifecycle_cli_and_approved_only_benchmark(tmp_path, monkeypatch):
    out_file = tmp_path / "override_candidates.json"
    c_app = build_override_candidate(
        trace_id="trace_1", claim_id="c1", claim_text="Approved claim.",
        original_verdict="insufficient_evidence", corrected_verdict="contradicted",
        rationale="Reviewed.", org_id="org-a",
    )
    c_pend = build_override_candidate(
        trace_id="trace_2", claim_id="c2", claim_text="Pending claim.",
        original_verdict="insufficient_evidence", corrected_verdict="supported",
        rationale="Unreviewed.", org_id="org-a",
    )
    export_override_candidates([c_app, c_pend], out_path=out_file)

    assert len(list_candidates(out_path=out_file, status="pending_review")) == 2
    assert override_cli_main(["list", "--status", "pending_review", "--out", str(out_file)]) == 0
    assert override_cli_main(["approve", c_app["case_key"], "--out", str(out_file)]) == 0
    assert len(list_candidates(out_path=out_file, status="approved")) == 1

    approved_cases = load_approved_benchmark_cases(out_path=out_file, org_id="org-a")
    assert [c["id"] for c in approved_cases] == [c_app["case_key"]]

    seen_claims = []
    monkeypatch.setattr(
        run_benchmark.compliance_service,
        "audit_report",
        lambda req, org_id="default": (
            seen_claims.append((req.document_text, org_id)),
            SimpleNamespace(claims_breakdown=[{"verdict": "contradicted"}]),
        )[1],
    )
    monkeypatch.setattr(run_benchmark.compliance_service, "sync_ground_truth_documents", lambda: None)

    monkeypatch.setattr("sys.argv", ["run_benchmark", "--overrides", "--overrides-file", str(out_file), "--org-id", "org-a"])
    assert run_benchmark.main() == 0
    assert seen_claims == [("Approved claim.", "org-a")]
