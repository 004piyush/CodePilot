# backend/auth.py
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional, Set

import jwt
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from pydantic import BaseModel

ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)

USERS_DB_PATH = Path(__file__).resolve().parent / "users.db"
JWT_ALGORITHM = "HS256"
SESSION_TTL_SECONDS = 24 * 60 * 60  # 24 hours
PBKDF2_ITERATIONS = 260_000
# Fallback keeps local dev working across uvicorn reloads when JWT_SECRET is unset in .env
_DEV_JWT_FALLBACK = "codepilot-local-dev-jwt-secret-key-2026"
_INITIALIZED_USER_DBS: Set[str] = set()

router = APIRouter(prefix="/api/auth", tags=["auth"])
_bearer_scheme = HTTPBearer(auto_error=False)


class GoogleAuthRequest(BaseModel):
    credential: str


class SignUpRequest(BaseModel):
    first_name: str
    last_name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


def _get_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET", "").strip()
    return secret if secret else _DEV_JWT_FALLBACK


def _normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def hash_password(password: str) -> str:
    """Salts and hashes a password using PBKDF2-HMAC-SHA256."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifies a plaintext password against a stored PBKDF2-SHA256 hash."""
    if not password or not stored_hash:
        return False
    try:
        algorithm, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
    except ValueError:
        return False

    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    )
    return hmac.compare_digest(dk.hex(), expected_hex)


def _get_conn() -> sqlite3.Connection:
    db_key = str(Path(USERS_DB_PATH).resolve())
    conn = sqlite3.connect(USERS_DB_PATH, timeout=5.0)
    if db_key not in _INITIALIZED_USER_DBS:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                sub TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL DEFAULT '',
                password_hash TEXT,
                auth_provider TEXT NOT NULL DEFAULT 'google',
                picture TEXT DEFAULT '',
                last_login REAL NOT NULL
            )
            """
        )

        # Safely migrate pre-existing users tables created before local email/password support
        existing_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
        if "password_hash" not in existing_cols:
            conn.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
        if "auth_provider" not in existing_cols:
            conn.execute(
                "ALTER TABLE users ADD COLUMN auth_provider TEXT NOT NULL DEFAULT 'google'"
            )
        try:
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_unique ON users(email)"
            )
        except sqlite3.IntegrityError:
            pass

        conn.commit()
        _INITIALIZED_USER_DBS.add(db_key)
    return conn


def _row_to_user(row: tuple) -> Dict[str, Any]:
    return {
        "sub": row[0],
        "email": row[1],
        "name": row[2],
        "password_hash": row[3],
        "auth_provider": row[4] or "google",
        "picture": row[5] or "",
        "last_login": row[6],
    }


def upsert_user(
    sub: str,
    email: str,
    name: str = "",
    picture: str = "",
    last_login: Optional[float] = None,
    auth_provider: str = "google",
) -> Dict[str, Any]:
    """Persists or updates an authenticated user in SQLite."""
    normalized_email = _normalize_email(email)
    ts = last_login if last_login is not None else time.time()
    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO users (sub, email, name, password_hash, auth_provider, picture, last_login)
            VALUES (?, ?, ?, NULL, ?, ?, ?)
            ON CONFLICT(sub) DO UPDATE SET
                email = excluded.email,
                name = excluded.name,
                auth_provider = excluded.auth_provider,
                picture = excluded.picture,
                last_login = excluded.last_login
            """,
            (sub, normalized_email, name, auth_provider, picture, ts),
        )
        conn.commit()
    return {
        "sub": sub,
        "email": normalized_email,
        "name": name,
        "auth_provider": auth_provider,
        "picture": picture,
        "last_login": ts,
    }


