"""Sign-in endpoints: login, current user, and a development-only demo login."""

import time
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthenticatedUser, create_access_token, get_current_user, hash_password, verify_password,
)
from app.core.config import settings
from app.db import crud
from app.db.session import get_db

router = APIRouter(prefix="/v1/auth", tags=["auth"])

_FAILED: Dict[str, List[float]] = {}
_MAX_FAILURES = 5
_WINDOW_SECONDS = 15 * 60


class LoginRequest(BaseModel):
    email: str
    password: str


class DemoLoginRequest(BaseModel):
    role: Literal["user", "reviewer"]


class OrgProfile(BaseModel):
    org_id: str
    name: str
    policy_pack: str
    logo_url: Optional[str] = None
    accent_color: Optional[str] = None


class SessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: Dict[str, str]
    organization: OrgProfile


def _org_profile(db: Session, org_id: str) -> OrgProfile:
    org = crud.get_organization(db, org_id)
    if not org or not org.active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Your organization is not active.")
    return OrgProfile(
        org_id=org.org_id, name=org.name, policy_pack=org.policy_pack,
        logo_url=org.logo_url, accent_color=org.accent_color,
    )


def _session(db: Session, user) -> SessionResponse:
    org = _org_profile(db, user.org_id)
    token = create_access_token(str(user.id), user.email, user.name, user.role, user.org_id)
    return SessionResponse(
        access_token=token,
        user={"id": str(user.id), "email": user.email, "name": user.name, "role": user.role,
              "department": user.department or ""},
        organization=org,
    )


def _throttled(email: str) -> bool:
    now = time.time()
    recent = [t for t in _FAILED.get(email, []) if now - t < _WINDOW_SECONDS]
    _FAILED[email] = recent
    return len(recent) >= _MAX_FAILURES


@router.post("/login", response_model=SessionResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    email = req.email.strip().lower()
    if _throttled(email):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many attempts. Try again later.")
    user = crud.get_user_by_email(db, email)
    if not user or not user.active or not verify_password(req.password, user.password_hash):
        _FAILED.setdefault(email, []).append(time.time())
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email or password is not correct.")
    _FAILED.pop(email, None)
    return _session(db, user)


@router.get("/me", response_model=SessionResponse)
def me(user: AuthenticatedUser = Depends(get_current_user), db: Session = Depends(get_db)):
    record = crud.get_user_by_email(db, user.email)
    if not record or not record.active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="This account is no longer active.")
    return _session(db, record)


@router.post("/demo", response_model=SessionResponse)
def demo_login(req: DemoLoginRequest, db: Session = Depends(get_db)):
    """Development only. Disabled unless ALLOW_DEMO_LOGIN is set."""
    if not settings.ALLOW_DEMO_LOGIN or settings.ENVIRONMENT.lower() == "production":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    crud.ensure_default_org(db)
    email = f"{req.role}@demo.example"
    user = crud.get_user_by_email(db, email)
    if not user:
        name = "Demo Reviewer" if req.role == "reviewer" else "Demo User"
        user = crud.create_user(db, email, name, req.role, "default", password_hash=hash_password("demo-not-used"))
    return _session(db, user)
