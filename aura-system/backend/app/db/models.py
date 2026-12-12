"""
SQLAlchemy ORM Models for PostgreSQL storage in AURA Auditor.
Stores ingested high-stakes document records, signed compliance audit trail reports,
and audit logs.
"""

from datetime import datetime, timezone
from sqlalchemy import Column, String, Float, Integer, Text, JSON, DateTime, Boolean, LargeBinary
from sqlalchemy.orm import deferred
from app.db.session import Base

# Tenant used until authentication supplies a real org_id (token claim).
DEFAULT_ORG_ID = "default"


class AuditLog(Base):
    """
    Detailed audit log for pipeline state transitions and agent events.
    """
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    trace_id = Column(String(128), index=True, nullable=False)
    event_type = Column(String(64), nullable=False)
    payload = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class VerificationAudit(Base):
    """
    Summary table of completed verification requests and final state.
    """
    __tablename__ = "verification_audits"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    trace_id = Column(String(128), unique=True, index=True, nullable=False)
    org_id = Column(String(64), index=True, nullable=False, default=DEFAULT_ORG_ID, server_default=DEFAULT_ORG_ID)
    original_text = Column(Text, nullable=False)
    reliability_score = Column(Float, nullable=False, default=0.0)
    reliability_bucket = Column(String(32), nullable=False, default="unresolved")
    claims_count = Column(Integer, nullable=False, default=0)
    final_text = Column(Text, nullable=True)
    state_snapshot = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class IngestedDocumentDB(Base):
    """Stores ingested document, file, and web link metadata in PostgreSQL."""
    __tablename__ = "ingested_documents"

    doc_id = Column(String(128), primary_key=True, index=True)
    org_id = Column(String(64), index=True, nullable=False, default=DEFAULT_ORG_ID, server_default=DEFAULT_ORG_ID)
    title = Column(String(512), nullable=False)
    domain = Column(String(64), nullable=False, index=True)
    content = Column(Text, nullable=False)
    chunks = Column(JSON, nullable=False)
    source_trust_tier = Column(Integer, default=1)
    metadata_json = Column(JSON, default=dict)
    timestamp = Column(String(128), nullable=False)


class ComplianceAuditReportDB(Base):
    """Stores signed compliance audit certificates and claim trace records in PostgreSQL."""
    __tablename__ = "compliance_audit_reports"

    trace_id = Column(String(128), primary_key=True, index=True)
    org_id = Column(String(64), index=True, nullable=False, default=DEFAULT_ORG_ID, server_default=DEFAULT_ORG_ID)
    policy_versions = Column(JSON, nullable=True)
    document_title = Column(String(512), nullable=False)
    domain = Column(String(64), nullable=False, index=True)
    overall_score = Column(Float, nullable=False)
    bucket = Column(String(32), nullable=False)
    total_claims = Column(Integer, nullable=False)
    reliable_claims_count = Column(Integer, nullable=False)
    borderline_claims_count = Column(Integer, nullable=False)
    unreliable_claims_count = Column(Integer, nullable=False)
    claims_breakdown = Column(JSON, nullable=False)
    audit_hash = Column(String(128), nullable=False, unique=True, index=True)
    timestamp = Column(String(128), nullable=False)


class PolicyVersionDB(Base):
    """One row per version of a policy document. New content creates a new version; rows are never overwritten."""
    __tablename__ = "policy_versions"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    org_id = Column(String(64), index=True, nullable=False, default=DEFAULT_ORG_ID)
    doc_id = Column(String(128), index=True, nullable=False)
    version = Column(Integer, nullable=False)
    title = Column(String(512), nullable=False)
    content_hash = Column(String(64), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ReviewDecisionDB(Base):
    """Append-only log of reviewer decisions on a claim verdict."""
    __tablename__ = "review_decisions"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    org_id = Column(String(64), index=True, nullable=False, default=DEFAULT_ORG_ID)
    trace_id = Column(String(128), index=True, nullable=False)
    claim_id = Column(String(128), nullable=False)
    reviewer = Column(String(256), nullable=False)
    original_verdict = Column(String(32), nullable=False)
    decision = Column(String(16), nullable=False)  # confirm | override
    new_verdict = Column(String(32), nullable=True)
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class OrganizationDB(Base):
    """A customer organization. Every user, policy, audit and review belongs to exactly one."""
    __tablename__ = "organizations"

    org_id = Column(String(64), primary_key=True, index=True)
    name = Column(String(256), nullable=False)
    policy_pack = Column(String(64), nullable=False, default="registrar")
    logo_url = Column(String(512), nullable=True)
    accent_color = Column(String(16), nullable=True)
    logo_mime = Column(String(32), nullable=True)  # set when a logo is stored
    logo_data = deferred(Column(LargeBinary, nullable=True))  # not loaded unless asked for
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class UserDB(Base):
    """A person who signs in. Belongs to one organization and has one role."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    email = Column(String(256), unique=True, index=True, nullable=False)
    name = Column(String(256), nullable=False)
    role = Column(String(16), nullable=False)  # user | reviewer | admin
    org_id = Column(String(64), index=True, nullable=False)
    department = Column(String(256), nullable=True)
    password_hash = Column(String(256), nullable=True)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class PolicyCategoryDB(Base):
    """A named group of policies inside one organization (e.g. "Finance", "Exams")."""
    __tablename__ = "policy_categories"

    id = Column(String(64), primary_key=True)
    org_id = Column(String(64), index=True, nullable=False)
    name = Column(String(80), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
