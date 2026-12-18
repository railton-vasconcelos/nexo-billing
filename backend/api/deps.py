"""Authentication, webhook secret verification, and FastAPI dependencies."""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, Header, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.db.session import get_db, resolve_unit_settings
from config.settings import Settings

SESSION_COOKIE_NAME = "nexo_session"
_bearer = HTTPBearer(auto_error=False)


def hash_password_pbkdf2(password: str, salt: str, iterations: int = 200_000) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


def verify_admin_password(plain_password: str, configured_password: str) -> bool:
    if not configured_password:
        return False
    if configured_password.startswith("pbkdf2_sha256$"):
        parts = configured_password.split("$")
        if len(parts) != 4:
            return False
        _, iter_str, salt, expected_hex = parts
        try:
            iterations = int(iter_str)
        except ValueError:
            return False
        computed = hashlib.pbkdf2_hmac(
            "sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), iterations
        ).hex()
        return hmac.compare_digest(computed, expected_hex)
    return hmac.compare_digest(plain_password, configured_password)


def create_access_token(username: str, settings: Settings) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": username,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> str | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=["HS256"])
        sub = payload.get("sub")
        return str(sub) if sub else None
    except jwt.PyJWTError:
        return None


def get_app_settings(
    x_unit: Annotated[str | None, Header(alias="X-Unit")] = None,
) -> Settings:
    return resolve_unit_settings(x_unit)


def require_admin(
    settings: Annotated[Settings, Depends(get_app_settings)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
    session_cookie: Annotated[str | None, Cookie(alias=SESSION_COOKIE_NAME)] = None,
) -> str:
    token = credentials.credentials if credentials else session_cookie
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticação necessária.",
        )
    username = decode_access_token(token, settings)
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão expirada ou token inválido.",
        )
    return username


def verify_webhook_secret(
    settings: Annotated[Settings, Depends(get_app_settings)],
    x_webhook_secret: Annotated[str | None, Header(alias="X-Webhook-Secret")] = None,
    apikey: Annotated[str | None, Header(alias="apikey")] = None,
    secret_query: Annotated[str | None, Query(alias="secret")] = None,
) -> None:
    expected = settings.evolution_webhook_secret.strip()
    if not expected:
        return
    provided = x_webhook_secret or apikey or secret_query or ""
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Segredo de webhook inválido.",
        )


DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_app_settings)]
AdminUser = Annotated[str, Depends(require_admin)]
