"""Test helpers: signed bearer headers for a role and organization."""

from app.core.auth import create_access_token


def auth_headers(role: str = "user", org_id: str = "default", email: str | None = None) -> dict:
    email = email or f"{role}@{org_id}.example"
    token = create_access_token(f"{role}-{org_id}", email, role.title(), role, org_id)
    return {"Authorization": f"Bearer {token}"}
