# backend/tests/test_auth.py
import sys
import time
from pathlib import Path
from unittest.mock import patch

import jwt
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import auth
import server


@pytest.fixture(autouse=True)
def isolated_auth_env(tmp_path, monkeypatch):
    """Isolates SQLite user storage, OAuth client ID, and JWT secret per test."""
    test_users_db = tmp_path / "test_users.db"
    monkeypatch.setattr(auth, "USERS_DB_PATH", test_users_db)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-google-client-id.apps.googleusercontent.com")
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-key-at-least-32-bytes-long")
    server.app.dependency_overrides.clear()
    yield
    server.app.dependency_overrides.clear()


@pytest.fixture()
def client():
    with patch("server.ensure_sandbox_container"):
        with TestClient(server.app) as tc:
            yield tc


def test_protected_routes_reject_unauthenticated_requests(client):
    protected_calls = [
        ("GET", "/api/models", None),
        ("POST", "/api/sandbox/reset", None),
        ("GET", "/api/workspace/files", None),
        ("GET", "/api/workspace/files/main.py", None),
        ("DELETE", "/api/workspace/files/main.py", None),
        ("POST", "/api/workspace/save", {"filename": "main.py", "content": "print(1)"}),
        ("POST", "/api/files/rename", {"old_filename": "a.py", "new_filename": "b.py"}),
        ("POST", "/api/execute", {"command": "python3 main.py"}),
        ("POST", "/api/sandbox/execute", {"command": "python3 main.py"}),
        ("POST", "/api/execute/stream", {"command": "python3 main.py"}),
        ("POST", "/api/chat", {"message": "hi", "history": []}),
        ("POST", "/api/chat/stream", {"message": "hi", "history": []}),
        ("POST", "/api/chat/approve", {"approval_id": "abc", "approved": True}),
    ]

    for method, path, payload in protected_calls:
        res = client.request(method, path, json=payload)
        assert res.status_code == 401, f"Expected 401 for {method} {path}, got {res.status_code}"
        assert res.json()["detail"] == "Authentication required"


