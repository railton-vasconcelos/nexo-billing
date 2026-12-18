"""Authentication, webhook secret verification, and FastAPI dependencies."""

from __future__ import annotations

import hmac
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, Header, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.db.session import get_db, get_session_factory, resolve_unit_settings
from backend.services.credential_service import (  # noqa: F401  (reexportados)
    current_login,
    hash_password_pbkdf2,
    same_username,
    verify_admin_password,
)
from config.settings import Settings
from config.units import DEFAULT_UNIT, UNIT_IDS, get_unit_settings

SESSION_COOKIE_NAME = "nexo_session"
_bearer = HTTPBearer(auto_error=False)


def create_access_token(
    username: str, settings: Settings, unit: str | None = None, version: int = 0
) -> str:
    """`unit` prende a sessão a uma só unidade; `version` cai quando o login é trocado."""
    now = datetime.now(UTC)
    payload = {
        "sub": username,
        **({"unit": unit} if unit else {}),
        "cv": version,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm="HS256")


def decode_access_token(token: str, settings: Settings) -> dict | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return payload if payload.get("sub") else None


def get_login_units() -> list[tuple[str, Settings]]:
    """Unidades na ordem em que o login é tentado: o AP132 (dono) vem primeiro."""
    return [(unit, get_unit_settings(unit)) for unit in UNIT_IDS]


def get_auth_db() -> Generator[Session, None, None]:
    """Logins ficam sempre no banco do AP132, qualquer que seja a unidade aberta."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def get_app_settings(
    x_unit: Annotated[str | None, Header(alias="X-Unit")] = None,
) -> Settings:
    return resolve_unit_settings(x_unit)


def get_session(
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_db: Annotated[Session, Depends(get_auth_db)],
    units: Annotated[list[tuple[str, Settings]], Depends(get_login_units)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
    session_cookie: Annotated[str | None, Cookie(alias=SESSION_COOKIE_NAME)] = None,
) -> dict:
    token = credentials.credentials if credentials else session_cookie
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticação necessária.",
        )
    claims = decode_access_token(token, settings)
    home = (claims or {}).get("unit") or DEFAULT_UNIT
    login = current_login(auth_db, home, dict(units)[home]) if home in dict(units) else None
    # Senha ou usuário trocados depois do login: a sessão antiga não vale mais.
    if (
        not claims
        or login is None
        or not same_username(login.username, str(claims["sub"]))
        or claims.get("cv", 0) != login.version
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão expirada ou token inválido.",
        )
    return claims


def require_admin(
    claims: Annotated[dict, Depends(get_session)],
    x_unit: Annotated[str | None, Header(alias="X-Unit")] = None,
) -> str:
    locked = claims.get("unit")
    if locked and locked != (x_unit or DEFAULT_UNIT):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Este login não tem acesso a esta unidade.",
        )
    return str(claims["sub"])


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
SessionClaims = Annotated[dict, Depends(get_session)]
LoginUnits = Annotated[list[tuple[str, Settings]], Depends(get_login_units)]
AuthDb = Annotated[Session, Depends(get_auth_db)]
