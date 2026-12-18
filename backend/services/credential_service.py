"""Panel logins: one per unit, hashed with Argon2id and stored in the AP132 database.

While a unit has no stored login, the ADMIN_* (or APJ_ADMIN_*) variables of the .env are
used; the first successful login moves them into the database with an Argon2id hash.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy.orm import Session

from backend.db.models import AdminCredential
from backend.services.audit_service import record_audit
from config.settings import Settings

# Argon2id (RFC 9106): 64 MiB de memória por tentativa torna força bruta em GPU inviável.
_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=4)
_DUMMY_HASH = _hasher.hash("equaliza-o-tempo-de-resposta")
INSECURE_DEFAULT_PASSWORD = "change-me-in-env"
USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
MIN_PASSWORD, MAX_PASSWORD = 8, 128


class CredentialError(ValueError):
    """Invalid change request; the message is shown to the user."""


@dataclass(frozen=True)
class Login:
    unit: str
    username: str
    password_hash: str
    version: int
    stored: bool


def hash_password_pbkdf2(password: str, salt: str, iterations: int = 200_000) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


def verify_admin_password(plain_password: str, configured_password: str) -> bool:
    """Legacy .env formats: pbkdf2_sha256$... or plain text."""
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
    return hmac.compare_digest(plain_password.encode("utf-8"), configured_password.encode("utf-8"))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(plain: str, stored: str) -> bool:
    if not stored or stored == INSECURE_DEFAULT_PASSWORD:
        return False
    if stored.startswith("$argon2"):
        try:
            return _hasher.verify(stored, plain)
        except (VerificationError, InvalidHashError):
            return False
    return verify_admin_password(plain, stored)


def same_username(a: str, b: str) -> bool:
    return hmac.compare_digest(a.strip().casefold().encode(), b.strip().casefold().encode())


def current_login(db: Session, unit: str, settings: Settings) -> Login | None:
    row = db.get(AdminCredential, unit)
    if row:
        return Login(unit, row.username, row.password_hash, row.version, True)
    username = settings.admin_username.strip()
    if username and settings.admin_password:
        return Login(unit, username, settings.admin_password, 0, False)
    return None


def _save(db: Session, unit: str, username: str, password_hash: str, *, bump: bool) -> Login:
    row = db.get(AdminCredential, unit)
    if row is None:
        row = AdminCredential(unit=unit, username=username, password_hash=password_hash, version=0)
        db.add(row)
    row.username, row.password_hash = username, password_hash
    if bump:
        row.version += 1
    db.commit()
    return Login(unit, row.username, row.password_hash, row.version, True)


def authenticate(
    db: Session, units: list[tuple[str, Settings]], username: str, password: str
) -> Login | None:
    """Returns the login of the unit whose username and password match."""
    for unit, settings in units:
        login = current_login(db, unit, settings)
        if login is None or not same_username(login.username, username):
            continue
        if not verify_password(password, login.password_hash):
            return None
        # Senha vinda do .env (ou hash antigo) passa a ser guardada como Argon2id.
        if not login.stored or not login.password_hash.startswith("$argon2") or _hasher.check_needs_rehash(
            login.password_hash
        ):
            login = _save(db, unit, login.username, hash_password(password), bump=False)
        return login
    # Usuário inexistente custa o mesmo tempo que senha errada: não dá para descobrir logins.
    verify_password(password, _DUMMY_HASH)
    return None


def set_login(
    db: Session,
    units: list[tuple[str, Settings]],
    unit: str,
    username: str,
    password: str,
    *,
    actor: str,
    password_changed: bool = True,
) -> Login:
    """Changes the login of one unit (the password is always re-hashed with Argon2id)."""
    username = username.strip()
    if not USERNAME_RE.fullmatch(username):
        raise CredentialError("O usuário deve ter de 3 a 32 letras, números, ponto, hífen ou _.")
    for other, settings in units:
        login = current_login(db, other, settings)
        if other != unit and login and same_username(login.username, username):
            raise CredentialError("Esse usuário já está em uso.")

    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise CredentialError(f"A senha deve ter de {MIN_PASSWORD} a {MAX_PASSWORD} caracteres.")
    if same_username(password, username):
        raise CredentialError("A senha não pode ser igual ao usuário.")
    current = current_login(db, unit, dict(units)[unit])

    record_audit(
        db,
        entity_type="login",
        entity_id=0,
        action="credentials_changed",
        actor=actor,
        before={"unit": unit, "username": current.username if current else None},
        after={"unit": unit, "username": username, "password_changed": password_changed},
    )
    # Versão nova derruba as sessões abertas com o login antigo.
    return _save(db, unit, username, hash_password(password), bump=True)
