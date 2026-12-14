"""Sign-in endpoints: login, current user, and a development-only demo login."""

import re
import time
import secrets
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthenticatedUser, create_access_token, get_current_user, hash_password, require_admin, verify_password,
)
from app.core.config import settings
from app.core.rate_limit import login_limit, register_limit, admin_limit
from app.db import crud
from app.db.session import get_db

router = APIRouter(prefix="/v1/auth", tags=["auth"])

_LOGO_PATH = "/v1/auth/org/logo"
_MAX_LOGO_BYTES = 200 * 1024
_MIN_ACCENT_CONTRAST = 4.5  # against white text on buttons (WCAG AA)
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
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
        logo_url=_LOGO_PATH if org.logo_mime else None, accent_color=org.accent_color,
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


@router.post("/login", response_model=SessionResponse, dependencies=[Depends(login_limit)])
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


class RegisterOrgRequest(BaseModel):
    org_name: str
    policy_pack: str = "registrar"
    name: str
    email: str
    password: str
    invite_code: str = ""


class AddMemberRequest(BaseModel):
    name: str
    email: str
    role: Literal["user", "reviewer", "admin"] = "user"
    password: str


def _check_password(password: str) -> None:
    if len(password) < 8:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Password must be at least 8 characters.")


def _check_invite_code(given: str) -> None:
    """Creating an organization needs the operator's invite code. Without one set, only development is open."""
    expected = settings.ORG_INVITE_CODE
    if not expected:
        if settings.ENVIRONMENT.lower() == "production":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization sign-up is closed.")
        return
    if not secrets.compare_digest(given.encode(), expected.encode()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="The invite code is not correct.")


def _slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "org"
    return base if len(base) >= 2 else f"{base}-org"


@router.post("/register-org", response_model=SessionResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(register_limit)])
def register_org(req: RegisterOrgRequest, db: Session = Depends(get_db)):
    """Creates a new organization and its first admin account, then signs that admin in."""
    _check_invite_code(req.invite_code)
    _check_password(req.password)
    if crud.get_user_by_email(db, req.email):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")
    org_id = _slug(req.org_name)
    if crud.get_organization(db, org_id) or org_id == "default":
        org_id = f"{org_id[:55]}-{secrets.token_hex(3)}"
    try:
        crud.create_organization(db, org_id, req.org_name.strip(), req.policy_pack)
        user = crud.create_user(db, req.email, req.name.strip(), "admin", org_id, password_hash=hash_password(req.password))
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err))
    return _session(db, user)


@router.post("/members", status_code=status.HTTP_201_CREATED, dependencies=[Depends(admin_limit)])
def add_member(req: AddMemberRequest, admin: AuthenticatedUser = Depends(require_admin), db: Session = Depends(get_db)):
    """Admin only: adds a member to the admin's own organization."""
    _check_password(req.password)
    if crud.get_user_by_email(db, req.email):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")
    try:
        user = crud.create_user(db, req.email, req.name.strip(), req.role, admin.org_id, password_hash=hash_password(req.password))
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(err))
    return {"email": user.email, "name": user.name, "role": user.role, "org_id": user.org_id}


class ActiveRequest(BaseModel):
    active: bool


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str


@router.get("/members")
def list_members(admin: AuthenticatedUser = Depends(require_admin), db: Session = Depends(get_db)):
    """Admin only: members of the admin's own organization."""
    return [
        {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "department": u.department or "", "active": u.active}
        for u in crud.list_users(db, admin.org_id)
    ]


@router.post("/members/{user_id}/active", dependencies=[Depends(admin_limit)])
def set_member_active(user_id: int, req: ActiveRequest, admin: AuthenticatedUser = Depends(require_admin), db: Session = Depends(get_db)):
    """Admin only: deactivate or reactivate a member of the same organization."""
    target = crud.get_user_in_org(db, user_id, admin.org_id)
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")
    if not req.active:
        if str(target.id) == admin.user_id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You cannot deactivate your own account.")
        if target.role == "admin" and target.active and crud.count_active_admins(db, admin.org_id) <= 1:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The organization needs at least one active admin.")
    target = crud.set_user_active(db, target, req.active)
    return {"id": target.id, "email": target.email, "active": target.active}


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(admin_limit)])
def change_password(req: PasswordChangeRequest, user: AuthenticatedUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Any signed-in user: change their own password after proving the current one."""
    if _throttled(user.email):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many attempts. Try again later.")
    record = crud.get_user_by_email(db, user.email)
    if not record or not record.active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="This account is no longer active.")
    if not verify_password(req.current_password, record.password_hash):
        _FAILED.setdefault(user.email, []).append(time.time())
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Current password is not correct.")
    _check_password(req.new_password)
    if req.new_password == req.current_password:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a different password.")
    crud.set_user_password(db, record, hash_password(req.new_password))


# --- Organization branding (admin only) ------------------------------------------

def _contrast_with_white(hex_color: str) -> float:
    channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    luminance = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return 1.05 / (luminance + 0.05)


def _sniff_image(data: bytes) -> Optional[str]:
    """Decides the type from the file's own bytes, never from the name or the client's content type."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


class AccentRequest(BaseModel):
    accent_color: Optional[str] = None  # "#RRGGBB", or null to go back to the default


@router.put("/org/accent", response_model=OrgProfile, dependencies=[Depends(admin_limit)])
def set_accent(req: AccentRequest, admin: AuthenticatedUser = Depends(require_admin), db: Session = Depends(get_db)):
    color = req.accent_color
    if color is not None:
        if not _HEX.match(color):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Use a colour like #1e7b5e.")
        if _contrast_with_white(color) < _MIN_ACCENT_CONTRAST:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="That colour is too light for white text. Pick a darker one.")
        color = color.lower()
    org = crud.get_organization(db, admin.org_id)
    crud.set_org_accent(db, org, color)
    return _org_profile(db, admin.org_id)


@router.put("/org/logo", response_model=OrgProfile, dependencies=[Depends(admin_limit)])
async def upload_logo(file: UploadFile = File(...), admin: AuthenticatedUser = Depends(require_admin), db: Session = Depends(get_db)):
    data = await file.read(_MAX_LOGO_BYTES + 1)
    if len(data) > _MAX_LOGO_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="The logo must be 200 KB or smaller.")
    mime = _sniff_image(data)
    if not mime:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="The logo must be a PNG or JPEG image.")
    crud.set_org_logo(db, crud.get_organization(db, admin.org_id), mime, data)
    return _org_profile(db, admin.org_id)


@router.delete("/org/logo", response_model=OrgProfile, dependencies=[Depends(admin_limit)])
def remove_logo(admin: AuthenticatedUser = Depends(require_admin), db: Session = Depends(get_db)):
    crud.set_org_logo(db, crud.get_organization(db, admin.org_id), None, None)
    return _org_profile(db, admin.org_id)


@router.get("/org/logo")
def get_logo(user: AuthenticatedUser = Depends(get_current_user), db: Session = Depends(get_db)):
    """Any signed-in member: their own organization's logo only."""
    org = crud.get_organization(db, user.org_id)
    if not org or not org.logo_mime or not org.logo_data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No logo.")
    return Response(
        content=bytes(org.logo_data), media_type=org.logo_mime,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"},
    )
