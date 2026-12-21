"""Idempotent WhatsApp automation service via Evolution API."""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from backend.db.models import BillingCycle, Charge, NotificationLog, Resident
from backend.domain.billing import calculate_day5_charge, calculate_energy_charge, quantize_money
from backend.domain.phone import normalize_br_phone
from backend.domain.pix_brcode import build_pix_copy_paste
from backend.domain.schedule_rules import (
    should_send_group_summary,
    should_send_private_reminder,
)
from backend.integrations.evolution_client import EvolutionClient, resolve_group_target
from backend.services.cycle_service import get_or_create_cycle, today_in_tz
from config.settings import Settings

logger = logging.getLogger(__name__)


def _group_missing_reason(settings: Settings) -> str:
    name = settings.evolution_group_name.strip()
    if name:
        return f"Grupo \"{name}\" não encontrado no WhatsApp."
    return "EVOLUTION_GROUP_JID não configurado no .env."


def _fmt_brl(value: Decimal) -> str:
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def build_group_summary_text(cycle: BillingCycle, active_count: int, settings: Settings) -> str:
    extras = list(cycle.extra_expenses or [])
    extra_total = sum((e.amount for e in extras), Decimal("0.00"))
    day5 = calculate_day5_charge(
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
        extra_expenses_total=extra_total,
        due_day=settings.base_due_day,
    )

    lines = [
        f"📋 *Resumo de Contas {settings.unit_name} — Competência {cycle.billing_month}* (ref. {cycle.reference_month})",
        "",
        f"👥 *Moradores ativos:* {active_count}",
        f"🏠 *Contas base (vencimento dia {day5.due_date.day:02d}):*",
        f"• Aluguel: {_fmt_brl(cycle.rent_amount)}",
        *([f"• Condomínio: {_fmt_brl(cycle.condo_amount)}"] if cycle.condo_amount else []),
        f"• Internet: {_fmt_brl(cycle.internet_amount)}",
        *([f"• IPTU: {_fmt_brl(cycle.iptu_amount)}"] if cycle.iptu_amount else []),
        *([f"• Taxa de água: {_fmt_brl(cycle.water_bill_amount)}"] if cycle.water_bill_amount else []),
        *([f"• Taxa bancária: {_fmt_brl(cycle.bank_fee_amount)}"] if cycle.bank_fee_amount else []),
    ]
    for exp in extras:
        lines.append(f"• {exp.description}: {_fmt_brl(exp.amount)}")
    lines.extend([
        f"• Total base: {_fmt_brl(day5.base_total)} ÷ {active_count} = {_fmt_brl(day5.base_share_per_resident)}",
        *([f"• + Fundo do AP: {_fmt_brl(day5.apartment_fund_fee)}"] if day5.apartment_fund_fee else []),
        *([f"• + Cota de água: {_fmt_brl(day5.water_fee)}"] if day5.water_fee else []),
        f"💰 *Total até dia {day5.due_date.day:02d} ({day5.due_date.strftime('%d/%m')}): {_fmt_brl(day5.total_per_resident)} por morador*",
        "",
    ])

    if cycle.energy_amount is not None:
        energy = calculate_energy_charge(
            energy_total=cycle.energy_amount,
            active_residents=active_count,
            billing_month=cycle.billing_month,
            due_date=cycle.energy_due_date,
        )
        lines.append(
            f"⚡ *Energia Enel (venc. {energy.due_date.strftime('%d/%m')}):* {_fmt_brl(energy.energy_total)} ÷ {active_count} = *{_fmt_brl(energy.total_per_resident)} por morador*"
        )
    else:
        lines.append("⚡ *Energia Enel (venc. até dia 10):* aguardando fechamento da fatura.")

    if settings.pix_utilities_key:
        boleto = quantize_money((day5.base_total - cycle.internet_amount) / active_count)
        utilities = quantize_money(cycle.internet_amount / active_count)
        label = "internet"
        if cycle.energy_amount is not None:
            utilities += energy.total_per_resident
            label = "internet + energia"
        lines.extend([
            "",
            "🔑 *Cada um faz 2 Pix:*",
            f"• {_fmt_brl(boleto)} (boleto do aluguel): `{settings.pix_display_key}`",
            f"• {_fmt_brl(utilities)} ({label}): `{settings.pix_utilities_key}`",
        ])
    elif settings.pix_display_key or settings.pix_display_recipient:
        lines.append("")
        lines.append("🔑 *Dados para Pix:*")
        if settings.pix_display_key:
            lines.append(f"• Chave: `{settings.pix_display_key}`")
        if settings.pix_display_recipient:
            lines.append(f"• Destinatário: {settings.pix_display_recipient}")

    if settings.collection_enabled:
        lines.append("")
        lines.append("📩 *Importante:* após pagar, envie o comprovante Pix *no privado* para dar baixa automática (OK).")
    return "\n".join(lines)


