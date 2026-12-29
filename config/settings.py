"""Centralized application settings loaded from environment / .env."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _split_csv(value: str | list[str]) -> list[str]:
    if isinstance(value, list):
        return [item.strip() for item in value if str(item).strip()]
    if not value:
        return []
    return [item.strip() for item in str(value).split(",") if item.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "config/.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Aplicação
    app_name: str = "Nexo Gestão de Rateio"
    unit_name: str = "AP132"
    base_due_day: int = Field(default=5, ge=1, le=28)
    collection_enabled: bool = True
    # Boleto da imobiliária: lançado no ciclo e o código vai para quem paga.
    rent_boleto_enabled: bool = False
    rent_payer_phone: str = ""
    # Área do cliente da imobiliária (sem CPF e senha a busca automática fica desligada).
    rent_site_token: str = "UA0WczGoXyCjO3TO"  # público: está no link "2ª via" do site
    rent_site_cpf: str = ""
    rent_site_password: str = ""
    app_env: str = "development"
    app_timezone: str = "America/Fortaleza"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://localhost:8000"

    # Banco de Dados
    database_url: str = "sqlite:///./data/ap132.db"
    diagnostics_dir: str = "./data/diagnostics"

    # Autenticação Administrativa
    admin_username: str = "admin"
    admin_password: str = "change-me-in-env"
    jwt_secret_key: str = "dev-insecure-secret-change-me-at-least-32-chars"
    jwt_expire_minutes: int = 720
    cookie_secure: bool = False
    # Limite de requisições por IP por minuto (login/troca de senha têm o seu, mais baixo).
    api_rate_limit_per_minute: int = 300
    auth_rate_limit_per_minute: int = 10

    # Valores padrão da competência (editáveis no painel)
    default_condo_amount: Decimal = Decimal("600.00")
    default_internet_amount: Decimal = Decimal("100.00")
    default_iptu_amount: Decimal = Decimal("107.81")
    default_rent_amount: Decimal = Decimal("1400.00")
    default_apartment_fund_fee: Decimal = Decimal("10.00")
    default_water_fee: Decimal = Decimal("7.00")

    # Validação estrita de comprovante Pix
    pix_expected_recipient_names: str = ""
    pix_expected_recipient_document: str = ""
    pix_expected_keys: str = ""
    pix_expected_institutions: str = ""
    pix_expected_account_hints: str = ""
    pix_tolerated_institutions: str = "Mercado Pago"
    pix_amount_tolerance: Decimal = Decimal("0.00")
    pix_underpay_tolerance: Decimal = Decimal("2.00")
    pix_allow_overpay: bool = True
    pix_display_key: str = ""
    pix_display_recipient: str = ""
    # Segunda chave: quando preenchida, internet e energia são pagas nela.
    pix_utilities_key: str = ""
    pix_utilities_recipient: str = ""
    pix_send_confirmation_message: bool = True

    # Evolution API (WhatsApp)
    evolution_api_url: str = ""
    evolution_api_key: str = ""
    evolution_instance_name: str = ""
    evolution_webhook_secret: str = ""
    evolution_group_jid: str = ""
    # Nome do grupo (ex.: "APJ Benfica"); quando preenchido, vale mais que o JID.
    evolution_group_name: str = ""
    evolution_admin_phone: str = ""
    evolution_timeout_seconds: float = 20.0

    # Enel Ceará (Fatura Digital via E-mail IMAP + Upload/Encaminhamento PDF)
    enel_enabled: bool = True
    enel_imap_host: str = "imap.gmail.com"
    enel_imap_port: int = 993
    enel_imap_user: str = ""
    enel_imap_password: str = ""
    enel_sender_filter: str = "enel"
    enel_uc: str = ""
    enel_client_number: str = ""
    enel_pdf_password: str = ""
    enel_send_pdf_to_group: bool = True
    enel_unlock_pdf_before_send: bool = True
    enel_invoices_dir: str = "./data/enel_invoices"

    # Agendamento & Regras de cobrança
    enel_sync_hour: int = 8
    enel_sync_minute: int = 0
    group_summary_hour: int = 9
    group_summary_minute: int = 0
    private_reminder_hour: int = 9
    private_reminder_minute: int = 30
    continue_reminders_after_due: bool = True
    reminder_max_days_overdue: int = Field(default=25, ge=0, le=60)
    notify_on_em_analise: bool = False

    @field_validator("pix_amount_tolerance", "pix_underpay_tolerance")
    @classmethod
    def validate_tolerance(cls, value: Decimal) -> Decimal:
        if value < Decimal("0.00"):
            raise ValueError("Tolerância de valor Pix não pode ser negativa")
        return value

    @property
    def cors_origins_list(self) -> list[str]:
        return _split_csv(self.cors_origins)

    @property
    def expected_recipient_names_list(self) -> list[str]:
        return _split_csv(self.pix_expected_recipient_names)

    @property
    def expected_keys_list(self) -> list[str]:
        return _split_csv(self.pix_expected_keys)

    @property
    def expected_institutions_list(self) -> list[str]:
        return _split_csv(self.pix_expected_institutions)

    @property
    def tolerated_institutions_list(self) -> list[str]:
        return _split_csv(self.pix_tolerated_institutions)

    @property
    def expected_account_hints_list(self) -> list[str]:
        return _split_csv(self.pix_expected_account_hints)

    @property
    def diagnostics_path(self) -> Path:
        path = Path(self.diagnostics_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def enel_invoices_path(self) -> Path:
        path = Path(self.enel_invoices_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
