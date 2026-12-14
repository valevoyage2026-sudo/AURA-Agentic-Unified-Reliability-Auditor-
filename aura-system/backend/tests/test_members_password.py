import time

from fastapi.testclient import TestClient

from app.api.v1.endpoints import auth_routes
from app.core.config import settings
from app.main import app
from tests.helpers import auth_headers

client = TestClient(app)


def _org(stamp, code=None):
    body = {"org_name": f"Org {stamp}", "name": "Ada", "email": f"ada{stamp}@x.io", "password": "longenough1"}
    if code is not None:
        body["invite_code"] = code
    r = client.post("/v1/auth/register-org", json=body)
    return r, {"Authorization": f"Bearer {r.json().get('access_token', '')}"}


def _add(h, stamp, role="user"):
    r = client.post("/v1/auth/members", headers=h,
                    json={"name": "Bo", "email": f"bo{stamp}{role}@x.io", "role": role, "password": "longenough1"})
    assert r.status_code == 201
    return r.json()["email"]


def _members(h):
    return {m["email"]: m for m in client.get("/v1/auth/members", headers=h).json()}


def test_invite_code_required_when_set(monkeypatch):
    monkeypatch.setattr(settings, "ORG_INVITE_CODE", "s3cret-code")
    stamp = int(time.time() * 1000)
    assert _org(stamp)[0].status_code == 403
    assert _org(stamp, "wrong")[0].status_code == 403
    assert _org(stamp, "s3cret-code")[0].status_code == 201


def test_signup_closed_in_production_without_code(monkeypatch):
    monkeypatch.setattr(settings, "ORG_INVITE_CODE", "")
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert _org(int(time.time() * 1000))[0].status_code == 403


def test_only_admin_manages_members():
    stamp = int(time.time() * 1000)
    _, h = _org(stamp)
    rev = _add(h, stamp, "reviewer")
    login = client.post("/v1/auth/login", json={"email": rev, "password": "longenough1"}).json()
    hr = {"Authorization": f"Bearer {login['access_token']}"}
    assert login["user"]["role"] == "reviewer"
    assert client.get("/v1/auth/members", headers=hr).status_code == 403
    assert client.post("/v1/auth/members", headers=hr, json={"name": "X", "email": "x@x.io", "password": "longenough1"}).status_code == 403
    assert client.get("/v1/reviews", headers=hr).status_code == 200  # reviewer work is unaffected
    assert client.get("/v1/reviews", headers=h).status_code == 200  # admin can review too


def test_list_and_deactivate_members_in_own_org_only():
    stamp = int(time.time() * 1000)
    _, h = _org(stamp)
    email = _add(h, stamp)
    members = _members(h)
    assert set(members) == {f"ada{stamp}@x.io", email}
    uid = members[email]["id"]
    assert client.get("/v1/auth/members", headers=auth_headers("user")).status_code == 403
    # another org's reviewer cannot see or touch this member
    _, other = _org(stamp + 1)
    assert client.post(f"/v1/auth/members/{uid}/active", headers=other, json={"active": False}).status_code == 404
    assert client.post(f"/v1/auth/members/{uid}/active", headers=h, json={"active": False}).status_code == 200
    login = {"email": email, "password": "longenough1"}
    assert client.post("/v1/auth/login", json=login).status_code == 401
    assert client.post(f"/v1/auth/members/{uid}/active", headers=h, json={"active": True}).status_code == 200
    assert client.post("/v1/auth/login", json=login).status_code == 200


def test_cannot_deactivate_self_or_last_admin():
    stamp = int(time.time() * 1000)
    r, h = _org(stamp)
    me = int(r.json()["user"]["id"])
    assert client.post(f"/v1/auth/members/{me}/active", headers=h, json={"active": False}).status_code == 409
    second = _add(h, stamp, "admin")
    second_id = _members(h)[second]["id"]
    # two admins: the second may be deactivated, leaving one
    assert client.post(f"/v1/auth/members/{second_id}/active", headers=h, json={"active": False}).status_code == 200


def test_last_active_admin_cannot_be_removed_by_another_admin():
    stamp = int(time.time() * 1000)
    r, h = _org(stamp)
    first = int(r.json()["user"]["id"])
    second = _add(h, stamp, "admin")
    second_login = client.post("/v1/auth/login", json={"email": second, "password": "longenough1"}).json()
    h2 = {"Authorization": f"Bearer {second_login['access_token']}"}
    assert client.post(f"/v1/auth/members/{first}/active", headers=h2, json={"active": False}).status_code == 200
    assert client.post(f"/v1/auth/members/{second_login['user']['id']}/active", headers=h2, json={"active": False}).status_code == 409


def test_change_password():
    auth_routes._FAILED.clear()
    stamp = int(time.time() * 1000)
    _, h = _org(stamp)
    email = f"ada{stamp}@x.io"
    url = "/v1/auth/password"
    assert client.post(url, headers=h, json={"current_password": "nope", "new_password": "brandnew123"}).status_code == 403
    assert client.post(url, headers=h, json={"current_password": "longenough1", "new_password": "short"}).status_code == 422
    assert client.post(url, headers=h, json={"current_password": "longenough1", "new_password": "longenough1"}).status_code == 422
    assert client.post(url, headers=h, json={"current_password": "longenough1", "new_password": "brandnew123"}).status_code == 204
    assert client.post("/v1/auth/login", json={"email": email, "password": "longenough1"}).status_code == 401
    assert client.post("/v1/auth/login", json={"email": email, "password": "brandnew123"}).status_code == 200
