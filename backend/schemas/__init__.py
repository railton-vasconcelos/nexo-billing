"""Pydantic v2 API schemas for Nexo."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class ChangeCredentialsRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    username: str = Field(min_length=1, max_length=64)
    # Vazio mantém a senha atual (só troca o usuário).
    new_password: str | None = Field(default=None, max_length=256)


class AuthUserResponse(BaseModel):
    username: str
    authenticated: bool = True
    token: str | None = None
    # Unidade para onde o login leva; `locked` impede trocar para outra.
    unit: str = "ap132"
    locked: bool = False


class ResidentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    nickname: str | None = Field(default=None, max_length=60)
    phone: str = Field(min_length=8, max_length=32)
    whatsapp_lid: str | None = Field(default=None, max_length=64)
    pix_payer_aliases: str | None = Field(default=None, max_length=500)
    active: bool = True


BILLING_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


class ResidentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    nickname: str | None = Field(default=None, max_length=60)
    phone: str | None = Field(default=None, min_length=8, max_length=32)
    whatsapp_lid: str | None = Field(default=None, max_length=64)
    pix_payer_aliases: str | None = Field(default=None, max_length=500)
    active: bool | None = None
    # Último mês (YYYY-MM, inclusive) em que o morador entra no rateio. Enviar junto com
    # active=false para desativar a partir do mês seguinte sem mexer nos meses anteriores.
    active_until: str | None = Field(default=None, pattern=BILLING_MONTH_PATTERN)


class ResidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    nickname: str | None
    phone: str
    whatsapp_lid: str | None
    pix_payer_aliases: str | None
    active: bool  # ativo na competência atual
    active_until: str | None = None
    created_at: datetime
    updated_at: datetime


class CycleBaseUpdate(BaseModel):
    condo_amount: Decimal = Field(ge=0)
    internet_amount: Decimal = Field(ge=0)
    iptu_amount: Decimal = Field(ge=0)
    rent_amount: Decimal = Field(ge=0)
    water_bill_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    bank_fee_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    apartment_fund_fee: Decimal = Field(default=Decimal("10.00"), ge=0)
    water_fee: Decimal = Field(default=Decimal("7.00"), ge=0)


class ManualEnergyUpdate(BaseModel):
    energy_amount: Decimal = Field(ge=0)
    energy_due_date: date | None = None


class ExtraExpenseCreate(BaseModel):
    description: str = Field(min_length=2, max_length=200)
    amount: Decimal = Field(gt=0)


class ExtraExpenseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cycle_id: int
    description: str
    amount: Decimal
    created_at: datetime


class ChargeResponse(BaseModel):
    id: int
    cycle_id: int
    resident_id: int
    resident_name: str
    resident_phone: str
    resident_active: bool
    charge_type: str
    base_share_amount: Decimal
    extra_fees_amount: Decimal
    total_amount: Decimal
    due_date: date
    status: str
    paid_at: datetime | None
    paid_via: str | None
    notes: str | None
    updated_at: datetime


class ChargeStatusUpdate(BaseModel):
    status: Literal["pendente", "em_analise", "divergente", "pago"]
    note: str | None = Field(default=None, max_length=400)


class CycleSummaryResponse(BaseModel):
    id: int
    billing_month: str
    reference_month: str
    condo_amount: Decimal
    internet_amount: Decimal
    iptu_amount: Decimal
    rent_amount: Decimal
    water_bill_amount: Decimal
    bank_fee_amount: Decimal
    extra_expenses_total: Decimal
    extra_expenses: list[ExtraExpenseResponse]
    base_total: Decimal
    apartment_fund_fee: Decimal
    water_fee: Decimal
    day5_base_share: Decimal | None
    day5_total_per_resident: Decimal | None
    energy_amount: Decimal | None
    energy_source: str
    energy_due_date: date | None
    energy_manual_override: bool
    energy_per_resident: Decimal | None
    active_residents_count: int
    pix_display_key: str
    pix_display_recipient: str
    stats: dict[str, int | str]
    charges: list[ChargeResponse]
    latest_enel_log: EnelSyncLogResponse | None = None


class PixReceiptResponse(BaseModel):
    id: int
    cycle_id: int | None
    resident_id: int | None
    resident_name: str | None
    suggested_resident_id: int | None
    suggested_resident_name: str | None
    charge_id: int | None
    evolution_message_id: str | None
    sender_phone: str
    media_type: str
    is_valid_pix: bool
    extracted_amount: Decimal | None
    extracted_payer_name: str | None
    extracted_recipient: str | None
    extracted_recipient_doc: str | None
    extracted_key: str | None
    extracted_institution: str | None
    extracted_account: str | None
    transaction_e2e_id: str | None
    validation_status: str
    divergence_reasons: list[str]
    raw_text_preview: str
    reviewed_by: str | None
    reviewed_at: datetime | None
    created_at: datetime


class PixReceiptReviewRequest(BaseModel):
    approve: bool
    resident_id: int | None = None
    charge_id: int | None = None
    note: str | None = Field(default=None, max_length=400)


class NotificationLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cycle_id: int | None
    charge_id: int | None
    resident_id: int | None
    notification_type: str
    target_jid: str
    sent_date: date
    message_preview: str
    status: str
    error_detail: str | None
    created_at: datetime


class EnelSyncLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cycle_id: int | None
    status: str
    amount_found: Decimal | None
    due_date_found: date | None
    reason: str
    diagnostic_path: str | None
    created_at: datetime


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: int
    action: str
    actor: str
    before_json: str | None
    after_json: str | None
    note: str | None
    created_at: datetime


CycleSummaryResponse.model_rebuild()