def build_private_reminder_text(
    resident: Resident, charge: Charge, cycle: BillingCycle, settings: Settings
) -> str:
    label = (
        f"Parcela do dia {charge.due_date.day:02d} (ref. {cycle.reference_month})"
        if charge.charge_type == "dia_5"
        else f"Energia Enel (dia 10 — {cycle.billing_month})"
    )
    lines = [
        f"Olá, *{resident.display_name}*! 👋",
        "",
        f"Lembrete da sua *{label}* do {settings.unit_name}:",
        f"• Valor: *{_fmt_brl(charge.total_amount)}*",
        f"• Vencimento: *{charge.due_date.strftime('%d/%m/%Y')}*",
    ]
    if charge.status == "divergente":
        lines.append("• Obs.: o último comprovante enviado teve divergência e não pôde ser baixado automaticamente.")
    if settings.pix_display_key:
        lines.append(f"• Chave Pix: `{settings.pix_display_key}`")
    if settings.pix_display_recipient:
        lines.append(f"• Recebedor: {settings.pix_display_recipient}")
    if settings.pix_display_key:
        lines.append("")
        lines.append("👇 A próxima mensagem é o *Pix copia e cola*, já com o valor.")
    lines.append("")
    lines.append("Assim que fizer o Pix, manda o comprovante *aqui no privado* que a baixa cai automaticamente e os lembretes param na hora.")
    lines.append("")
    lines.append("✅ Se já tiver pago, é só mandar o comprovante que a baixa é automática.")
    return "\n".join(lines)


def _already_sent(db: Session, dedup_key: str) -> bool:
    existing = db.scalar(
        select(NotificationLog.id).where(
            NotificationLog.dedup_key == dedup_key,
            NotificationLog.status == "sent",
        )
    )
    return existing is not None


def send_monthly_group_summary(
    db: Session,
    *,
    settings: Settings,
    today: date | None = None,
    evolution: EvolutionClient | None = None,
    force: bool = False,
) -> dict[str, object]:
    """Send monthly group summary on the 1st of the month (strictly idempotent per day)."""
    effective_today = today or today_in_tz(settings)
    if not force and not should_send_group_summary(effective_today):
        return {"status": "skipped", "reason": "Fora do dia 1º do mês."}

    cycle = get_or_create_cycle(db, settings, f"{effective_today.year:04d}-{effective_today.month:02d}")
    active_count = db.scalars(
        select(Resident).where(Resident.active_in_clause(cycle.billing_month))
    ).all()
    if not active_count:
        return {"status": "skipped", "reason": "Nenhum morador ativo cadastrado."}

    # Aluguel zerado = boleto ainda não lançado; não cobrar valor incompleto.
    if not cycle.rent_amount:
        return {"status": "skipped", "reason": "Aluguel ainda não lançado nesta competência."}

    dedup_key = f"group_summary:{cycle.id}:{effective_today.isoformat()}"
    if not force and _already_sent(db, dedup_key):
        return {"status": "skipped", "reason": "Resumo do grupo já enviado hoje."}

    client = evolution or EvolutionClient(settings)
    target = resolve_group_target(settings, client)
    if not target:
        return {"status": "failed", "reason": _group_missing_reason(settings)}

    text = build_group_summary_text(cycle, len(active_count), settings)
    result = client.send_text(target, text)

    log = NotificationLog(
        cycle_id=cycle.id,
        notification_type="group_summary",
        target_jid=target,
        sent_date=effective_today,
        dedup_key=dedup_key if (result.ok and not _already_sent(db, dedup_key)) else None,
        message_preview=text[:500],
        status="sent" if result.ok else "failed",
        error_detail=result.error,
    )
    db.add(log)
    db.commit()
    return {"status": log.status, "cycle": cycle.billing_month, "error": result.error}


