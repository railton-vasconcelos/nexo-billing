"""Imports the rent boleto into the cycle and announces it on WhatsApp."""

from __future__ import annotations

import json
import logging
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import AuditLog, BillingCycle, ExtraExpense, NotificationLog, Resident
from backend.domain.billing import quantize_money
from backend.domain.phone import br_phone_variants, normalize_br_phone
from backend.integrations.enel_email import unlock_and_extract_enel_pdf
from backend.integrations.evolution_client import EvolutionClient, resolve_group_target
from backend.integrations.rent_boleto import RentBoleto, parse_rent_boleto
from backend.services.audit_service import record_audit
from backend.services.bill_service import save_bill
from backend.services.cycle_service import get_or_create_cycle, sync_cycle_charges, today_in_tz
from backend.services.notification_service import _already_sent, _fmt_brl, build_group_summary_text
from config.settings import Settings

logger = logging.getLogger(__name__)

# Lançamentos do boleto sem campo próprio viram "compras extras"; o prefixo permite trocá-los ao reimportar.
BOLETO_PREFIX = "Boleto · "


def _apply_to_cycle(db: Session, cycle: BillingCycle, boleto: RentBoleto, actor: str) -> None:
    rent = iptu = water = bank_fee = Decimal("0")
    extras: list[tuple[str, Decimal]] = []
    for item in boleto.items:
        low = item.description.lower()
        if "aluguel" in low or item.amount < 0:
            rent += item.amount  # descontos abatem do aluguel
        elif "iptu" in low:
            iptu += item.amount
        elif "água" in low or "agua" in low:
            water += item.amount
        elif "cobran" in low or "bancári" in low or "bancari" in low:
            bank_fee += item.amount
        else:
            extras.append((item.description, item.amount))

    before = {
        "rent_amount": str(cycle.rent_amount),
        "iptu_amount": str(cycle.iptu_amount),
        "water_bill_amount": str(cycle.water_bill_amount),
        "bank_fee_amount": str(cycle.bank_fee_amount),
    }
    cycle.rent_amount = quantize_money(max(rent, Decimal("0")))
    cycle.iptu_amount = quantize_money(iptu)
    cycle.water_bill_amount = quantize_money(water)
    cycle.bank_fee_amount = quantize_money(bank_fee)
    for old in db.scalars(
        select(ExtraExpense).where(
            ExtraExpense.cycle_id == cycle.id, ExtraExpense.description.startswith(BOLETO_PREFIX)
        )
    ):
        db.delete(old)
    for desc, amount in extras:
        db.add(ExtraExpense(cycle_id=cycle.id, description=f"{BOLETO_PREFIX}{desc}", amount=amount))
    db.flush()
    record_audit(
        db,
        entity_type="billing_cycle",
        entity_id=cycle.id,
        action="import_rent_boleto",
        actor=actor,
        before=before,
        after={
            "boleto": boleto.number,
            "total": str(boleto.total),
            "rent_amount": str(cycle.rent_amount),
            "iptu_amount": str(cycle.iptu_amount),
            "water_bill_amount": str(cycle.water_bill_amount),
            "bank_fee_amount": str(cycle.bank_fee_amount),
            "extras": {d: str(a) for d, a in extras},
        },
    )
    sync_cycle_charges(db, cycle)
    db.commit()
    db.refresh(cycle)


def _already_imported(db: Session, cycle: BillingCycle, boleto: RentBoleto) -> bool:
    logs = db.scalars(
        select(AuditLog).where(
            AuditLog.entity_type == "billing_cycle",
            AuditLog.entity_id == cycle.id,
            AuditLog.action == "import_rent_boleto",
        )
    )
    return any(json.loads(log.after_json or "{}").get("boleto") == boleto.number for log in logs)


def _log(db, settings, cycle, kind, target, text, result, dedup_key) -> None:
    db.add(
        NotificationLog(
            cycle_id=cycle.id,
            notification_type=kind,
            target_jid=target,
            sent_date=today_in_tz(settings),
            dedup_key=dedup_key if result.ok else None,
            message_preview=text[:500],
            status="sent" if result.ok else "failed",
            error_detail=result.error,
        )
    )
    db.commit()


