"""Billing cycle configuration, dynamic summary, Enel Ceará hybrid trigger, and WhatsApp dispatch endpoints."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from backend.api.deps import AdminUser, AppSettings, DbSession
from backend.db.base import utcnow
from backend.db.models import Bill, BillingCycle, Charge, EnelSyncLog, ExtraExpense, Resident
from backend.domain.billing import (
    calculate_day5_charge,
    calculate_energy_charge,
    current_billing_month,
    quantize_money,
)
from backend.integrations.imob_site import fetch_latest_boleto
from backend.schemas import (
    BillPaidUpdate,
    BillResponse,
    ChargeResponse,
    CycleBaseUpdate,
    CycleSummaryResponse,
    EnelSyncLogResponse,
    ExtraExpenseCreate,
    ExtraExpenseResponse,
    ManualEnergyUpdate,
)
from backend.services.audit_service import record_audit
from backend.services.bill_service import get_bill
from backend.services.cycle_service import (
    add_extra_expense,
    delete_extra_expense,
    get_or_create_cycle,
    import_enel_pdf,
    run_enel_sync,
    set_manual_energy,
    sync_cycle_charges,
    today_in_tz,
    update_cycle_base_values,
)
from backend.services.notification_service import (
    send_daily_private_reminders,
    send_monthly_group_summary,
)
from backend.services.rent_boleto_service import import_rent_boleto

router = APIRouter(prefix="/api/cycles", tags=["cycles"])


def _build_cycle_summary(
    db: DbSession, cycle: BillingCycle, settings: AppSettings
) -> CycleSummaryResponse:
    active_count = len(
        db.scalars(select(Resident.id).where(Resident.active.is_(True))).all()
    )
    charges = list(
        db.scalars(
            select(Charge)
            .options(joinedload(Charge.resident))
            .where(Charge.cycle_id == cycle.id)
            .order_by(Charge.charge_type.asc(), Charge.id.asc())
        )
    )
    charges.sort(key=lambda c: (0 if c.charge_type == "dia_5" else 1, c.resident.name.lower()))

    extras = list(
        db.scalars(
            select(ExtraExpense)
            .where(ExtraExpense.cycle_id == cycle.id)
            .order_by(ExtraExpense.created_at.asc(), ExtraExpense.id.asc())
        )
    )
    extra_expenses_total = sum((e.amount for e in extras), Decimal("0.00"))
    base_total = quantize_money(
        cycle.condo_amount
        + cycle.internet_amount
        + cycle.iptu_amount
        + cycle.rent_amount
        + cycle.water_bill_amount
        + cycle.bank_fee_amount
        + extra_expenses_total
    )

    day5_base_share = None
    day5_total = None
    energy_per_resident = None

    due_day = settings.base_due_day

    if active_count > 0:
        d5 = calculate_day5_charge(
            condo_amount=cycle.condo_amount,
            internet_amount=cycle.internet_amount,
            iptu_amount=cycle.iptu_amount,
            rent_amount=cycle.rent_amount,
            water_bill_amount=cycle.water_bill_amount,
            bank_fee_amount=cycle.bank_fee_amount,
            active_residents=active_count,
            billing_month=cycle.billing_month,
            apartment_fund_fee=cycle.apartment_fund_fee,
            water_fee=cycle.water_fee,
            extra_expenses_total=extra_expenses_total,
            due_day=due_day,
        )
        day5_base_share = d5.base_share_per_resident
        day5_total = d5.total_per_resident

        if cycle.energy_amount is not None:
            en = calculate_energy_charge(
                energy_total=cycle.energy_amount,
                active_residents=active_count,
                billing_month=cycle.billing_month,
                due_date=cycle.energy_due_date,
            )
            energy_per_resident = en.total_per_resident

    total_expected = sum((c.total_amount for c in charges), Decimal("0.00"))
    total_paid = sum((c.total_amount for c in charges if c.status == "pago"), Decimal("0.00"))
    day5_charges = [c for c in charges if c.charge_type == "dia_5"]
    energy_charges = [c for c in charges if c.charge_type == "energia_dia_10"]

    latest_enel = db.scalar(
        select(EnelSyncLog)
        .where(EnelSyncLog.cycle_id == cycle.id)
        .order_by(EnelSyncLog.created_at.desc())
    )

    bills = [
        BillResponse(
            kind=b.kind,
            amount=b.amount,
            due_date=b.due_date,
            code=b.code,
            has_pdf=bool(b.pdf_path and Path(b.pdf_path).is_file()),
            paid_at=b.paid_at,
        )
        for b in db.scalars(select(Bill).where(Bill.cycle_id == cycle.id).order_by(Bill.kind.desc()))
    ]

    return CycleSummaryResponse(
        bills=bills,
        id=cycle.id,
        billing_month=cycle.billing_month,
        reference_month=cycle.reference_month,
        condo_amount=cycle.condo_amount,
        internet_amount=cycle.internet_amount,
        iptu_amount=cycle.iptu_amount,
        rent_amount=cycle.rent_amount,
        water_bill_amount=cycle.water_bill_amount,
        bank_fee_amount=cycle.bank_fee_amount,
        extra_expenses_total=quantize_money(extra_expenses_total),
        extra_expenses=[ExtraExpenseResponse.model_validate(e) for e in extras],
        base_total=base_total,
        apartment_fund_fee=cycle.apartment_fund_fee,
        water_fee=cycle.water_fee,
        day5_base_share=day5_base_share,
        day5_total_per_resident=day5_total,
        energy_amount=cycle.energy_amount,
        energy_source=cycle.energy_source,
        energy_due_date=cycle.energy_due_date,
        energy_manual_override=cycle.energy_manual_override,
        energy_per_resident=energy_per_resident,
        active_residents_count=active_count,
        pix_display_key=settings.pix_display_key,
        pix_display_recipient=settings.pix_display_recipient,
        stats={
            "total_expected": f"{quantize_money(total_expected):.2f}",
            "total_paid": f"{quantize_money(total_paid):.2f}",
            "total_pending": f"{quantize_money(total_expected - total_paid):.2f}",
            "day5_paid_count": sum(1 for c in day5_charges if c.status == "pago"),
            "day5_total_count": len(day5_charges),
            "energy_paid_count": sum(1 for c in energy_charges if c.status == "pago"),
            "energy_total_count": len(energy_charges),
            "attention_count": sum(1 for c in charges if c.status in ("em_analise", "divergente")),
        },
        charges=[
            ChargeResponse(
                id=c.id,
                cycle_id=c.cycle_id,
                resident_id=c.resident_id,
                resident_name=c.resident.name,
                resident_phone=c.resident.phone,
                resident_active=c.resident.active,
                charge_type=c.charge_type,
                base_share_amount=c.base_share_amount,
                extra_fees_amount=c.extra_fees_amount,
                total_amount=c.total_amount,
                due_date=c.due_date,
                status=c.status,
                paid_at=c.paid_at,
                paid_via=c.paid_via,
                notes=c.notes,
                updated_at=c.updated_at,
            )
            for c in charges
        ],
        latest_enel_log=EnelSyncLogResponse.model_validate(latest_enel) if latest_enel else None,
    )


@router.get("", response_model=list[str])
def list_cycles(db: DbSession, settings: AppSettings, _admin: AdminUser):
    current = current_billing_month(today_in_tz(settings))
    get_or_create_cycle(db, settings, current)
    months = list(
        db.scalars(select(BillingCycle.billing_month).order_by(BillingCycle.billing_month.desc()))
    )
    return months


@router.get("/current", response_model=CycleSummaryResponse)
def get_current_cycle(db: DbSession, settings: AppSettings, _admin: AdminUser):
    month = current_billing_month(today_in_tz(settings))
    cycle = get_or_create_cycle(db, settings, month)
    sync_cycle_charges(db, cycle)
    db.commit()
    return _build_cycle_summary(db, cycle, settings)


@router.get("/energy-history")
def energy_history(db: DbSession, _admin: AdminUser):
    rows = db.execute(
        select(BillingCycle.billing_month, BillingCycle.energy_amount)
        .where(BillingCycle.energy_amount.is_not(None))
        .order_by(BillingCycle.billing_month.desc())
        .limit(12)
    ).all()
    return [{"billing_month": month, "amount": f"{amount:.2f}"} for month, amount in reversed(rows)]


@router.get("/{billing_month}", response_model=CycleSummaryResponse)
def get_cycle(billing_month: str, db: DbSession, settings: AppSettings, _admin: AdminUser):
    try:
        cycle = get_or_create_cycle(db, settings, billing_month)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sync_cycle_charges(db, cycle)
    db.commit()
    return _build_cycle_summary(db, cycle, settings)


@router.put("/{billing_month}/base", response_model=CycleSummaryResponse)
def update_base(
    billing_month: str,
    payload: CycleBaseUpdate,
    db: DbSession,
    settings: AppSettings,
    admin: AdminUser,
):
    try:
        cycle = get_or_create_cycle(db, settings, billing_month)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cycle = update_cycle_base_values(
        db,
        cycle=cycle,
        condo_amount=payload.condo_amount,
        internet_amount=payload.internet_amount,
        iptu_amount=payload.iptu_amount,
        rent_amount=payload.rent_amount,
        water_bill_amount=payload.water_bill_amount,
        bank_fee_amount=payload.bank_fee_amount,
        apartment_fund_fee=payload.apartment_fund_fee,
        water_fee=payload.water_fee,
        actor=admin,
    )
    return _build_cycle_summary(db, cycle, settings)


@router.put("/{billing_month}/energy", response_model=CycleSummaryResponse)
def update_manual_energy(
    billing_month: str,
    payload: ManualEnergyUpdate,
    db: DbSession,
    settings: AppSettings,
    admin: AdminUser,
):
    try:
        cycle = get_or_create_cycle(db, settings, billing_month)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cycle = set_manual_energy(
        db,
        cycle=cycle,
        energy_amount=payload.energy_amount,
        energy_due_date=payload.energy_due_date,
        actor=admin,
    )
    return _build_cycle_summary(db, cycle, settings)


@router.post("/{billing_month}/extras", response_model=CycleSummaryResponse)
def create_cycle_extra_expense(
    billing_month: str,
    payload: ExtraExpenseCreate,
    db: DbSession,
    settings: AppSettings,
    admin: AdminUser,
):
    try:
        cycle = get_or_create_cycle(db, settings, billing_month)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    cycle = add_extra_expense(
        db,
        cycle=cycle,
        description=payload.description,
        amount=payload.amount,
        actor=admin,
    )
    return _build_cycle_summary(db, cycle, settings)


@router.delete("/{billing_month}/extras/{expense_id}", response_model=CycleSummaryResponse)
def remove_cycle_extra_expense(
    billing_month: str,
    expense_id: int,
    db: DbSession,
    settings: AppSettings,
    admin: AdminUser,
):
    try:
        cycle = get_or_create_cycle(db, settings, billing_month)
        cycle = delete_extra_expense(
            db,
            cycle=cycle,
            expense_id=expense_id,
            actor=admin,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _build_cycle_summary(db, cycle, settings)


@router.post("/{billing_month}/enel-sync", response_model=EnelSyncLogResponse)
def trigger_enel_sync(
    billing_month: str,
    db: DbSession,
    settings: AppSettings,
    admin: AdminUser,
    force: bool = Query(default=False),
):
    try:
        log_entry, _ = run_enel_sync(
            db,
            settings=settings,
            billing_month=billing_month,
            force=force,
            actor=admin,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return EnelSyncLogResponse.model_validate(log_entry)


@router.post("/{billing_month}/energy-pdf", response_model=EnelSyncLogResponse)
async def upload_enel_pdf(
    billing_month: str,
    db: DbSession,
    settings: AppSettings,
    admin: AdminUser,
    file: Annotated[UploadFile, File(...)],
    send_to_group: Annotated[bool, Form()] = True,
):
    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Arquivo PDF vazio.")
    try:
        log_entry, _ = import_enel_pdf(
            db,
            settings=settings,
            billing_month=billing_month,
            pdf_bytes=pdf_bytes,
            filename=file.filename or f"fatura_enel_{billing_month}.pdf",
            send_to_group=send_to_group,
            enforce_uc=False,
            actor=admin,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return EnelSyncLogResponse.model_validate(log_entry)


@router.post("/rent-boleto")
async def upload_rent_boleto(
    db: DbSession,
    settings: AppSettings,
    admin: AdminUser,
    file: Annotated[UploadFile, File(...)],
    notify: Annotated[bool, Form()] = True,
):
    if not settings.rent_boleto_enabled:
        raise HTTPException(status_code=400, detail="Esta unidade não usa boleto da imobiliária.")
    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Arquivo PDF vazio.")
    outcome = import_rent_boleto(
        db,
        settings=settings,
        pdf_bytes=pdf_bytes,
        filename=file.filename or "boleto_aluguel.pdf",
        notify=notify,
        actor=admin,
    )
    if outcome["status"] != "success":
        raise HTTPException(status_code=400, detail=str(outcome["reason"]))
    return outcome


@router.post("/rent-boleto/fetch")
def fetch_rent_boleto(db: DbSession, settings: AppSettings, admin: AdminUser, notify: bool = Query(default=True)):
    """Mesma busca do robô diário, disparada pelo painel."""
    if not settings.rent_boleto_enabled:
        raise HTTPException(status_code=400, detail="Esta unidade não usa boleto da imobiliária.")
    if not (settings.rent_site_cpf and settings.rent_site_password):
        raise HTTPException(status_code=400, detail="Login da imobiliária não configurado no servidor.")
    try:
        pdf_bytes, filename = fetch_latest_boleto(settings)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Não consegui pegar o boleto na imobiliária: {exc}") from exc
    outcome = import_rent_boleto(
        db, settings=settings, pdf_bytes=pdf_bytes, filename=filename, notify=notify, actor=admin, reapply=False
    )
    if outcome["status"] != "success":
        raise HTTPException(status_code=400, detail=str(outcome["reason"]))
    return outcome


def _existing_bill(db: DbSession, billing_month: str, kind: str) -> Bill:
    cycle = db.scalar(select(BillingCycle).where(BillingCycle.billing_month == billing_month))
    bill = get_bill(db, cycle.id, kind) if cycle else None
    if bill is None:
        raise HTTPException(status_code=404, detail="Conta não encontrada neste mês.")
    return bill


@router.patch("/{billing_month}/bills/{kind}")
def set_bill_paid(
    billing_month: str, kind: str, payload: BillPaidUpdate, db: DbSession, admin: AdminUser
):
    bill = _existing_bill(db, billing_month, kind)
    bill.paid_at = utcnow() if payload.paid else None
    record_audit(
        db, entity_type="bill", entity_id=bill.id, action="bill_paid" if payload.paid else "bill_unpaid", actor=admin
    )
    db.commit()
    return {"ok": True}


@router.get("/{billing_month}/bills/{kind}/pdf")
def download_bill_pdf(billing_month: str, kind: str, db: DbSession, _admin: AdminUser):
    bill = _existing_bill(db, billing_month, kind)
    if not (bill.pdf_path and Path(bill.pdf_path).is_file()):
        raise HTTPException(status_code=404, detail="PDF não encontrado.")
    return FileResponse(bill.pdf_path, media_type="application/pdf", filename=f"{kind}_{billing_month}.pdf")


@router.post("/{billing_month}/send-summary")
def trigger_group_summary(
    billing_month: str,
    db: DbSession,
    settings: AppSettings,
    _admin: AdminUser,
    force: bool = Query(default=True),
):
    year, month = [int(p) for p in billing_month.split("-")]
    from datetime import date

    return send_monthly_group_summary(
        db,
        settings=settings,
        today=date(year, month, 1),
        force=force,
    )


@router.post("/current/send-reminders")
def trigger_private_reminders(db: DbSession, settings: AppSettings, _admin: AdminUser):
    return send_daily_private_reminders(db, settings=settings, force=True)
