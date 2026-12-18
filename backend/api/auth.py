"""Panel authentication: login per unit, own-login change and brute-force limits."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status

from backend.api.deps import (
    SESSION_COOKIE_NAME,
    AuthDb,
    LoginUnits,
    SessionClaims,
    create_access_token,
)
from backend.api.ratelimit import SlidingWindow, client_ip
from backend.schemas import AuthUserResponse, ChangeCredentialsRequest, LoginRequest
from backend.services.credential_service import CredentialError, Login, authenticate, set_login
from config.settings import Settings
from config.units import DEFAULT_UNIT

router = APIRouter(prefix="/api/auth", tags=["auth"])

WINDOW_SECONDS = 900
# Por IP segura um atacante; por usuário segura quem troca de IP (botnet, proxy).
MAX_FAILED_ATTEMPTS = 5
MAX_FAILED_PER_USER = 10
_FAILED = SlidingWindow(WINDOW_SECONDS)


def _limit_keys(ip: str, username: str) -> list[tuple[str, int]]:
    return [(f"ip:{ip}", MAX_FAILED_ATTEMPTS), (f"user:{username.strip().casefold()}", MAX_FAILED_PER_USER)]


def _check_rate_limit(keys: list[tuple[str, int]]) -> None:
    waits = [w for key, limit in keys if (w := _FAILED.retry_after(key, limit)) is not None]
    if waits:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas tentativas de login. Aguarde alguns minutos.",
            headers={"Retry-After": str(int(max(waits)) + 1)},
        )


def _record_failure(keys: list[tuple[str, int]]) -> None:
    for key, _ in keys:
        _FAILED.add(key)


def _start_session(response: Response, login: Login, settings: Settings) -> AuthUserResponse:
    # O dono (login do AP132) vê todas as unidades; os demais ficam presos à sua.
    locked = None if login.unit == DEFAULT_UNIT else login.unit
    token = create_access_token(login.username, settings, unit=locked, version=login.version)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )
    return AuthUserResponse(username=login.username, unit=login.unit, locked=bool(locked), token=token)


@router.post("/login", response_model=AuthUserResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    units: LoginUnits,
    auth_db: AuthDb,
):
    keys = _limit_keys(client_ip(request), payload.username)
    _check_rate_limit(keys)

    match = authenticate(auth_db, units, payload.username.strip(), payload.password)
    if not match:
        _record_failure(keys)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário ou senha inválidos.",
        )

    for key, _ in keys:
        _FAILED.clear(key)
    return _start_session(response, match, dict(units)[match.unit])


@router.post("/credentials", response_model=AuthUserResponse)
def change_credentials(
    payload: ChangeCredentialsRequest,
    request: Request,
    response: Response,
    claims: SessionClaims,
    units: LoginUnits,
    auth_db: AuthDb,
):
    """Each person changes only their own login: the unit comes from the session, not the request."""
    unit = claims.get("unit") or DEFAULT_UNIT
    username = str(claims["sub"])
    keys = _limit_keys(client_ip(request), username)
    _check_rate_limit(keys)

    current = authenticate(auth_db, [(unit, dict(units)[unit])], username, payload.current_password)
    if current is None:
        _record_failure(keys)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Senha atual incorreta.")

    new_password = payload.new_password or payload.current_password
    try:
        updated = set_login(
            auth_db,
            units,
            unit,
            payload.username,
            new_password,
            actor=username,
            password_changed=bool(payload.new_password),
        )
    except CredentialError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    # Esta sessão continua; as outras (com a versão antiga) caem.
    return _start_session(response, updated, dict(units)[unit])


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me", response_model=AuthUserResponse)
def me(claims: SessionClaims):
    locked = claims.get("unit")
    return AuthUserResponse(
        username=claims["sub"], unit=locked or DEFAULT_UNIT, locked=bool(locked)
    )
