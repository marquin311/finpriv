from fastapi.testclient import TestClient


def test_unauthenticated_access_blocked(client: TestClient):
    resp = client.get("/api/v1/dashboard/home")
    assert resp.status_code == 401


def test_valid_login_sets_httponly_cookie_and_me_works(client: TestClient):
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@finpriv.local", "password": "FinPriv@2026!"},
    )
    assert resp.status_code == 200
    assert resp.json()["email"] == "admin@finpriv.local"

    set_cookie = resp.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "finpriv_session=" in set_cookie

    me_resp = client.get("/api/v1/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "admin@finpriv.local"


def test_brute_force_rate_limit_blocks_after_5_failures(client: TestClient):
    for attempt in range(5):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@finpriv.local", "password": f"wrong-pass-{attempt}"},
        )
        assert resp.status_code == 401, f"Expected 401 on attempt {attempt + 1}, got {resp.status_code}"

    # 6th attempt must be blocked with 429 and Retry-After header
    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@finpriv.local", "password": "FinPriv@2026!"},
    )
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers
    assert int(blocked.headers["retry-after"]) >= 1


def test_update_credentials_requires_current_password_and_rotates_login(client: TestClient):
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@finpriv.local", "password": "FinPriv@2026!"},
    )
    assert login_resp.status_code == 200

    bad_pw = client.put(
        "/api/v1/auth/credentials",
        json={
            "current_password": "wrong-current-password",
            "new_email": "owner@finpriv.example",
            "new_password": "NewStrongPassword!99",
        },
    )
    assert bad_pw.status_code == 400

    ok_update = client.put(
        "/api/v1/auth/credentials",
        json={
            "current_password": "FinPriv@2026!",
            "new_email": "owner@finpriv.example",
            "new_password": "NewStrongPassword!99",
            "full_name": "Titular Seguro",
        },
    )
    assert ok_update.status_code == 200
    assert ok_update.json()["email"] == "owner@finpriv.example"
    assert ok_update.json()["full_name"] == "Titular Seguro"

    client.post("/api/v1/auth/logout")
    old_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@finpriv.local", "password": "FinPriv@2026!"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@finpriv.example", "password": "NewStrongPassword!99"},
    )
    assert new_login.status_code == 200