@patch("auth.google_id_token.verify_oauth2_token")
def test_google_login_verifies_token_persists_user_and_grants_access(mock_verify, client):
    mock_verify.return_value = {
        "sub": "google-sub-12345",
        "email": "dev@example.com",
        "email_verified": True,
        "name": "Dev User",
        "picture": "https://example.com/avatar.png",
    }

    res = client.post("/api/auth/google", json={"credential": "valid-google-id-token"})
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 86400
    assert body["user"]["email"] == "dev@example.com"
    assert body["user"]["picture"] == "https://example.com/avatar.png"

    mock_verify.assert_called_once()
    call_args = mock_verify.call_args[0]
    assert call_args[0] == "valid-google-id-token"
    assert call_args[2] == "test-google-client-id.apps.googleusercontent.com"

    persisted = auth.get_user_by_sub("google-sub-12345")
    assert persisted is not None
    assert persisted["email"] == "dev@example.com"
    assert persisted["name"] == "Dev User"

    token = body["access_token"]
    with patch("server.list_workspace_files", return_value={"files": [{"filename": "main.py"}]}):
        ws_res = client.get(
            "/api/workspace/files",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert ws_res.status_code == 200
    assert ws_res.json()["files"] == [{"filename": "main.py"}]


@patch("auth.google_id_token.verify_oauth2_token", side_effect=ValueError("Invalid signature"))
def test_google_login_rejects_invalid_id_token(mock_verify, client):
    res = client.post("/api/auth/google", json={"credential": "bad-token"})
    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid Google ID token"


def test_expired_jwt_is_rejected(client):
    expired_token = jwt.encode(
        {
            "sub": "google-sub-12345",
            "email": "dev@example.com",
            "iat": int(time.time()) - 90000,
            "exp": int(time.time()) - 10,
        },
        auth._get_jwt_secret(),
        algorithm=auth.JWT_ALGORITHM,
    )

    res = client.get(
        "/api/workspace/files",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert res.status_code == 401
    assert res.json()["detail"] == "Authentication required"


def test_dependency_override_allows_endpoint_testing(client):
    server.app.dependency_overrides[auth.get_current_user] = lambda: {
        "sub": "test-sub",
        "email": "tester@example.com",
        "name": "Tester",
        "picture": "",
    }
    with patch("server.handle_user_chat", return_value={"type": "message", "content": "ok"}):
        res = client.post("/api/chat", json={"message": "hello", "history": []})
    assert res.status_code == 200
    assert res.json() == {"type": "message", "content": "ok"}


def test_email_signup_hashes_password_issues_jwt_and_rejects_duplicate(client):
    res = client.post(
        "/api/auth/signup",
        json={
            "first_name": "Ada",
            "last_name": "Lovelace",
            "email": "  Ada@Example.COM ",
            "password": "secret-password-123",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 86400
    assert body["user"]["email"] == "ada@example.com"
    assert body["user"]["name"] == "Ada Lovelace"
    assert body["user"]["auth_provider"] == "local"

    stored = auth.get_user_by_email("ada@example.com")
    assert stored is not None
    assert stored["password_hash"].startswith("pbkdf2_sha256$")
    assert stored["password_hash"] != "secret-password-123"
    assert auth.verify_password("secret-password-123", stored["password_hash"])

    # Protected route accepts the issued JWT
    with patch("server.list_workspace_files", return_value={"files": []}):
        ws_res = client.get(
            "/api/workspace/files",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )
    assert ws_res.status_code == 200

    # Duplicate email returns 409 Conflict
    dup = client.post(
        "/api/auth/signup",
        json={
            "first_name": "Ada",
            "last_name": "Lovelace",
            "email": "ada@example.com",
            "password": "another-password",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["detail"] == "Account already exists"


def test_email_login_verifies_password_and_rejects_mismatch_or_google_account(client):
    client.post(
        "/api/auth/signup",
        json={
            "first_name": "Grace",
            "last_name": "Hopper",
            "email": "grace@example.com",
            "password": "compiler-pass",
        },
    )

    ok_res = client.post(
        "/api/auth/login",
        json={"email": "GRACE@example.com", "password": "compiler-pass"},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["token_type"] == "bearer"
    assert ok_res.json()["user"]["email"] == "grace@example.com"

    bad_pw = client.post(
        "/api/auth/login",
        json={"email": "grace@example.com", "password": "wrong-password"},
    )
    assert bad_pw.status_code == 401
    assert bad_pw.json()["detail"] == "Invalid email or password"

    missing = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "compiler-pass"},
    )
    assert missing.status_code == 401
    assert missing.json()["detail"] == "Invalid email or password"

    # Google-only user receives clear guidance
    auth.upsert_user(sub="google-999", email="oauth@example.com", name="OAuth User")
    oauth_res = client.post(
        "/api/auth/login",
        json={"email": "oauth@example.com", "password": "any-password"},
    )
    assert oauth_res.status_code == 401
    assert "Google Sign-In" in oauth_res.json()["detail"]


def test_legacy_users_table_migrates_safely_for_local_auth(tmp_path, monkeypatch, client):
    import sqlite3

    legacy_db = tmp_path / "legacy_users.db"
    with sqlite3.connect(legacy_db) as conn:
        conn.execute(
            """
            CREATE TABLE users (
                sub TEXT PRIMARY KEY,
                email TEXT NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                picture TEXT NOT NULL DEFAULT '',
                last_login REAL NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO users (sub, email, name, picture, last_login) VALUES (?, ?, ?, ?, ?)",
            ("g-1", "legacy@example.com", "Legacy", "", 100.0),
        )
        conn.commit()

    monkeypatch.setattr(auth, "USERS_DB_PATH", legacy_db)

    res = client.post(
        "/api/auth/signup",
        json={
            "first_name": "New",
            "last_name": "User",
            "email": "new@example.com",
            "password": "password123",
        },
    )
    assert res.status_code == 200
    assert auth.get_user_by_sub("g-1")["auth_provider"] == "google"
    assert auth.get_user_by_email("new@example.com")["auth_provider"] == "local"
