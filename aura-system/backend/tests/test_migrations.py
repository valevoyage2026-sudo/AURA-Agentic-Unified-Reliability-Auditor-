from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

from app.db import models  # noqa: F401  (registers tables on Base)
from app.db.migrate import upgrade_to_head
from app.db.session import Base


def _engine():
    return create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)


def _columns(eng):
    insp = inspect(eng)
    return {t: {c["name"] for c in insp.get_columns(t)} for t in insp.get_table_names() if t != "alembic_version"}


def test_baseline_matches_models_on_a_fresh_database():
    eng = _engine()
    with eng.begin() as conn:
        upgrade_to_head(conn)
    assert _columns(eng) == {t.name: {c.name for c in t.columns} for t in Base.metadata.sorted_tables}


def test_baseline_adds_org_id_to_a_pre_alembic_table_and_keeps_rows():
    eng = _engine()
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
        upgrade_to_head(conn)
    assert "org_id" in _columns(eng)["verification_audits"]
    with eng.connect() as conn:
        assert conn.execute(text("SELECT org_id FROM verification_audits")).scalar() == "default"


def test_upgrade_is_idempotent():
    eng = _engine()
    with eng.begin() as conn:
        upgrade_to_head(conn)
        upgrade_to_head(conn)


def test_0002_promotes_first_active_reviewer_to_admin_once_per_org():
    eng = _engine()
    with eng.begin() as conn:
        upgrade_to_head(conn)
        conn.execute(text("DELETE FROM alembic_version"))
        conn.execute(text("INSERT INTO alembic_version VALUES ('0001')"))
        rows = [("a@x", "reviewer", "o1", 1), ("b@x", "reviewer", "o1", 1), ("c@x", "user", "o2", 1),
                ("d@x", "reviewer", "o3", 0), ("e@x", "reviewer", "o4", 1), ("f@x", "admin", "o4", 1)]
        for i, (email, role, org, active) in enumerate(rows, 1):
            conn.execute(text("INSERT INTO users (id, email, name, role, org_id, active) VALUES (:i, :e, 'n', :r, :o, :a)"),
                         {"i": i, "e": email, "r": role, "o": org, "a": active})
        upgrade_to_head(conn)
        roles = dict(conn.execute(text("SELECT email, role FROM users")).all())
    assert roles == {"a@x": "admin", "b@x": "reviewer", "c@x": "user", "d@x": "reviewer", "e@x": "reviewer", "f@x": "admin"}
