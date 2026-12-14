"""Rate limiting: per-IP before sign-in, per-user after, with Retry-After and no cross-user effects."""
import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.rate_limit import SlidingWindowLimiter
from app.main import app
from tests.helpers import auth_headers

client = TestClient(app)
VERIFY = {"text": "x", "mode": "audit_only"}


def _org():
    return f"org-rl{int(time.time() * 1000)}"


def test_window_allows_up_to_limit_then_refuses_then_recovers():
    lim = SlidingWindowLimiter()
    assert [lim.check("k", 3, 10, now=t) for t in (0, 1, 2)] == [0, 0, 0]
    wait = lim.check("k", 3, 10, now=3)
    assert 6.9 < wait <= 7.0                      # oldest hit (t=0) frees up at t=10
    assert lim.check("k", 3, 10, now=10.1) == 0   # window slid past the first hit


def test_keys_are_independent():
    lim = SlidingWindowLimiter()
    assert lim.check("a", 1, 60, now=0) == 0
    assert lim.check("a", 1, 60, now=1) > 0
    assert lim.check("b", 1, 60, now=1) == 0


def test_refused_hits_do_not_extend_the_block():
    lim = SlidingWindowLimiter()
    lim.check("k", 1, 10, now=0)
    for t in (1, 2, 3, 4):
        assert lim.check("k", 1, 10, now=t) > 0
    assert lim.check("k", 1, 10, now=10.1) == 0


def test_login_is_limited_per_ip(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_PER_MINUTE", 3)
    body = {"email": "nobody@example.com", "password": "wrong-password"}
    codes = [client.post("/v1/auth/login", json=body).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401]
    assert codes[3:] == [429, 429]
    r = client.post("/v1/auth/login", json=body)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    assert "try again" in r.json()["detail"].lower()


def test_login_limit_applies_across_different_emails(monkeypatch):
    """Credential stuffing rotates emails, so the per-email lockout alone is not enough."""
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_PER_MINUTE", 2)
    codes = [client.post("/v1/auth/login", json={"email": f"u{i}@example.com", "password": "pw-wrong-1"}).status_code for i in range(4)]
    assert codes == [401, 401, 429, 429]


def test_register_org_is_limited_per_ip(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_REGISTER_PER_HOUR", 2)
    codes = [client.post("/v1/auth/register-org", json={"org_name": "x", "name": "n", "email": "bad", "password": "short"}).status_code
             for _ in range(4)]
    assert 429 not in codes[:2] and codes[2:] == [429, 429]


def test_verify_is_limited_per_user_not_per_organization(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_VERIFY_PER_MINUTE", 2)
    org = _org()
    a = auth_headers("user", org, email=f"a@{org}.x")
    b = auth_headers("reviewer", org, email=f"b@{org}.x")
    sent = [client.post("/v1/verify", headers=a, json=VERIFY).status_code for _ in range(3)]
    assert sent[2] == 429 and 429 not in sent[:2]
    assert client.post("/v1/verify", headers=b, json=VERIFY).status_code != 429  # a teammate is unaffected


@pytest.mark.parametrize("path,role", [
    ("/v1/verify", "user"), ("/v1/verify/stream", "user"), ("/v1/audit/report", "user"),
])
def test_each_costly_route_is_limited(monkeypatch, path, role):
    monkeypatch.setattr(settings, "RATE_LIMIT_VERIFY_PER_MINUTE", 1)
    h = auth_headers(role, _org())
    body = {"title": "t", "domain": "academic", "document_text": "x"} if path == "/v1/audit/report" else VERIFY
    client.post(path, headers=h, json=body)
    assert client.post(path, headers=h, json=body).status_code == 429


def test_uploads_are_limited(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_UPLOAD_PER_MINUTE", 2)
    h = auth_headers("reviewer", _org())
    codes = [client.post("/v1/documents/ground_truth/upload", headers=h, data={"domain": "academic"},
                         files={"file": ("a.exe", b"MZ\x00\x00", "application/octet-stream")}).status_code for _ in range(3)]
    assert codes == [415, 415, 429]  # rejected files count too: that is the abuse being limited


def test_unauthenticated_requests_get_401_not_counted_against_anyone(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_VERIFY_PER_MINUTE", 1)
    assert [client.post("/v1/verify", json=VERIFY).status_code for _ in range(3)] == [401, 401, 401]


def test_limits_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_PER_MINUTE", 1)
    codes = [client.post("/v1/auth/login", json={"email": f"n{i}@example.com", "password": "wrong-password"}).status_code for i in range(4)]
    assert codes == [401, 401, 401, 401]
