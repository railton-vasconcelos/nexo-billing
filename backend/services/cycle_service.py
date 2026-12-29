"""Billing cycle management, dynamic recalculation, and hybrid Enel Ceará sync."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import BillingCycle, Charge, EnelSyncLog, ExtraExpense, NotificationLog, Resident
from backend.domain.billing import (
    calculate_day5_charge,
    calculate_energy_charge,
    current_billing_month,
    parse_billing_month,
    previous_month,
    quantize_money,
)
from backend.integrations.enel_email import (
    EnelEmailFetcher,
    EnelInvoiceResult,
    process_enel_pdf_bytes,
)
from backend.integrations.evolution_client import EvolutionClient, resolve_group_target
from backend.services.audit_service import record_audit
from backend.services.bill_service import code_from_pdf, save_bill
from config.settings import Settings


def today_in_tz(settings: Settings) -> date:
    return datetime.now(ZoneInfo(settings.app_timezone)).date()


def get_or_create_cycle(
    db: Session,
    settings: Settings,
    billing_month: str | None = None,
) -> BillingCycle:
    month_str = billing_month or current_billing_month(today_in_tz(settings))
    parse_billing_month(month_str)

    cycle = db.scalar(select(BillingCycle).where(BillingCycle.billing_month == month_str))
    if cycle is None:
        cycle = BillingCycle(
            billing_month=month_str,
            reference_month=previous_month(month_str),
            condo_amount=quantize_money(settings.default_condo_amount),
            internet_amount=quantize_money(settings.default_internet_amount),
            # Janeiro não tem IPTU.
            iptu_amount=quantize_money(
                Decimal("0") if month_str.endswith("-01") else settings.default_iptu_amount
            ),
            rent_amount=quantize_money(settings.default_rent_amount),
            water_bill_amount=Decimal("0.00"),
            bank_fee_amount=Decimal("0.00"),
            apartment_fund_fee=quantize_money(settings.default_apartment_fund_fee),
            water_fee=quantize_money(settings.default_water_fee),
            energy_amount=None,
            energy_source="none",
            energy_due_date=None,
            energy_manual_override=False,
            active_residents_snapshot=0,
        )
        db.add(cycle)
        db.flush()
        record_audit(
            db,
            entity_type="billing_cycle",
            entity_id=cycle.id,
            action="create_cycle",
            actor="system",
            after={"billing_month": month_str, "reference_month": cycle.reference_month},
        )
        sync_cycle_charges(db, cycle)
        db.commit()
        db.refresh(cycle)
    return cycle


def sync_cycle_charges(db: Session, cycle: BillingCycle) -> None:
    """Dynamically synchronize charges for active residents without altering paid charges."""
    active_residents = list(
        db.scalars(select(Resident).where(Resident.active.is_(True)).order_by(Resident.name.asc()))
    )
    active_ids = {r.id for r in active_residents}
    due_day = db.info.get("base_due_day", 5)
    count = len(active_residents)
    cycle.active_residents_snapshot = count

    existing_charges = list(db.scalars(select(Charge).where(Charge.cycle_id == cycle.id)))
    by_key: dict[tuple[int, str], Charge] = {
        (c.resident_id, c.charge_type): c for c in existing_charges
    }

    # Remove unpaid charges for residents that are no longer active
    for charge in existing_charges:
        if charge.resident_id not in active_ids and charge.status != "pago":
            db.delete(charge)

    if count == 0:
        db.flush()
        return

    extra_expenses_total = sum(
        (
            e.amount
            for e in db.scalars(select(ExtraExpense).where(ExtraExpense.cycle_id == cycle.id)).all()
        ),
        Decimal("0.00"),
    )

    day5 = calculate_day5_charge(
        condo_amount=cycle.condo_amount,
        internet_amount=cycle.internet_amount,
        iptu_amount=cycle.iptu_amount,
        rent_amount=cycle.rent_amount,
        water_bill_amount=cycle.water_bill_amount,
        bank_fee_amount=cycle.bank_fee_amount,
        active_residents=count,
        billing_month=cycle.billing_month,
        apartment_fund_fee=cycle.apartment_fund_fee,
        water_fee=cycle.water_fee,
        extra_expenses_total=extra_expenses_total,
        due_day=due_day,
    )

    for resident in active_residents:
        charge = by_key.get((resident.id, "dia_5"))
        if charge is None:
            db.add(
                Charge(
                    cycle_id=cycle.id,
                    resident_id=resident.id,
                    charge_type="dia_5",
                    base_share_amount=day5.base_share_per_resident,
                    extra_fees_amount=day5.extra_fees_total,
                    total_amount=day5.total_per_resident,
                    due_date=day5.due_date,
                    status="pendente",
                )
            )
        elif charge.status != "pago":
            charge.base_share_amount = day5.base_share_per_resident
            charge.extra_fees_amount = day5.extra_fees_total
            charge.total_amount = day5.total_per_resident
            charge.due_date = day5.due_date

    if cycle.energy_amount is not None:
        energy = calculate_energy_charge(
            energy_total=cycle.energy_amount,
            active_residents=count,
            billing_month=cycle.billing_month,
            due_date=cycle.energy_due_date,
        )
        for resident in active_residents:
            charge = by_key.get((resident.id, "energia_dia_10"))
            if charge is None:
                db.add(
                    Charge(
                        cycle_id=cycle.id,
                        resident_id=resident.id,
                        charge_type="energia_dia_10",
                        base_share_amount=energy.total_per_resident,
                        extra_fees_amount=Decimal("0.00"),
                        total_amount=energy.total_per_resident,
                        due_date=energy.due_date,
                        status="pendente",
                    )
                )
            elif charge.status != "pago":
                charge.base_share_amount = energy.total_per_resident
                charge.extra_fees_amount = Decimal("0.00")
                charge.total_amount = energy.total_per_resident
                charge.due_date = energy.due_date

    db.flush()


def update_cycle_base_values(
    db: Session,
    *,
    cycle: BillingCycle,
    condo_amount: Decimal,
    internet_amount: Decimal,
    iptu_amount: Decimal,
    rent_amount: Decimal,
    apartment_fund_fee: Decimal,
    water_fee: Decimal,
    water_bill_amount: Decimal = Decimal("0.00"),
    bank_fee_amount: Decimal = Decimal("0.00"),
    actor: str = "admin",
) -> BillingCycle:
    before = {
        "condo_amount": str(cycle.condo_amount),
        "internet_amount": str(cycle.internet_amount),
        "iptu_amount": str(cycle.iptu_amount),
        "rent_amount": str(cycle.rent_amount),
        "water_bill_amount": str(cycle.water_bill_amount),
        "bank_fee_amount": str(cycle.bank_fee_amount),
        "apartment_fund_fee": str(cycle.apartment_fund_fee),
        "water_fee": str(cycle.water_fee),
    }

    cycle.condo_amount = quantize_money(condo_amount)
    cycle.internet_amount = quantize_money(internet_amount)
    cycle.iptu_amount = quantize_money(iptu_amount)
    cycle.rent_amount = quantize_money(rent_amount)
    cycle.water_bill_amount = quantize_money(water_bill_amount)
    cycle.bank_fee_amount = quantize_money(bank_fee_amount)
    cycle.apartment_fund_fee = quantize_money(apartment_fund_fee)
    cycle.water_fee = quantize_money(water_fee)

    after = {
        "condo_amount": str(cycle.condo_amount),
        "internet_amount": str(cycle.internet_amount),
        "iptu_amount": str(cycle.iptu_amount),
        "rent_amount": str(cycle.rent_amount),
        "water_bill_amount": str(cycle.water_bill_amount),
        "bank_fee_amount": str(cycle.bank_fee_amount),
        "apartment_fund_fee": str(cycle.apartment_fund_fee),
        "water_fee": str(cycle.water_fee),
    }

    record_audit(
        db,
        entity_type="billing_cycle",
        entity_id=cycle.id,
        action="update_base_values",
        actor=actor,
        before=before,
        after=after,
    )
    sync_cycle_charges(db, cycle)
    db.commit()
    db.refresh(cycle)
    return cycle


def add_extra_expense(
    db: Session,
    *,
    cycle: BillingCycle,
    description: str,
    amount: Decimal,
    actor: str = "admin",
) -> BillingCycle:
    expense = ExtraExpense(
        cycle_id=cycle.id,
        description=description.strip(),
        amount=quantize_money(amount),
    )
    db.add(expense)
    db.flush()
    record_audit(
        db,
        entity_type="extra_expense",
        entity_id=expense.id,
        action="add_extra_expense",
        actor=actor,
        after={"description": expense.description, "amount": str(expense.amount)},
    )
    sync_cycle_charges(db, cycle)
    db.commit()
    db.refresh(cycle)
    return cycle


def delete_extra_expense(
    db: Session,
    *,
    cycle: BillingCycle,
    expense_id: int,
    actor: str = "admin",
) -> BillingCycle:
    expense = db.scalar(
        select(ExtraExpense).where(ExtraExpense.id == expense_id, ExtraExpense.cycle_id == cycle.id)
    )
    if expense is None:
        raise ValueError("Despesa extra não encontrada nesta competência.")
    before = {"description": expense.description, "amount": str(expense.amount)}
    db.delete(expense)
    record_audit(
        db,
        entity_type="extra_expense",
        entity_id=expense_id,
        action="delete_extra_expense",
        actor=actor,
        before=before,
    )
    sync_cycle_charges(db, cycle)
    db.commit()
    db.refresh(cycle)
    return cycle


def set_manual_energy(
    db: Session,
    *,
    cycle: BillingCycle,
    energy_amount: Decimal,
    energy_due_date: date | None = None,
    actor: str = "admin",
) -> BillingCycle:
    year, month = parse_billing_month(cycle.billing_month)
    before = {
        "energy_amount": str(cycle.energy_amount) if cycle.energy_amount is not None else None,
        "energy_source": cycle.energy_source,
        "energy_due_date": str(cycle.energy_due_date) if cycle.energy_due_date else None,
    }
    cycle.energy_amount = quantize_money(energy_amount)
    cycle.energy_source = "manual"
    cycle.energy_manual_override = True
    cycle.energy_due_date = energy_due_date or date(year, month, 10)

    record_audit(
        db,
        entity_type="billing_cycle",
        entity_id=cycle.id,
        action="set_manual_energy",
        actor=actor,
        before=before,
        after={
            "energy_amount": str(cycle.energy_amount),
            "energy_source": cycle.energy_source,
            "energy_due_date": str(cycle.energy_due_date),
        },
    )
    sync_cycle_charges(db, cycle)
    db.commit()
    db.refresh(cycle)
    return cycle


def _send_enel_pdf_to_group_if_needed(
    db: Session,
    *,
    cycle: BillingCycle,
    settings: Settings,
    pdf_bytes: bytes | None,
    pdf_filename: str | None,
    evolution: EvolutionClient | None = None,
    force_send: bool = False,
) -> tuple[bool, str | None]:
    if not pdf_bytes or not settings.enel_send_pdf_to_group:
        return False, None
    client = evolution or EvolutionClient(settings)
    target_group = resolve_group_target(settings, client)
    if not target_group:
        return False, "Grupo do WhatsApp não configurado ou não encontrado."

    dedup_key = f"enel_pdf_group:{cycle.id}"
    if not force_send:
        already = db.scalar(
            select(NotificationLog.id).where(
                NotificationLog.dedup_key == dedup_key,
                NotificationLog.status == "sent",
            )
        )
        if already is not None:
            return False, None

    active_count = len(db.scalars(select(Resident.id).where(Resident.active.is_(True))).all())
    per_resident_str = ""
    if active_count > 0 and cycle.energy_amount is not None:
        calc = calculate_energy_charge(
            energy_total=cycle.energy_amount,
            active_residents=active_count,
            billing_month=cycle.billing_month,
            due_date=cycle.energy_due_date,
        )
        per_resident_str = (
            f"\n👥 Rateio ({active_count} ativos): *R$ {calc.total_per_resident:.2f} por morador*"
        )

    due_str = cycle.energy_due_date.strftime("%d/%m/%Y") if cycle.energy_due_date else "dia 10"
    caption = (
        f"⚡ *Fatura Enel Ceará — {cycle.billing_month}*\n"
        f"• Valor total: *R$ {cycle.energy_amount:.2f}*\n"
        f"• Vencimento: *{due_str}*{per_resident_str}\n\n"
        f"📄 Segue o PDF da conta em anexo (já desbloqueado)."
    )
    if settings.pix_utilities_key:
        caption += f"\n🔑 Pix da energia: `{settings.pix_utilities_key}`"
    res = client.send_document(
        target=target_group,
        file_bytes=pdf_bytes,
        filename=pdf_filename or f"fatura_enel_{cycle.billing_month}.pdf",
        caption=caption,
    )
    already_has_dedup = db.scalar(
        select(NotificationLog.id).where(NotificationLog.dedup_key == dedup_key)
    )
    db.add(
        NotificationLog(
            cycle_id=cycle.id,
            notification_type="enel_pdf_group",
            target_jid=target_group,
            sent_date=today_in_tz(settings),
            dedup_key=dedup_key if (res.ok and not already_has_dedup) else None,
            message_preview=caption[:500],
            status="sent" if res.ok else "failed",
            error_detail=res.error,
        )
    )
    return res.ok, res.error


def _persist_enel_pdf(settings: Settings, billing_month: str, pdf_bytes: bytes | None) -> str | None:
    if not pdf_bytes:
        return None
    try:
        path = settings.enel_invoices_path / f"enel_{billing_month}.pdf"
        path.write_bytes(pdf_bytes)
        return str(path)
    except Exception:
        return None


def apply_enel_invoice_result(
    db: Session,
    *,
    cycle: BillingCycle,
    settings: Settings,
    result: EnelInvoiceResult,
    source_label: str,
    actor: str,
    force: bool = False,
    send_to_group: bool = True,
    evolution: EvolutionClient | None = None,
) -> tuple[EnelSyncLog, BillingCycle]:
    saved_path = _persist_enel_pdf(settings, cycle.billing_month, result.pdf_bytes)
    log_entry = EnelSyncLog(
        cycle_id=cycle.id,
        status=result.status,
        amount_found=result.amount,
        due_date_found=result.due_date,
        reason=result.reason,
        diagnostic_path=saved_path or result.saved_pdf_path,
    )
    db.add(log_entry)

    if result.status == "success" and result.amount is not None:
        if not cycle.energy_manual_override or force:
            year, month = parse_billing_month(cycle.billing_month)
            before = {
                "energy_amount": str(cycle.energy_amount) if cycle.energy_amount is not None else None,
                "energy_source": cycle.energy_source,
            }
            cycle.energy_amount = quantize_money(result.amount)
            cycle.energy_source = source_label
            cycle.energy_due_date = result.due_date or date(year, month, 10)
            cycle.energy_manual_override = source_label == "manual_pdf"
            sync_cycle_charges(db, cycle)
            save_bill(
                db,
                cycle_id=cycle.id,
                kind="energy",
                amount=cycle.energy_amount,
                due_date=cycle.energy_due_date,
                code=code_from_pdf(result.pdf_bytes, settings.enel_pdf_password) if result.pdf_bytes else None,
                pdf_path=saved_path or result.saved_pdf_path,
            )
            record_audit(
                db,
                entity_type="billing_cycle",
                entity_id=cycle.id,
                action=f"enel_{source_label}",
                actor=actor,
                before=before,
                after={
                    "energy_amount": str(cycle.energy_amount),
                    "energy_source": cycle.energy_source,
                    "energy_due_date": str(cycle.energy_due_date),
                },
            )
            if send_to_group and result.pdf_bytes:
                sent_ok, send_err = _send_enel_pdf_to_group_if_needed(
                    db,
                    cycle=cycle,
                    settings=settings,
                    pdf_bytes=result.pdf_bytes,
                    pdf_filename=result.pdf_filename,
                    evolution=evolution,
                    force_send=force,
                )
                if sent_ok:
                    log_entry.reason = f"{log_entry.reason} PDF enviado no grupo WhatsApp."
                elif send_err:
                    log_entry.reason = f"{log_entry.reason} (Aviso envio PDF grupo: {send_err})"
        else:
            log_entry.reason = (
                f"{result.reason} (Mantido valor manual atual de R$ {cycle.energy_amount:.2f}.)"
            )

    db.commit()
    db.refresh(log_entry)
    db.refresh(cycle)
    return log_entry, cycle


def run_enel_sync(
    db: Session,
    *,
    settings: Settings,
    billing_month: str | None = None,
    fetcher: EnelEmailFetcher | None = None,
    evolution: EvolutionClient | None = None,
    force: bool = False,
    actor: str = "worker_enel",
) -> tuple[EnelSyncLog, BillingCycle]:
    """Fetch Enel Ceará digital invoice via IMAP email safely without blocking manual fallback."""
    cycle = get_or_create_cycle(db, settings, billing_month)
    active_fetcher = fetcher or EnelEmailFetcher(settings)

    try:
        result = active_fetcher.fetch_current_invoice(cycle.billing_month)
    except Exception as exc:
        result = EnelInvoiceResult(
            status="email_error",
            reason=f"Exceção inesperada ao ler e-mail da Enel Ceará: {exc}",
        )

    return apply_enel_invoice_result(
        db,
        cycle=cycle,
        settings=settings,
        result=result,
        source_label="enel_email",
        actor=actor,
        force=force,
        send_to_group=settings.enel_send_pdf_to_group,
        evolution=evolution,
    )


def import_enel_pdf(
    db: Session,
    *,
    settings: Settings,
    billing_month: str,
    pdf_bytes: bytes,
    filename: str = "fatura_enel.pdf",
    send_to_group: bool = True,
    enforce_uc: bool = False,
    evolution: EvolutionClient | None = None,
    actor: str = "admin",
) -> tuple[EnelSyncLog, BillingCycle]:
    """Import an uploaded or forwarded Enel Ceará PDF, unlock it, update charges, and optionally send to group."""
    cycle = get_or_create_cycle(db, settings, billing_month)
    result = process_enel_pdf_bytes(
        pdf_bytes,
        settings=settings,
        filename=filename,
        enforce_uc=enforce_uc,
    )
    return apply_enel_invoice_result(
        db,
        cycle=cycle,
        settings=settings,
        result=result,
        source_label="manual_pdf",
        actor=actor,
        force=True,
        send_to_group=send_to_group,
        evolution=evolution,
    )
