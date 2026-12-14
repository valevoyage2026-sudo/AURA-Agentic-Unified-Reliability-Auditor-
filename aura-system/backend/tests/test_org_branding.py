import time

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64


def _admin():
    s = int(time.time() * 1000)
    r = client.post("/v1/auth/register-org", json={"org_name": f"Brand {s}", "name": "A", "email": f"a{s}@x.io", "password": "longenough1"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, s


def _logo(h, data, name="logo.png"):
    return client.put("/v1/auth/org/logo", headers=h, files={"file": (name, data, "image/png")})


def test_accent_colour_validation_and_effect():
    h, _ = _admin()
    assert client.put("/v1/auth/org/accent", headers=h, json={"accent_color": "red"}).status_code == 422
    assert client.put("/v1/auth/org/accent", headers=h, json={"accent_color": "#ffff00"}).status_code == 422  # too light
    ok = client.put("/v1/auth/org/accent", headers=h, json={"accent_color": "#1E7B5E"})
    assert ok.status_code == 200 and ok.json()["accent_color"] == "#1e7b5e"
    assert client.get("/v1/auth/me", headers=h).json()["organization"]["accent_color"] == "#1e7b5e"
    assert client.put("/v1/auth/org/accent", headers=h, json={"accent_color": None}).json()["accent_color"] is None


def test_logo_upload_serve_and_remove():
    h, _ = _admin()
    assert client.get("/v1/auth/org/logo", headers=h).status_code == 404
    r = _logo(h, PNG)
    assert r.status_code == 200 and r.json()["logo_url"] == "/v1/auth/org/logo"
    got = client.get("/v1/auth/org/logo", headers=h)
    assert got.content == PNG and got.headers["content-type"] == "image/png" and got.headers["x-content-type-options"] == "nosniff"
    assert _logo(h, JPEG).status_code == 200
    assert client.get("/v1/auth/org/logo", headers=h).headers["content-type"] == "image/jpeg"
    assert client.delete("/v1/auth/org/logo", headers=h).json()["logo_url"] is None
    assert client.get("/v1/auth/org/logo", headers=h).status_code == 404


def test_logo_rejects_svg_wrong_type_and_oversize():
    h, _ = _admin()
    assert _logo(h, b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "x.png").status_code == 415
    assert _logo(h, b"GIF89a" + b"0" * 10).status_code == 415
    assert _logo(h, PNG + b"0" * (200 * 1024)).status_code == 413


def test_logo_is_private_to_the_organization_and_admin_only():
    h1, s = _admin()
    _logo(h1, PNG)
    h2, _ = _admin()
    assert client.get("/v1/auth/org/logo", headers=h2).status_code == 404  # other org sees none
    client.post("/v1/auth/members", headers=h1, json={"name": "R", "email": f"r{s}@x.io", "role": "reviewer", "password": "longenough1"})
    rev = client.post("/v1/auth/login", json={"email": f"r{s}@x.io", "password": "longenough1"}).json()
    hr = {"Authorization": f"Bearer {rev['access_token']}"}
    assert _logo(hr, PNG).status_code == 403
    assert client.put("/v1/auth/org/accent", headers=hr, json={"accent_color": "#1e7b5e"}).status_code == 403
    assert client.get("/v1/auth/org/logo", headers=hr).status_code == 200  # members can read
    assert client.get("/v1/auth/org/logo").status_code == 401
