"""Admin authentication endpoints with lightweight login rate limiting."""

from __future__ import annotations

import hmac
import time
from collections import defaultdict

from fastapi import APIRouter, HTTPException, Request, Response, status

from backend.api.deps import (
    SESSION_COOKIE_NAME,
    AdminUser,
    AppSettings,
    create_access_token,
    verify_admin_password,
)
from backend.schemas import AuthUserResponse, LoginRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])

_FAILED_LOGINS: dict[str, list[float]] = defaultdict(list)
MAX_FAILED_ATTEMPTS = 5
WINDOW_SECONDS = 900


def _check_rate_limit(client_ip: str) -> None:
    now = time.monotonic()
    recent = [ts for ts in _FAILED_LOGINS[client_ip] if now - ts < WINDOW_SECONDS]
    _FAILED_LOGINS[client_ip] = recent
    if len(recent) >= MAX_FAILED_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas tentativas de login. Aguarde alguns minutos.",
        )


def _record_failure(client_ip: str) -> None:
    _FAILED_LOGINS[client_ip].append(time.monotonic())


@router.post("/login", response_model=AuthUserResponse)
def login(payload: LoginRequest, request: Request, response: Response, settings: AppSettings):
    # Atrás do gateway o peer é sempre o mesmo; o IP de verdade vem no X-Real-IP do nginx.
    client_ip = request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")
    _check_rate_limit(client_ip)

    valid_user = hmac.compare_digest(payload.username.strip(), settings.admin_username.strip())
    valid_pass = verify_admin_password(payload.password, settings.admin_password)

    if not (valid_user and valid_pass):
        _record_failure(client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário ou senha inválidos.",
        )

    _FAILED_LOGINS.pop(client_ip, None)
    token = create_access_token(settings.admin_username, settings)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )
    return AuthUserResponse(username=settings.admin_username, authenticated=True, token=token)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me", response_model=AuthUserResponse)
def me(admin: AdminUser):
    return AuthUserResponse(username=admin, authenticated=True)
