"""
Authentication and role-based access control for AURA.

- Signed bearer tokens (HS256, standard library only) carry the user, role and organization.
- Roles: "user" (checks documents), "reviewer" (manages policies, reviews results) and
  "admin" (everything a reviewer can do, plus managing the organization's members).
- The role and organization come only from a verified token, never from a header the client chooses.
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from typing import Optional, Set

from fastapi import Depends, Header, HTTPException, status
from pydantic import BaseModel

from app.core.config import settings

logger = logging.getLogger(__name__)

ROLES = {"user", "reviewer", "admin"}

ROLE_CAPABILITIES = {
    "reviewer": {
        "manage_knowledge_base",
        "sync_knowledge_base",
        "delete_ground_truth",
        "audit_documents",
        "view_audit_history",
        "view_telemetry",
        "export_reports",
        "review_claims",
    },
    "user": {
        "audit_documents",
        "export_reports",
    },
}
ROLE_CAPABILITIES["admin"] = ROLE_CAPABILITIES["reviewer"] | {"manage_members"}


class AuthenticatedUser(BaseModel):
    user_id: str
    email: str
    name: str = ""
    role: str  # "user" | "reviewer" | "admin"
    org_id: str
    capabilities: Set[str]


# --- Passwords ------------------------------------------------------------------

def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: Optional[str]) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    try:
        _, salt_hex, digest_hex = stored.split("$")
        digest = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(digest.hex(), digest_hex)
    except Exception:
        return False


# --- Tokens ---------------------------------------------------------------------

_runtime_secret: Optional[str] = None


def _secret() -> bytes:
    global _runtime_secret
    if settings.AUTH_SECRET:
        return settings.AUTH_SECRET.encode("utf-8")
    if settings.ENVIRONMENT.lower() == "production":
        raise RuntimeError("AUTH_SECRET must be set in production")
    if _runtime_secret is None:
        _runtime_secret = secrets.token_hex(32)
        logger.warning("AUTH_SECRET is not set: using a temporary secret. Tokens stop working on restart.")
    return _runtime_secret.encode("utf-8")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_access_token(user_id: str, email: str, name: str, role: str, org_id: str, ttl_minutes: Optional[int] = None) -> str:
    if role not in ROLES:
        raise ValueError("unknown role")
    now = int(time.time())
    claims = {
        "sub": user_id, "email": email, "name": name, "role": role, "org_id": org_id,
        "iat": now, "exp": now + 60 * (ttl_minutes if ttl_minutes is not None else settings.AUTH_TOKEN_TTL_MINUTES),
    }
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps(claims, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_secret(), f"{head}.{body}".encode(), hashlib.sha256).digest())
    return f"{head}.{body}.{sig}"


def decode_access_token(token: str) -> dict:
    """Returns the claims of a valid, unexpired token or raises ValueError."""
    try:
        head, body, sig = token.split(".")
        expected = _b64(hmac.new(_secret(), f"{head}.{body}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            raise ValueError("bad signature")
        if json.loads(_unb64(head)).get("alg") != "HS256":
            raise ValueError("bad algorithm")
        claims = json.loads(_unb64(body))
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("malformed token") from exc
    if int(claims.get("exp", 0)) < int(time.time()):
        raise ValueError("token expired")
    if claims.get("role") not in ROLES or not claims.get("org_id"):
        raise ValueError("incomplete token")
    return claims


# --- Dependencies ---------------------------------------------------------------

def _unauthorized(detail: str = "Sign in required.") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(authorization: Optional[str] = Header(default=None)) -> AuthenticatedUser:
    """Resolves the signed-in user from a verified bearer token."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _unauthorized()
    try:
        claims = decode_access_token(authorization.split(" ", 1)[1].strip())
    except ValueError:
        raise _unauthorized("Your session is invalid or has expired. Please sign in again.")
    return AuthenticatedUser(
        user_id=str(claims["sub"]),
        email=claims.get("email", ""),
        name=claims.get("name", ""),
        role=claims["role"],
        org_id=claims["org_id"],
        capabilities=ROLE_CAPABILITIES[claims["role"]],
    )


def require_capability(capability: str):
    """Dependency factory: 403 when the signed-in user's role lacks the capability."""
    def _dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if capability not in user.capabilities:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have permission to do this.")
        return user

    return _dependency


require_knowledge_admin = require_capability("manage_knowledge_base")
require_document_auditor = require_capability("audit_documents")
require_telemetry_viewer = require_capability("view_telemetry")
require_history_viewer = require_capability("view_audit_history")
require_exporter = require_capability("export_reports")
require_reviewer = require_capability("review_claims")
require_admin = require_capability("manage_members")
