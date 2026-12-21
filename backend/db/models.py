"""SQLAlchemy 2.0 ORM models for Nexo."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    and_,
    or_,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.elements import ColumnElement

from backend.db.base import Base, TimestampMixin, utcnow


class Resident(TimestampMixin, Base):
    __tablename__ = "residents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    nickname: Mapped[str | None] = mapped_column(String(60), nullable=True)
    phone: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    whatsapp_lid: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    pix_payer_aliases: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    # Último mês de cobrança (YYYY-MM, inclusive) de quem está saindo. Quando preenchido,
    # manda sobre `active`: o morador entra nos ciclos até esse mês e sai dos seguintes.
    active_until: Mapped[str | None] = mapped_column(String(7), nullable=True, index=True)

    charges: Mapped[list[Charge]] = relationship("Charge", back_populates="resident")

    @property
    def display_name(self) -> str:
        """Como o morador é chamado nas mensagens."""
        return self.nickname or self.name

    def is_active_in(self, billing_month: str) -> bool:
        """Se o morador entra no rateio da competência `billing_month` (YYYY-MM)."""
        if self.active_until is not None:
            return billing_month <= self.active_until
        return bool(self.active)

    @classmethod
    def active_in_clause(cls, billing_month: str) -> ColumnElement[bool]:
        """Versão SQL de `is_active_in` (YYYY-MM compara bem como texto)."""
        return or_(
            and_(cls.active_until.is_(None), cls.active.is_(True)),
            cls.active_until >= billing_month,
        )


class BillingCycle(TimestampMixin, Base):
    __tablename__ = "billing_cycles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    billing_month: Mapped[str] = mapped_column(String(7), nullable=False, unique=True, index=True)
    reference_month: Mapped[str] = mapped_column(String(7), nullable=False)

    condo_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    internet_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    iptu_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    rent_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    # Conta de água e taxa do boleto, quando vêm na cobrança (APJ): entram na soma antes da divisão.
    water_bill_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    bank_fee_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    apartment_fund_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    water_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    energy_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    energy_source: Mapped[str] = mapped_column(String(24), default="none", nullable=False)
    energy_due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    energy_manual_override: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    active_residents_snapshot: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    charges: Mapped[list[Charge]] = relationship(
        "Charge", back_populates="cycle", cascade="all, delete-orphan"
    )
    enel_logs: Mapped[list[EnelSyncLog]] = relationship(
        "EnelSyncLog", back_populates="cycle", cascade="all, delete-orphan"
    )
    extra_expenses: Mapped[list[ExtraExpense]] = relationship(
        "ExtraExpense", back_populates="cycle", cascade="all, delete-orphan"
    )


class ExtraExpense(Base):
    __tablename__ = "extra_expenses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cycle_id: Mapped[int] = mapped_column(
        ForeignKey("billing_cycles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    cycle: Mapped[BillingCycle] = relationship("BillingCycle", back_populates="extra_expenses")


class Charge(TimestampMixin, Base):
    __tablename__ = "charges"
    __table_args__ = (
        UniqueConstraint("cycle_id", "resident_id", "charge_type", name="uq_charge_cycle_resident_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cycle_id: Mapped[int] = mapped_column(ForeignKey("billing_cycles.id", ondelete="CASCADE"), nullable=False, index=True)
    resident_id: Mapped[int] = mapped_column(ForeignKey("residents.id", ondelete="CASCADE"), nullable=False, index=True)
    charge_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # dia_5 | energia_dia_10

    base_share_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    extra_fees_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0.00"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)

    status: Mapped[str] = mapped_column(String(24), default="pendente", nullable=False, index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_via: Mapped[str | None] = mapped_column(String(32), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    cycle: Mapped[BillingCycle] = relationship("BillingCycle", back_populates="charges")
    resident: Mapped[Resident] = relationship("Resident", back_populates="charges")


class PixReceipt(Base):
    __tablename__ = "pix_receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cycle_id: Mapped[int | None] = mapped_column(ForeignKey("billing_cycles.id", ondelete="SET NULL"), nullable=True, index=True)
    resident_id: Mapped[int | None] = mapped_column(ForeignKey("residents.id", ondelete="SET NULL"), nullable=True, index=True)
    suggested_resident_id: Mapped[int | None] = mapped_column(ForeignKey("residents.id", ondelete="SET NULL"), nullable=True)
    charge_id: Mapped[int | None] = mapped_column(ForeignKey("charges.id", ondelete="SET NULL"), nullable=True, index=True)

    evolution_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True, index=True)
    sender_jid: Mapped[str] = mapped_column(String(128), nullable=False)
    sender_phone: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    media_type: Mapped[str] = mapped_column(String(16), nullable=False)  # image | pdf | text
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    raw_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    extracted_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    is_valid_pix: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    extracted_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    extracted_payer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    extracted_recipient: Mapped[str | None] = mapped_column(String(160), nullable=True)
    extracted_recipient_doc: Mapped[str | None] = mapped_column(String(48), nullable=True)
    extracted_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    extracted_institution: Mapped[str | None] = mapped_column(String(120), nullable=True)
    extracted_account: Mapped[str | None] = mapped_column(String(120), nullable=True)
    transaction_e2e_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)

    validation_status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # approved | em_analise | divergente | ignored
    divergence_reasons: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    resident: Mapped[Resident | None] = relationship("Resident", foreign_keys=[resident_id])
    suggested_resident: Mapped[Resident | None] = relationship("Resident", foreign_keys=[suggested_resident_id])
    charge: Mapped[Charge | None] = relationship("Charge", foreign_keys=[charge_id])


class NotificationLog(Base):
    __tablename__ = "notification_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cycle_id: Mapped[int | None] = mapped_column(ForeignKey("billing_cycles.id", ondelete="SET NULL"), nullable=True, index=True)
    charge_id: Mapped[int | None] = mapped_column(ForeignKey("charges.id", ondelete="SET NULL"), nullable=True, index=True)
    resident_id: Mapped[int | None] = mapped_column(ForeignKey("residents.id", ondelete="SET NULL"), nullable=True, index=True)

    notification_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    target_jid: Mapped[str] = mapped_column(String(128), nullable=False)
    sent_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    dedup_key: Mapped[str | None] = mapped_column(String(160), nullable=True, unique=True, index=True)
    message_preview: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)  # sent | failed | skipped
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class EnelSyncLog(Base):
    __tablename__ = "enel_sync_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cycle_id: Mapped[int | None] = mapped_column(ForeignKey("billing_cycles.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # success | not_found | blocked_captcha | auth_error | scraper_error
    amount_found: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    due_date_found: Mapped[date | None] = mapped_column(Date, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    diagnostic_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    cycle: Mapped[BillingCycle | None] = relationship("BillingCycle", back_populates="enel_logs")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(48), nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    before_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class AdminCredential(Base):
    """Panel login of one unit (always kept in the AP132 database)."""

    __tablename__ = "admin_credentials"

    unit: Mapped[str] = mapped_column(String(16), primary_key=True)
    username: Mapped[str] = mapped_column(String(32), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    # Sobe a cada troca: tokens com versão antiga deixam de valer.
    version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