def create_local_user(
    email: str,
    name: str,
    password_hash: str,
    last_login: Optional[float] = None,
) -> Dict[str, Any]:
    """Creates a local email/password user record in SQLite."""
    normalized_email = _normalize_email(email)
    sub = f"local:{uuid.uuid4()}"
    ts = last_login if last_login is not None else time.time()
    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO users (sub, email, name, password_hash, auth_provider, picture, last_login)
            VALUES (?, ?, ?, ?, 'local', '', ?)
            """,
            (sub, normalized_email, name, password_hash, ts),
        )
        conn.commit()
    return {
        "sub": sub,
        "email": normalized_email,
        "name": name,
        "auth_provider": "local",
        "picture": "",
        "last_login": ts,
    }


def update_user_last_login(sub: str, last_login: Optional[float] = None) -> float:
    ts = last_login if last_login is not None else time.time()
    with _get_conn() as conn:
        conn.execute("UPDATE users SET last_login = ? WHERE sub = ?", (ts, sub))
        conn.commit()
    return ts


def get_user_by_sub(sub: str) -> Optional[Dict[str, Any]]:
    """Fetches a persisted user record by subject ID."""
    with _get_conn() as conn:
        cursor = conn.execute(
            """
            SELECT sub, email, name, password_hash, auth_provider, picture, last_login
            FROM users WHERE sub = ?
            """,
            (sub,),
        )
        row = cursor.fetchone()
    return _row_to_user(row) if row else None


def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    """Fetches a persisted user record by normalized email address."""
    normalized_email = _normalize_email(email)
    if not normalized_email:
        return None
    with _get_conn() as conn:
        cursor = conn.execute(
            """
            SELECT sub, email, name, password_hash, auth_provider, picture, last_login
            FROM users WHERE lower(email) = ?
            """,
            (normalized_email,),
        )
        row = cursor.fetchone()
    return _row_to_user(row) if row else None


def create_session_token(user: Dict[str, Any]) -> str:
    """Signs a 24-hour HS256 backend session JWT for a verified user."""
    now = int(time.time())
    payload = {
        "sub": user["sub"],
        "email": user["email"],
        "name": user.get("name", ""),
        "picture": user.get("picture", ""),
        "auth_provider": user.get("auth_provider", "google"),
        "iat": now,
        "exp": now + SESSION_TTL_SECONDS,
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)


def _build_auth_response(user: Dict[str, Any]) -> Dict[str, Any]:
    access_token = create_session_token(user)
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": SESSION_TTL_SECONDS,
        "user": {
            "sub": user["sub"],
            "email": user["email"],
            "name": user["name"],
            "picture": user.get("picture", ""),
            "auth_provider": user.get("auth_provider", "google"),
        },
    }


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> Dict[str, Any]:
    """Validates the Bearer JWT and returns the authenticated user claims."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(
            credentials.credentials,
            _get_jwt_secret(),
            algorithms=[JWT_ALGORITHM],
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    sub = payload.get("sub")
    email = payload.get("email")
    if not sub or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return {
        "sub": sub,
        "email": email,
        "name": payload.get("name", ""),
        "picture": payload.get("picture", ""),
    }


@router.post("/google")
def google_sign_in(req: GoogleAuthRequest) -> Dict[str, Any]:
    """Verifies a Google ID token, upserts the user, and issues a session JWT."""
    credential = (req.credential or "").strip()
    if not credential:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing Google credential",
        )

    google_client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    if not google_client_id:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="GOOGLE_CLIENT_ID is not configured on the server",
        )

    try:
        idinfo = google_id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            google_client_id,
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token",
        )

    sub = idinfo.get("sub")
    email = idinfo.get("email")
    if not sub or not email or idinfo.get("email_verified") is False:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unverified Google account",
        )

    name = idinfo.get("name") or email.split("@")[0]
    picture = idinfo.get("picture") or ""

    user = upsert_user(
        sub=sub,
        email=email,
        name=name,
        picture=picture,
        auth_provider="google",
    )
    return _build_auth_response(user)


@router.post("/signup")
def email_sign_up(req: SignUpRequest) -> Dict[str, Any]:
    """Registers a new email/password account and issues a 24-hour session JWT."""
    first = (req.first_name or "").strip()
    last = (req.last_name or "").strip()
    normalized_email = _normalize_email(req.email)
    password = req.password or ""

    if not first or not last:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="First and last name are required",
        )
    if not normalized_email or "@" not in normalized_email or "." not in normalized_email.split("@")[-1]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enter a valid email address",
        )
    if len(password) < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 6 characters",
        )

    if get_user_by_email(normalized_email):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account already exists",
        )

    full_name = f"{first} {last}".strip()
    pw_hash = hash_password(password)
    try:
        user = create_local_user(
            email=normalized_email,
            name=full_name,
            password_hash=pw_hash,
        )
    except sqlite3.IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account already exists",
        )

    return _build_auth_response(user)


@router.post("/login")
def email_login(req: LoginRequest) -> Dict[str, Any]:
    """Authenticates an email/password account and issues a 24-hour session JWT."""
    normalized_email = _normalize_email(req.email)
    password = req.password or ""

    if not normalized_email or not password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    user = get_user_by_email(normalized_email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if user.get("auth_provider") == "google" and not user.get("password_hash"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This account is registered with Google Sign-In. Please continue with Google.",
        )

    if not verify_password(password, user.get("password_hash") or ""):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    user["last_login"] = update_user_last_login(user["sub"])
    return _build_auth_response(user)
