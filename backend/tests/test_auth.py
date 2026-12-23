import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.services.security import hash_password, normalize_username, verify_password


def test_argon2id_password_hash_and_verify() -> None:
    hashed = hash_password("bardzo-bezpieczne-haslo")
    assert hashed.startswith("$argon2id$")
    assert verify_password("bardzo-bezpieczne-haslo", hashed) is True
    assert verify_password("zle-haslo", hashed) is False


def test_login_normalization() -> None:
    assert normalize_username("  Bebus  ") == "bebus"
    assert normalize_username("AnNa") == "anna"
    with pytest.raises(ValueError):
        normalize_username("   ")


def test_production_rejects_empty_or_short_secret() -> None:
    with pytest.raises(ValueError):
        Settings(environment="production", secret_key="").validate_runtime_secrets()
    with pytest.raises(ValueError):
        Settings(environment="production", secret_key="za-krotki").validate_runtime_secrets()

    Settings(
        environment="production",
        secret_key="a" * 32,
    ).validate_runtime_secrets()


def test_setup_rejects_invalid_token_and_blocks_repeat(api_client: TestClient) -> None:
    status_before = api_client.get("/api/auth/setup-status")
    assert status_before.status_code == 200
    assert status_before.json() == {"needs_setup": True}

    bad_setup = api_client.post(
        "/api/auth/setup",
        json={"setup_token": "zly-token", "password": "BezpieczneHaslo123!"},
    )
    assert bad_setup.status_code == 403

    good_setup = api_client.post(
        "/api/auth/setup",
        json={"setup_token": "test-setup-token-12345", "password": "BezpieczneHaslo123!"},
    )
    assert good_setup.status_code == 201
    data = good_setup.json()
    assert data["username"] == "bebus"
    assert data["is_admin"] is True

    status_after = api_client.get("/api/auth/setup-status")
    assert status_after.status_code == 200
    assert status_after.json() == {"needs_setup": False}

    repeat_setup = api_client.post(
        "/api/auth/setup",
        json={"setup_token": "test-setup-token-12345", "password": "InneHaslo123!"},
    )
    assert repeat_setup.status_code == 409


def test_protected_endpoint_requires_session(api_client: TestClient) -> None:
    response = api_client.get("/api/auth/me")
    assert response.status_code == 401


def test_login_cookies_csrf_and_logout(api_client: TestClient) -> None:
    api_client.post(
        "/api/auth/setup",
        json={"setup_token": "test-setup-token-12345", "password": "BezpieczneHaslo123!"},
    )

    login_res = api_client.post(
        "/api/auth/login",
        json={"username": "  BeBuS ", "password": "BezpieczneHaslo123!"},
    )
    assert login_res.status_code == 200
    assert login_res.json()["username"] == "bebus"

    set_cookies = login_res.headers.get_list("set-cookie")
    session_cookie_header = next(c for c in set_cookies if c.startswith("bebus_session="))
    csrf_cookie_header = next(c for c in set_cookies if c.startswith("bebus_csrf="))

    assert "HttpOnly" in session_cookie_header
    assert "SameSite=lax" in session_cookie_header
    assert "Secure" in session_cookie_header

    assert "HttpOnly" not in csrf_cookie_header
    assert "SameSite=lax" in csrf_cookie_header
    assert "Secure" in csrf_cookie_header

    me_res = api_client.get("/api/auth/me")
    assert me_res.status_code == 200
    assert me_res.json()["username"] == "bebus"

    # Logout without CSRF header must fail with 403
    logout_no_csrf = api_client.post("/api/auth/logout")
    assert logout_no_csrf.status_code == 403

    # Logout with wrong CSRF header must fail with 403
    logout_bad_csrf = api_client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": "wrong-csrf"},
    )
    assert logout_bad_csrf.status_code == 403

    # Logout with valid CSRF token succeeds and invalidates session
    csrf_value = api_client.cookies.get("bebus_csrf")
    assert csrf_value
    logout_ok = api_client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": csrf_value},
    )
    assert logout_ok.status_code == 204

    me_after = api_client.get("/api/auth/me")
    assert me_after.status_code == 401


def test_login_rate_limiting(api_client: TestClient) -> None:
    api_client.post(
        "/api/auth/setup",
        json={"setup_token": "test-setup-token-12345", "password": "BezpieczneHaslo123!"},
    )

    for _ in range(5):
        res = api_client.post(
            "/api/auth/login",
            json={"username": "bebus", "password": "zle-haslo"},
        )
        assert res.status_code == 401

    limited = api_client.post(
        "/api/auth/login",
        json={"username": "bebus", "password": "BezpieczneHaslo123!"},
    )
    assert limited.status_code == 429
