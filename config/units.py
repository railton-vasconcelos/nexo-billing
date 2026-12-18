"""Independent apartment units: each one has its own database and settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import SettingsConfigDict

from config.settings import Settings, get_settings

DEFAULT_UNIT = "ap132"
UNIT_IDS = (DEFAULT_UNIT, "apj")


class _ApjEnv(Settings):
    """Reads only the APJ_* variables."""

    model_config = SettingsConfigDict(**{**Settings.model_config, "env_prefix": "APJ_"})


def _apj_defaults(base: Settings) -> dict[str, object]:
    # Nada de Pix, grupo ou UC é herdado do AP132: cada unidade configura o seu.
    fields = Settings.model_fields
    own = [
        name
        for name in fields
        if name.startswith("pix_") and isinstance(fields[name].default, str)
    ] + ["evolution_group_jid", "enel_uc", "enel_client_number", "rent_payer_phone"]
    data_dir = Path(base.database_url.removeprefix("sqlite:///")).parent
    return {
        **{name: fields[name].default for name in own},
        # Login próprio (APJ_ADMIN_* ou trocado no painel): nunca o do AP132.
        "admin_username": "",
        "admin_password": "",
        "unit_name": "Apartamento J",
        # Resumo, contas e PDFs vão pro grupo das 4 moradoras.
        "evolution_group_name": "APJ Benfica",
        "database_url": f"sqlite:///{data_dir}/apj.db",
        "diagnostics_dir": str(data_dir / "apj" / "diagnostics"),
        "enel_invoices_dir": str(data_dir / "apj" / "enel_invoices"),
        "base_due_day": 10,
        # Sem cobrança: só o aviso no grupo quando as contas chegam.
        "collection_enabled": False,
        "rent_boleto_enabled": True,
        "default_condo_amount": 0,
        "default_internet_amount": "79.99",
        "default_iptu_amount": 0,
        "default_rent_amount": 0,
        "default_apartment_fund_fee": 0,
        "default_water_fee": 0,
    }


def build_unit_settings(unit: str, base: Settings) -> Settings:
    if unit == DEFAULT_UNIT:
        return base
    if unit not in UNIT_IDS:
        raise KeyError(unit)
    overrides = _ApjEnv().model_dump(exclude_unset=True)
    merged = Settings.model_validate({**base.model_dump(), **_apj_defaults(base), **overrides})
    # Sem UC própria a busca no Gmail pegaria a fatura do outro apartamento.
    if not (merged.enel_uc or merged.enel_client_number):
        merged.enel_enabled = False
    return merged


@lru_cache
def get_unit_settings(unit: str = DEFAULT_UNIT) -> Settings:
    return build_unit_settings(unit, get_settings())
