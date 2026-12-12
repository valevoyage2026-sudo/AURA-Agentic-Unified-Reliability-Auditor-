"""
Database CRUD utilities and audit log persistence for AURA (AGENTS.md §10.2).
"""

import hashlib
import logging
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session
import re
from app.db.models import (
    Base, AuditLog, VerificationAudit, PolicyVersionDB, ReviewDecisionDB, DEFAULT_ORG_ID,
    OrganizationDB, UserDB,
)
from app.schemas.schemas import AuraState

logger = logging.getLogger(__name__)

SENSITIVE_KEYS = {"api_key", "secret", "password", "token", "authorization", "bearer"}


def create_tables(engine):
    """Initializes database schema."""
    Base.metadata.create_all(bind=engine)


def sanitize_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Sanitizes payload dictionary to remove any potential API keys, bearer tokens, or PII.
    """
    if not isinstance(payload, dict):
        return {"data": str(payload)}

    sanitized: Dict[str, Any] = {}
    for k, v in payload.items():
        if any(s in k.lower() for s in SENSITIVE_KEYS):
            sanitized[k] = "[REDACTED]"
        elif isinstance(v, dict):
            sanitized[k] = sanitize_payload(v)
        elif isinstance(v, list):
            sanitized[k] = [
                sanitize_payload(item) if isinstance(item, dict) else item
                for item in v
            ]
        else:
            sanitized[k] = v
    return sanitized


def log_trace(
    db: Session,
    trace_id: str,
    event_type: str,
    payload: Optional[Dict[str, Any]] = None
) -> AuditLog:
    """
    Persists an audit event to PostgreSQL / SQLite database.
    """
    clean_payload = sanitize_payload(payload) if payload else {}
    log_entry = AuditLog(
        trace_id=trace_id,
        event_type=event_type,
        payload=clean_payload
    )
    db.add(log_entry)
    try:
        db.commit()
        db.refresh(log_entry)
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to log trace {trace_id}: {e}")
    return log_entry


def save_verification_audit(
    db: Session,
    state: AuraState,
    final_text: str
) -> VerificationAudit:
    """
    Persists the overall verification audit snapshot.
    """
    score = state.reliability.score if state.reliability else 0.0
    bucket = state.reliability.bucket if state.reliability else "unresolved"

    snapshot = {
        "claims_count": len(state.claims),
        "verifications_count": len(state.verifications),
        "iteration": state.iteration,
        "mode": state.mode,
    }

    audit_rec = VerificationAudit(
        trace_id=state.trace_id,
        org_id=state.org_id or DEFAULT_ORG_ID,
        original_text=state.original_text,
        reliability_score=score,
        reliability_bucket=bucket,
        claims_count=len(state.claims),
        final_text=final_text,
        state_snapshot=snapshot
    )
    db.add(audit_rec)
    try:
        db.commit()
        db.refresh(audit_rec)
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to save verification audit {state.trace_id}: {e}")
    return audit_rec


def get_audit_by_trace_id(db: Session, trace_id: str, org_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Retrieves complete trace audit logs and audit record by trace_id.
    When org_id is given the trace is returned only if that organization owns it (fail closed:
    a trace with no recorded owner is not returned).
    """
    logs = db.query(AuditLog).filter(AuditLog.trace_id == trace_id).order_by(AuditLog.id.asc()).all()
    audit_rec = db.query(VerificationAudit).filter(VerificationAudit.trace_id == trace_id).first()
    if org_id is not None:
        owned = (audit_rec is not None and audit_rec.org_id == org_id) or any(
            (log.payload or {}).get("org_id") == org_id for log in logs
        )
        foreign = (audit_rec is not None and audit_rec.org_id != org_id) or any(
            (log.payload or {}).get("org_id") not in (None, org_id) for log in logs
        )
        if not owned or foreign:
            logs, audit_rec = [], None

    return {
        "trace_id": trace_id,
        "verification_audit": {
            "reliability_score": audit_rec.reliability_score if audit_rec else None,
            "reliability_bucket": audit_rec.reliability_bucket if audit_rec else None,
            "claims_count": audit_rec.claims_count if audit_rec else 0,
            "final_text": audit_rec.final_text if audit_rec else None,
            "created_at": audit_rec.created_at.isoformat() if audit_rec and audit_rec.created_at else None,
        } if audit_rec else None,
        "events": [
            {
                "event_type": log.event_type,
                "payload": log.payload,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in logs
        ]
    }


# --- Policy versions -------------------------------------------------------------

def record_policy_version(
    db: Session, doc_id: str, title: str, content: str, org_id: str = DEFAULT_ORG_ID
) -> int:
    """
    Records a policy version and returns its number.
    Identical content keeps the current version; changed content creates the next one.
    """
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    latest = (
        db.query(PolicyVersionDB)
        .filter(PolicyVersionDB.org_id == org_id, PolicyVersionDB.doc_id == doc_id)
        .order_by(PolicyVersionDB.version.desc())
        .first()
    )
    if latest and latest.content_hash == content_hash:
        if not latest.active:
            latest.active = True
            db.commit()
        return latest.version

    version = (latest.version + 1) if latest else 1
    db.add(PolicyVersionDB(
        org_id=org_id, doc_id=doc_id, version=version,
        title=title, content_hash=content_hash, active=True,
    ))
    db.commit()
    return version


def get_policy_versions(db: Session, org_id: str = DEFAULT_ORG_ID) -> Dict[str, int]:
    """Latest version of every active policy for an organization: {doc_id: version}."""
    rows = (
        db.query(PolicyVersionDB)
        .filter(PolicyVersionDB.org_id == org_id, PolicyVersionDB.active.is_(True))
        .all()
    )
    latest: Dict[str, int] = {}
    for row in rows:
        if row.version > latest.get(row.doc_id, 0):
            latest[row.doc_id] = row.version
    return latest


def deactivate_policy(db: Session, doc_id: str, org_id: str = DEFAULT_ORG_ID) -> None:
    """Marks every version of a policy inactive. History is kept."""
    db.query(PolicyVersionDB).filter(
        PolicyVersionDB.org_id == org_id, PolicyVersionDB.doc_id == doc_id
    ).update({"active": False})
    db.commit()


# --- Reviewer decisions ----------------------------------------------------------

REVIEW_DECISIONS = {"confirm", "override"}


def save_review_decision(
    db: Session,
    trace_id: str,
    claim_id: str,
    reviewer: str,
    original_verdict: str,
    decision: str,
    reason: Optional[str] = None,
    new_verdict: Optional[str] = None,
    org_id: str = DEFAULT_ORG_ID,
) -> ReviewDecisionDB:
    """Appends a reviewer decision. An override needs a new verdict and a reason."""
    if decision not in REVIEW_DECISIONS:
        raise ValueError("decision must be 'confirm' or 'override'")
    if decision == "override" and (not new_verdict or not (reason or "").strip()):
        raise ValueError("an override needs a new verdict and a reason")

    rec = ReviewDecisionDB(
        org_id=org_id, trace_id=trace_id, claim_id=claim_id, reviewer=reviewer,
        original_verdict=original_verdict, decision=decision,
        new_verdict=new_verdict if decision == "override" else None,
        reason=reason,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


def list_review_decisions(
    db: Session, org_id: str = DEFAULT_ORG_ID, trace_id: Optional[str] = None
) -> List[ReviewDecisionDB]:
    q = db.query(ReviewDecisionDB).filter(ReviewDecisionDB.org_id == org_id)
    if trace_id:
        q = q.filter(ReviewDecisionDB.trace_id == trace_id)
    return q.order_by(ReviewDecisionDB.id.asc()).all()


# --- Organizations and users -----------------------------------------------------

POLICY_PACKS = {"registrar"}
USER_ROLES = {"user", "reviewer", "admin"}
_ORG_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")


def create_organization(
    db: Session,
    org_id: str,
    name: str,
    policy_pack: str = "registrar",
    logo_url: Optional[str] = None,
    accent_color: Optional[str] = None,
) -> OrganizationDB:
    """Creates an organization. org_id is a lowercase slug (letters, digits, hyphens)."""
    if not _ORG_ID_RE.match(org_id):
        raise ValueError("org_id must be 2-64 characters: lowercase letters, digits and hyphens")
    if not name.strip():
        raise ValueError("name is required")
    if policy_pack not in POLICY_PACKS:
        raise ValueError(f"unknown policy pack '{policy_pack}'")
    if db.get(OrganizationDB, org_id):
        raise ValueError(f"organization '{org_id}' already exists")
    org = OrganizationDB(
        org_id=org_id, name=name.strip(), policy_pack=policy_pack,
        logo_url=logo_url, accent_color=accent_color,
    )
    db.add(org)
    db.commit()
    db.refresh(org)
    return org


def set_org_accent(db: Session, org: OrganizationDB, accent_color: Optional[str]) -> OrganizationDB:
    org.accent_color = accent_color
    db.commit()
    db.refresh(org)
    return org


def set_org_logo(db: Session, org: OrganizationDB, mime: Optional[str], data: Optional[bytes]) -> None:
    org.logo_mime = mime
    org.logo_data = data
    db.commit()


def get_organization(db: Session, org_id: str) -> Optional[OrganizationDB]:
    return db.get(OrganizationDB, org_id)


def ensure_default_org(db: Session) -> OrganizationDB:
    """The tenant used before real sign-in supplies an org_id."""
    org = db.get(OrganizationDB, DEFAULT_ORG_ID)
    if org:
        return org
    org = OrganizationDB(org_id=DEFAULT_ORG_ID, name="Default organization", policy_pack="registrar")
    db.add(org)
    db.commit()
    db.refresh(org)
    return org


def create_user(
    db: Session,
    email: str,
    name: str,
    role: str,
    org_id: str,
    department: Optional[str] = None,
    password_hash: Optional[str] = None,
) -> UserDB:
    """Creates a user inside an existing, active organization."""
    email = email.strip().lower()
    if "@" not in email:
        raise ValueError("a valid email is required")
    if role not in USER_ROLES:
        raise ValueError("role must be 'user', 'reviewer' or 'admin'")
    org = db.get(OrganizationDB, org_id)
    if not org or not org.active:
        raise ValueError(f"organization '{org_id}' does not exist or is inactive")
    if db.query(UserDB).filter(UserDB.email == email).first():
        raise ValueError("a user with this email already exists")
    user = UserDB(
        email=email, name=name.strip(), role=role, org_id=org_id,
        department=department, password_hash=password_hash,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_user_by_email(db: Session, email: str) -> Optional[UserDB]:
    return db.query(UserDB).filter(UserDB.email == email.strip().lower()).first()


def list_users(db: Session, org_id: str) -> List[UserDB]:
    return db.query(UserDB).filter(UserDB.org_id == org_id).order_by(UserDB.id.asc()).all()


def get_user_in_org(db: Session, user_id: int, org_id: str) -> Optional[UserDB]:
    return db.query(UserDB).filter(UserDB.id == user_id, UserDB.org_id == org_id).first()


def count_active_admins(db: Session, org_id: str) -> int:
    return db.query(UserDB).filter(UserDB.org_id == org_id, UserDB.role == "admin", UserDB.active.is_(True)).count()


def set_user_active(db: Session, user: UserDB, active: bool) -> UserDB:
    user.active = active
    db.commit()
    db.refresh(user)
    return user


def set_user_password(db: Session, user: UserDB, password_hash: str) -> None:
    user.password_hash = password_hash
    db.commit()