def _send_to_group(db, settings, cycle, boleto, pdf_bytes, filename, client) -> str:
    target = resolve_group_target(settings, client)
    if not target:
        return "grupo não configurado ou não encontrado"
    active = len(db.scalars(select(Resident.id).where(Resident.active.is_(True))).all())
    if not active:
        return "nenhum morador ativo"
    dedup = f"rent_boleto_group:{cycle.id}:{boleto.number}"
    if _already_sent(db, dedup):
        return "já enviado no grupo"
    db.refresh(cycle, ["extra_expenses"])
    caption = (
        f"🏠 *Chegou o boleto do aluguel* (venc. {boleto.due_date.strftime('%d/%m/%Y')}, "
        f"{_fmt_brl(boleto.total)})\n\n" + build_group_summary_text(cycle, active, settings)
    )
    result = client.send_document(target=target, file_bytes=pdf_bytes, filename=filename, caption=caption)
    _log(db, settings, cycle, "rent_boleto_group", target, caption, result, dedup)
    return "enviado no grupo" if result.ok else f"falha no grupo ({result.error})"


def _send_to_payer(db, settings, cycle, boleto, client) -> str:
    phone = normalize_br_phone(settings.rent_payer_phone)
    if not phone:
        return "quem paga não configurado"
    code = boleto.payment_code
    if not code:
        return "boleto sem Pix nem código de barras"
    dedup = f"rent_boleto_payer:{cycle.id}:{boleto.number}"
    if _already_sent(db, dedup):
        return "código já enviado"
    wanted = br_phone_variants(phone)
    payer = next(
        (r for r in db.scalars(select(Resident)) if wanted & br_phone_variants(r.phone)), None
    )
    kind = "Pix copia e cola" if boleto.pix_code else "código de barras"
    text = "\n".join([
        f"Oi{f', *{payer.display_name}*' if payer else ''}! 🏠",
        "",
        f"Chegou o boleto do aluguel do {settings.unit_name}:",
        f"• Valor: *{_fmt_brl(boleto.total)}*",
        f"• Vencimento: *{boleto.due_date.strftime('%d/%m/%Y')}*",
        "",
        f"👇 A próxima mensagem é o *{kind}* pra pagar.",
    ])
    result = client.send_text(phone, text)
    if result.ok:
        # Mensagem separada: no WhatsApp só dá pra copiar o balão inteiro.
        result = client.send_text(phone, code)
    _log(db, settings, cycle, "rent_boleto_payer", phone, f"{text}\n{code}", result, dedup)
    return f"{kind} enviado" if result.ok else f"falha ao enviar o código ({result.error})"


def _persist_pdf(settings: Settings, boleto: RentBoleto, pdf_bytes: bytes) -> str | None:
    try:
        folder = Path(settings.enel_invoices_dir).parent / "boletos"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"boleto_{boleto.billing_month}_{boleto.number}.pdf"
        path.write_bytes(pdf_bytes)
        return str(path)
    except OSError:
        logger.warning("Não foi possível guardar o PDF do boleto.", exc_info=True)
        return None


def import_rent_boleto(
    db: Session,
    *,
    settings: Settings,
    pdf_bytes: bytes,
    filename: str = "boleto_aluguel.pdf",
    notify: bool = True,
    evolution: EvolutionClient | None = None,
    actor: str = "admin",
    reapply: bool = True,
) -> dict[str, object]:
    try:
        text, _, _ = unlock_and_extract_enel_pdf(pdf_bytes)
        boleto = parse_rent_boleto(text)
    except Exception as exc:
        return {"status": "error", "reason": f"Boleto não lido: {exc}"}

    cycle = get_or_create_cycle(db, settings, boleto.billing_month)
    # A busca diária não pode desfazer ajustes feitos no painel; envio que falhou é tentado de novo.
    if reapply or not _already_imported(db, cycle, boleto):
        _apply_to_cycle(db, cycle, boleto, actor)
    save_bill(
        db,
        cycle_id=cycle.id,
        kind="rent",
        amount=boleto.total,
        due_date=boleto.due_date,
        code=boleto.payment_code,
        pdf_path=_persist_pdf(settings, boleto, pdf_bytes),
    )
    db.commit()

    parts = [f"Boleto {boleto.number} lançado em {boleto.billing_month} ({_fmt_brl(boleto.total)})"]
    if notify:
        client = evolution or EvolutionClient(settings)
        parts.append(_send_to_group(db, settings, cycle, boleto, pdf_bytes, filename, client))
        parts.append(_send_to_payer(db, settings, cycle, boleto, client))
    return {
        "status": "success",
        "billing_month": boleto.billing_month,
        "total": f"{boleto.total:.2f}",
        "reason": "; ".join(parts) + ".",
    }
