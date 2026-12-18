"""Pytest fixtures for Nexo unit and integration tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api import auth as auth_api
from backend.api.deps import get_app_settings, get_auth_db, get_login_units
from backend.db.base import Base
from backend.db.session import get_db
from backend.integrations.evolution_client import EvolutionSendResult
from backend.main import create_app
from config.settings import Settings
from config.units import UNIT_IDS, build_unit_settings


@dataclass
class FakeEvolutionClient:
    sent_messages: list[tuple[str, str]] = field(default_factory=list)
    sent_documents: list[tuple[str, str, bytes, str]] = field(default_factory=list)
    media_bytes_map: dict[str, bytes] = field(default_factory=dict)
    should_fail: bool = False
    groups: dict[str, str] = field(default_factory=dict)

    def find_group_jid(self, name: str) -> str | None:
        return self.groups.get(name)

    @property
    def is_configured(self) -> bool:
        return True

    def send_text(self, target: str, text: str) -> EvolutionSendResult:
        if self.should_fail:
            return EvolutionSendResult(ok=False, status_code=503, error="Simulated Evolution failure")
        self.sent_messages.append((target, text))
        return EvolutionSendResult(ok=True, status_code=200, response_body={"ok": True})

    def send_document(
        self,
        target: str,
        file_bytes: bytes,
        filename: str,
        caption: str = "",
        mimetype: str = "application/pdf",
    ) -> EvolutionSendResult:
        if self.should_fail:
            return EvolutionSendResult(ok=False, status_code=503, error="Simulated Evolution failure")
        self.sent_documents.append((target, filename, file_bytes, caption))
        return EvolutionSendResult(ok=True, status_code=200, response_body={"ok": True})

    def download_media_bytes(self, message_data: dict[str, Any]) -> bytes | None:
        msg_id = str((message_data.get("key") or {}).get("id") or "")
        if msg_id in self.media_bytes_map:
            return self.media_bytes_map[msg_id]
        # Delegate inline base64 decoding if present
        from backend.integrations.evolution_client import _decode_base64_payload

        inline = message_data.get("message", {}).get("base64") or message_data.get("base64")
        if isinstance(inline, str):
            return _decode_base64_payload(inline)
        return None


@pytest.fixture()
def test_settings(tmp_path) -> Settings:
    return Settings(
        app_env="test",
        database_url="sqlite:///:memory:",
        diagnostics_dir=str(tmp_path / "diagnostics"),
        admin_username="admin",
        admin_password="super-secret-test-password",
        jwt_secret_key="test-jwt-secret-key-with-at-least-32-bytes",
        cookie_secure=False,
        pix_expected_recipient_names="Railton Santiago,Railton S. Silva",
        pix_expected_recipient_document="123.456.789-00",
        pix_expected_keys="railton@ap132.com,85999990000",
        pix_expected_institutions="Nubank,Nu Pagamentos,Banco Inter",
        pix_expected_account_hints="0001,987654-3",
        pix_display_key="railton@ap132.com",
        pix_display_recipient="Railton Santiago (Nubank)",
        evolution_api_url="http://evolution.test",
        evolution_api_key="test-key",
        evolution_instance_name="ap132",
        evolution_webhook_secret="webhook-secret-123",
        evolution_group_jid="120363999999999@g.us",
        evolution_admin_phone="5585999990000",
        enel_uc="4983457",
        enel_client_number="62915382",
        enel_pdf_password="08600",
        enel_invoices_dir=str(tmp_path / "enel_invoices"),
    )


@pytest.fixture()
def db_session() -> Session:
    import backend.db.models  # noqa: F401

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def fake_evolution() -> FakeEvolutionClient:
    return FakeEvolutionClient()


@pytest.fixture()
def api_client(db_session: Session, test_settings: Settings) -> TestClient:
    app = create_app()

    def _override_db():
        yield db_session

    def _override_settings():
        return test_settings

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_app_settings] = _override_settings
    app.dependency_overrides[get_auth_db] = _override_db
    auth_api._FAILED._hits.clear()
    app.dependency_overrides[get_login_units] = lambda: [
        (unit, build_unit_settings(unit, test_settings)) for unit in UNIT_IDS
    ]

    with TestClient(app) as client:
        yield client


@pytest.fixture()
def auth_client(api_client: TestClient, test_settings: Settings) -> TestClient:
    res = api_client.post(
        "/api/auth/login",
        json={"username": test_settings.admin_username, "password": test_settings.admin_password},
    )
    assert res.status_code == 200
    return api_client