def send_daily_private_reminders(
    db: Session,
    *,
    settings: Settings,
    today: date | None = None,
    evolution: EvolutionClient | None = None,
    force: bool = False,
) -> dict[str, int]:
    """Send private reminders ONLY to pending/divergent charges inside active windows.

    The scheduled job sends at most 1x/day; `force` (manual button) resends even if already sent today.
    """
    if not settings.collection_enabled:
        return {"sent": 0, "skipped": 0, "failed": 0}

    effective_today = today or today_in_tz(settings)
    billing_month = f"{effective_today.year:04d}-{effective_today.month:02d}"
    cycle = get_or_create_cycle(db, settings, billing_month)

    charges = list(
        db.scalars(
            select(Charge)
            .options(joinedload(Charge.resident))
            .where(Charge.cycle_id == cycle.id)
            .order_by(Charge.due_date.asc(), Charge.id.asc())
        )
    )

    client = evolution or EvolutionClient(settings)
    counts = {"sent": 0, "skipped": 0, "failed": 0}

    for charge in charges:
        # Re-read fresh state right before dispatch to guarantee immediate stop after OK
        db.refresh(charge)
        resident = charge.resident
        if charge.charge_type == "dia_5" and not cycle.rent_amount:
            counts["skipped"] += 1
            continue
        if not resident or not resident.is_active_in(cycle.billing_month):
            counts["skipped"] += 1
            continue

        dedup_key = f"reminder:{charge.id}:{effective_today.isoformat()}"
        already_sent = _already_sent(db, dedup_key)

        should_send = should_send_private_reminder(
            charge_status=charge.status,
            charge_type=charge.charge_type,
            due_date=charge.due_date,
            today=effective_today,
            already_sent_today=already_sent and not force,
            continue_after_due=settings.continue_reminders_after_due,
            max_days_overdue=settings.reminder_max_days_overdue,
            notify_on_em_analise=settings.notify_on_em_analise,
        )
        if not should_send:
            counts["skipped"] += 1
            continue

        target_phone = normalize_br_phone(resident.phone)
        text = build_private_reminder_text(resident, charge, cycle, settings)
        result = client.send_text(target_phone, text)
        if result.ok and settings.pix_display_key:
            # Mensagem separada: no WhatsApp só dá pra copiar o balão inteiro.
            code = build_pix_copy_paste(
                key=settings.pix_display_key,
                recipient=settings.pix_display_recipient,
                amount=charge.total_amount,
            )
            code_result = client.send_text(target_phone, code)
            if not code_result.ok:
                logger.warning("Falha ao enviar Pix copia e cola: %s", code_result.error)

        notif_type = (
            "reminder_dia_5" if charge.charge_type == "dia_5" else "reminder_energia_dia_10"
        )
        log = NotificationLog(
            cycle_id=cycle.id,
            charge_id=charge.id,
            resident_id=resident.id,
            notification_type=notif_type,
            target_jid=target_phone,
            sent_date=effective_today,
            dedup_key=dedup_key if result.ok and not already_sent else None,
            message_preview=text[:500],
            status="sent" if result.ok else "failed",
            error_detail=result.error,
        )
        db.add(log)
        db.commit()

        if result.ok:
            counts["sent"] += 1
        else:
            counts["failed"] += 1

    return counts


def notify_admin(
    db: Session,
    *,
    settings: Settings,
    text: str,
    dedup_key: str | None = None,
    cycle_id: int | None = None,
    charge_id: int | None = None,
    resident_id: int | None = None,
    today: date | None = None,
    evolution: EvolutionClient | None = None,
) -> bool:
    """Send an operational alert to the configured admin WhatsApp number safely."""
    admin_phone = normalize_br_phone(settings.evolution_admin_phone)
    if not admin_phone:
        return False

    effective_today = today or today_in_tz(settings)
    if dedup_key and _already_sent(db, dedup_key):
        return False

    try:
        client = evolution or EvolutionClient(settings)
        result = client.send_text(admin_phone, text)
        log = NotificationLog(
            cycle_id=cycle_id,
            charge_id=charge_id,
            resident_id=resident_id,
            notification_type="admin_alert",
            target_jid=admin_phone,
            sent_date=effective_today,
            dedup_key=dedup_key if result.ok else None,
            message_preview=text[:500],
            status="sent" if result.ok else "failed",
            error_detail=result.error,
        )
        db.add(log)
        db.commit()
        return result.ok
    except Exception:
        logger.exception("Falha isolada ao enviar alerta WhatsApp para o admin.")
        db.rollback()
        return False
