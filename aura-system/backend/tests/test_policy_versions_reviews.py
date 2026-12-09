"""Policy versioning, reviewer decision log, org isolation and column migration."""

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import crud
from app.db.models import Base
from app.db.session import ensure_columns


@pytest.fixture()
def db():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=eng)
    session = sessionmaker(bind=eng)()
    yield session
    session.close()


def test_same_content_keeps_version_changed_content_bumps_it(db):
    assert crud.record_policy_version(db, "doc1", "Refund policy", "v1 text") == 1
    assert crud.record_policy_version(db, "doc1", "Refund policy", "v1 text") == 1
    assert crud.record_policy_version(db, "doc1", "Refund policy", "v2 text") == 2


def test_get_policy_versions_returns_latest_active_only(db):
    crud.record_policy_version(db, "a", "A", "one")
    crud.record_policy_version(db, "a", "A", "two")
    crud.record_policy_version(db, "b", "B", "x")
    assert crud.get_policy_versions(db) == {"a": 2, "b": 1}

    crud.deactivate_policy(db, "b")
    assert crud.get_policy_versions(db) == {"a": 2}


def test_reingesting_removed_policy_reactivates_it(db):
    crud.record_policy_version(db, "a", "A", "one")
    crud.deactivate_policy(db, "a")
    assert crud.get_policy_versions(db) == {}
    assert crud.record_policy_version(db, "a", "A", "one") == 1
    assert crud.get_policy_versions(db) == {"a": 1}


def test_policy_versions_are_isolated_by_org(db):
    crud.record_policy_version(db, "a", "A", "one", org_id="org1")
    assert crud.get_policy_versions(db, "org1") == {"a": 1}
    assert crud.get_policy_versions(db, "org2") == {}


def test_confirm_decision_is_logged(db):
    rec = crud.save_review_decision(db, "t1", "c1", "rev@example.com", "supported", "confirm")
    assert rec.decision == "confirm" and rec.new_verdict is None


def test_override_requires_new_verdict_and_reason(db):
    with pytest.raises(ValueError):
        crud.save_review_decision(db, "t1", "c1", "rev", "contradicted", "override", reason="why")
    with pytest.raises(ValueError):
        crud.save_review_decision(db, "t1", "c1", "rev", "contradicted", "override", new_verdict="supported", reason="  ")
    rec = crud.save_review_decision(
        db, "t1", "c1", "rev", "contradicted", "override", new_verdict="supported", reason="Policy updated"
    )
    assert rec.new_verdict == "supported"


def test_unknown_decision_rejected(db):
    with pytest.raises(ValueError):
        crud.save_review_decision(db, "t1", "c1", "rev", "supported", "approve")


def test_review_log_is_append_only_ordered_and_org_scoped(db):
    crud.save_review_decision(db, "t1", "c1", "rev", "supported", "confirm")
    crud.save_review_decision(db, "t1", "c2", "rev", "contradicted", "override", new_verdict="supported", reason="r")
    crud.save_review_decision(db, "t2", "c1", "rev", "supported", "confirm", org_id="org2")
    rows = crud.list_review_decisions(db)
    assert [r.claim_id for r in rows] == ["c1", "c2"]
    assert len(crud.list_review_decisions(db, org_id="org2")) == 1
    assert len(crud.list_review_decisions(db, trace_id="t2")) == 0


def test_ensure_columns_adds_org_id_to_an_old_table():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with eng.begin() as conn:
        conn.execute(text(
            "CREATE TABLE verification_audits (id INTEGER PRIMARY KEY, trace_id VARCHAR(128) NOT NULL, "
            "original_text TEXT NOT NULL, reliability_score FLOAT NOT NULL, reliability_bucket VARCHAR(32) NOT NULL, "
            "claims_count INTEGER NOT NULL, final_text TEXT, state_snapshot JSON, created_at DATETIME)"
        ))
        conn.execute(text(
            "INSERT INTO verification_audits (trace_id, original_text, reliability_score, reliability_bucket, claims_count) "
            "VALUES ('t', 'x', 0.5, 'borderline', 1)"
        ))
    ensure_columns(eng)
    assert "org_id" in {c["name"] for c in inspect(eng).get_columns("verification_audits")}
    with eng.connect() as conn:
        assert conn.execute(text("SELECT org_id FROM verification_audits")).scalar() == "default"
