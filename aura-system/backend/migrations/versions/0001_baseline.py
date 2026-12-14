"""Baseline schema.

Databases created before Alembic already hold most of these tables (via create_all), some without
the later org_id column. Every step is guarded so the baseline is safe on a fresh database and on
an existing one.

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _now():
    return sa.Column("created_at", sa.DateTime)


def _org(server_default=True):
    kw = {"server_default": "default"} if server_default else {}
    return sa.Column("org_id", sa.String(64), nullable=False, index=True, **kw)


def _tables():
    yield "audit_logs", [
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("trace_id", sa.String(128), nullable=False, index=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON),
        _now(),
    ]
    yield "verification_audits", [
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("trace_id", sa.String(128), nullable=False, unique=True, index=True),
        _org(),
        sa.Column("original_text", sa.Text, nullable=False),
        sa.Column("reliability_score", sa.Float, nullable=False),
        sa.Column("reliability_bucket", sa.String(32), nullable=False),
        sa.Column("claims_count", sa.Integer, nullable=False),
        sa.Column("final_text", sa.Text),
        sa.Column("state_snapshot", sa.JSON),
        _now(),
    ]
    yield "ingested_documents", [
        sa.Column("doc_id", sa.String(128), primary_key=True, index=True),
        _org(),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("domain", sa.String(64), nullable=False, index=True),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("chunks", sa.JSON, nullable=False),
        sa.Column("source_trust_tier", sa.Integer),
        sa.Column("metadata_json", sa.JSON),
        sa.Column("timestamp", sa.String(128), nullable=False),
    ]
    yield "compliance_audit_reports", [
        sa.Column("trace_id", sa.String(128), primary_key=True, index=True),
        _org(),
        sa.Column("policy_versions", sa.JSON),
        sa.Column("document_title", sa.String(512), nullable=False),
        sa.Column("domain", sa.String(64), nullable=False, index=True),
        sa.Column("overall_score", sa.Float, nullable=False),
        sa.Column("bucket", sa.String(32), nullable=False),
        sa.Column("total_claims", sa.Integer, nullable=False),
        sa.Column("reliable_claims_count", sa.Integer, nullable=False),
        sa.Column("borderline_claims_count", sa.Integer, nullable=False),
        sa.Column("unreliable_claims_count", sa.Integer, nullable=False),
        sa.Column("claims_breakdown", sa.JSON, nullable=False),
        sa.Column("audit_hash", sa.String(128), nullable=False, unique=True, index=True),
        sa.Column("timestamp", sa.String(128), nullable=False),
    ]
    yield "policy_versions", [
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        _org(False),
        sa.Column("doc_id", sa.String(128), nullable=False, index=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
        _now(),
    ]
    yield "review_decisions", [
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        _org(False),
        sa.Column("trace_id", sa.String(128), nullable=False, index=True),
        sa.Column("claim_id", sa.String(128), nullable=False),
        sa.Column("reviewer", sa.String(256), nullable=False),
        sa.Column("original_verdict", sa.String(32), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("new_verdict", sa.String(32)),
        sa.Column("reason", sa.Text),
        _now(),
    ]
    yield "organizations", [
        sa.Column("org_id", sa.String(64), primary_key=True, index=True),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("policy_pack", sa.String(64), nullable=False),
        sa.Column("logo_url", sa.String(512)),
        sa.Column("accent_color", sa.String(16)),
        sa.Column("active", sa.Boolean, nullable=False),
        _now(),
    ]
    yield "users", [
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("email", sa.String(256), nullable=False, unique=True, index=True),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("org_id", sa.String(64), nullable=False, index=True),
        sa.Column("department", sa.String(256)),
        sa.Column("password_hash", sa.String(256)),
        sa.Column("active", sa.Boolean, nullable=False),
        _now(),
    ]


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    for name, columns in _tables():
        if not insp.has_table(name):
            op.create_table(name, *columns)
            continue
        # Pre-Alembic table: add whatever it lacks. NOT NULL columns without a default are skipped
        # here and need their own revision.
        existing = {c["name"] for c in insp.get_columns(name)}
        for col in columns:
            if col.name not in existing and (col.nullable or col.server_default is not None):
                op.add_column(name, col)


def downgrade() -> None:
    for name, _ in reversed(list(_tables())):
        op.drop_table(name)
