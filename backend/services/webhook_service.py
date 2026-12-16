"""Isolated Evolution API webhook processor for private Pix receipts (100% local extraction)."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.base import utcnow
from backend.db.models import Charge, PixReceipt, Resident
from backend.domain.billing import quantize_money
from backend.domain.phone import br_phone_variants, is_group_jid, is_lid_jid, normalize_br_phone
from backend.domain.pix_validator import (
    ExpectedPixDestination,
    PixReceiptData,
    match_resident_by_payer_name,
    normalize_text,
    validate_pix_receipt,
)
from backend.integrations.enel_email import (
    looks_like_enel_invoice_pdf,
    unlock_and_extract_enel_pdf,
)
from backend.integrations.evolution_client import EvolutionClient
from backend.integrations.pix_extractor import LocalPixExtractor
from backend.services.audit_service import record_audit
from backend.services.cycle_service import get_or_create_cycle, import_enel_pdf, today_in_tz
from backend.services.notification_service import notify_admin
from config.settings import Settings

logger = logging.getLogger(__name__)

TEXT_PIX_HINT_KEYWORDS = (
    "pix",
    "comprovante",
    "transferencia",
    "recebedor",
    "r$",
    "endtoend",
    "chave",
    "pagamento",
    "agendado",
    "valor",
)


def _build_expected_destination(settings: Settings) -> ExpectedPixDestination:
    return ExpectedPixDestination(
        recipient_names=settings.expected_recipient_names_list,
        recipient_document=settings.pix_expected_recipient_document.strip() or None,
        keys=settings.expected_keys_list,
        institutions=settings.expected_institutions_list,
        account_hints=settings.expected_account_hints_list,
        tolerated_institutions=settings.tolerated_institutions_list,
        amount_tolerance=settings.pix_amount_tolerance,
        underpay_tolerance=settings.pix_underpay_tolerance,
        allow_overpay=settings.pix_allow_overpay,
    )


def _extract_message_entries(payload: dict[str, Any]) -> list[dict[str, Any]]:
    data = payload.get("data")
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        if "messages" in data and isinstance(data["messages"], list):
            return [item for item in data["messages"] if isinstance(item, dict)]
        return [data]
    if "key" in payload and "message" in payload:
        return [payload]
    return []


def _extract_sender_identifiers(entry: dict[str, Any]) -> tuple[str, str, str | None]:
    """Return (remote_jid, normalized_phone, lid_if_present) for private chats."""
    key = entry.get("key") or {}
    remote_jid = str(key.get("remoteJid") or "")
    remote_jid_alt = str(key.get("remoteJidAlt") or entry.get("senderPn") or "")

    lid = remote_jid if is_lid_jid(remote_jid) else None
    phone_source = remote_jid_alt if (lid and remote_jid_alt) else remote_jid
    if is_lid_jid(phone_source):
        phone_source = str(entry.get("sender") or "")
    phone = normalize_br_phone(phone_source)
    return remote_jid, phone, lid


def _find_resident_by_whatsapp(
    db: Session, *, phone: str, lid: str | None
) -> Resident | None:
    residents = list(db.scalars(select(Resident).where(Resident.active.is_(True))))
    if lid:
        for res in residents:
            if res.whatsapp_lid and res.whatsapp_lid.strip().lower() == lid.strip().lower():
                return res

    incoming_variants = br_phone_variants(phone)
    if not incoming_variants:
        return None

    for res in residents:
        if incoming_variants & br_phone_variants(res.phone):
            return res
    return None


def _select_target_charge(
    pending_charges: list[Charge], extracted_amount: Decimal | None
) -> Charge | None:
    if not pending_charges:
        return None
    if len(pending_charges) == 1:
        return pending_charges[0]

    ordered = sorted(pending_charges, key=lambda c: (c.due_date, 0 if c.charge_type == "dia_5" else 1))
    if extracted_amount is not None:
        ext_q = quantize_money(extracted_amount)
        exact = [c for c in ordered if quantize_money(c.total_amount) == ext_q]
        if exact:
            return exact[0]
    return ordered[0]


def _detect_media_and_extract(
    *,
    entry: dict[str, Any],
    evolution: EvolutionClient,
    extractor: LocalPixExtractor,
) -> tuple[str, bytes | None, PixReceiptData | None, str | None]:
    """Detect message content type (image, pdf, text) and extract PixReceiptData locally.

    Returns (media_type, raw_bytes, receipt_data, ignore_reason).
    """
    msg = entry.get("message") or {}
    # Unwrap ephemeral / viewOnce wrappers if present
    if "ephemeralMessage" in msg and isinstance(msg["ephemeralMessage"], dict):
        msg = msg["ephemeralMessage"].get("message") or msg
    if "documentWithCaptionMessage" in msg and isinstance(msg["documentWithCaptionMessage"], dict):
        msg = msg["documentWithCaptionMessage"].get("message") or msg

    if "imageMessage" in msg and isinstance(msg["imageMessage"], dict):
        img_bytes = evolution.download_media_bytes(entry)
        caption = str(msg["imageMessage"].get("caption") or "").strip()
        if not img_bytes:
            return "image", None, PixReceiptData(is_pix=False, raw_text=caption, extraction_confidence=0.0), None
        extracted = extractor.extract_image(img_bytes)
        if caption and caption not in extracted.raw_text:
            combined = f"{extracted.raw_text}\n{caption}".strip()
            extracted = extractor.extract_text(combined)
        return "image", img_bytes, extracted, None

    if "documentMessage" in msg and isinstance(msg["documentMessage"], dict):
        doc_info = msg["documentMessage"]
        mimetype = str(doc_info.get("mimetype") or "").lower()
        filename = str(doc_info.get("fileName") or "").lower()
        if "pdf" in mimetype or filename.endswith(".pdf"):
            pdf_bytes = evolution.download_media_bytes(entry)
            if not pdf_bytes:
                return "pdf", None, PixReceiptData(is_pix=False, raw_text="", extraction_confidence=0.0), None
            return "pdf", pdf_bytes, extractor.extract_pdf(pdf_bytes), None
        return "other", None, None, f"Documento não-PDF ignorado ({mimetype or filename})."

    text = (
        msg.get("conversation")
        or (msg.get("extendedTextMessage") or {}).get("text")
        or ""
    )
    text = str(text).strip()
    if not text:
        return "other", None, None, "Mensagem sem texto, imagem ou PDF."

    if "br.gov.bcb.pix" in text.lower():
        return "text", None, None, "Código Pix copia e cola não é comprovante."

    norm = normalize_text(text)
    if not any(kw in norm for kw in TEXT_PIX_HINT_KEYWORDS):
        return "text", None, None, "Mensagem de texto comum sem indícios de comprovante Pix."

    return "text", text.encode("utf-8"), extractor.extract_text(text), None


def process_evolution_webhook(
    db: Session,
    *,
    settings: Settings,
    payload: dict[str, Any],
    evolution: EvolutionClient | None = None,
    extractor: LocalPixExtractor | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Process an Evolution API webhook payload with strict isolation and zero false positives."""
    try:
        event_name = str(payload.get("event") or "").lower().replace("_", ".")
        if event_name and event_name not in ("messages.upsert", "message.upsert"):
            return {"status": "ignored", "reason": f"Evento '{event_name}' não aplicável."}

        entries = _extract_message_entries(payload)
        if not entries:
            return {"status": "ignored", "reason": "Nenhuma mensagem no payload."}

        client = evolution or EvolutionClient(settings)
        local_extractor = extractor or LocalPixExtractor()
        effective_today = today or today_in_tz(settings)
        results: list[dict[str, Any]] = []

        for entry in entries:
            res = _process_single_entry(
                db=db,
                settings=settings,
                entry=entry,
                evolution=client,
                extractor=local_extractor,
                today=effective_today,
            )
            # Só tipo e resultado: nada de conteúdo nem telefone no log.
            logger.info(
                "[webhook] tipos=%s fromMe=%s -> %s %s",
                sorted((entry.get("message") or {}).keys()),
                (entry.get("key") or {}).get("fromMe"),
                res.get("status"),
                res.get("reason") or "",
            )
            results.append(res)

        return {"status": "processed", "results": results}
    except Exception as exc:
        logger.exception("Erro isolado no processamento de webhook Evolution API.")
        db.rollback()
        return {"status": "error_isolated", "reason": str(exc)}


def _process_single_entry(
    *,
    db: Session,
    settings: Settings,
    entry: dict[str, Any],
    evolution: EvolutionClient,
    extractor: LocalPixExtractor,
    today: date,
) -> dict[str, Any]:
    key = entry.get("key") or {}
    if key.get("fromMe"):
        return {"status": "ignored", "reason": "Mensagem enviada pelo próprio bot."}

    remote_jid, sender_phone, sender_lid = _extract_sender_identifiers(entry)

    # Regra definida pelo usuário: aceitar comprovantes APENAS no chat privado
    if is_group_jid(remote_jid):
        return {"status": "ignored", "reason": "Mensagem de grupo ignorada (comprovantes aceitos apenas no privado)."}

    message_id = str(key.get("id") or "").strip() or None
    if message_id:
        existing = db.scalar(
            select(PixReceipt).where(PixReceipt.evolution_message_id == message_id)
        )
        if existing is not None:
            return {
                "status": "duplicate_message",
                "receipt_id": existing.id,
                "validation_status": existing.validation_status,
            }

    media_type, raw_bytes, receipt_data, ignore_reason = _detect_media_and_extract(
        entry=entry,
        evolution=evolution,
        extractor=extractor,
    )
    if ignore_reason or receipt_data is None:
        return {"status": "ignored", "reason": ignore_reason or "Tipo de mensagem ignorado."}

    # Caso especial: Admin encaminha PDF da fatura Enel Ceará no privado -> desbloqueia, lança e envia no grupo
    if (
        media_type == "pdf"
        and raw_bytes
        and settings.evolution_admin_phone
        and (br_phone_variants(sender_phone) & br_phone_variants(settings.evolution_admin_phone))
    ):
        try:
            enel_text, _, _ = unlock_and_extract_enel_pdf(
                raw_bytes, password=settings.enel_pdf_password
            )
            if looks_like_enel_invoice_pdf(enel_text):
                doc_name = str(
                    ((entry.get("message") or {}).get("documentMessage") or {}).get("fileName")
                    or f"fatura_enel_{today.year:04d}-{today.month:02d}.pdf"
                )
                billing_month = f"{today.year:04d}-{today.month:02d}"
                log_entry, _ = import_enel_pdf(
                    db,
                    settings=settings,
                    billing_month=billing_month,
                    pdf_bytes=raw_bytes,
                    filename=doc_name,
                    send_to_group=settings.enel_send_pdf_to_group,
                    enforce_uc=False,
                    evolution=evolution,
                    actor="admin_whatsapp_pdf",
                )
                evolution.send_text(
                    sender_phone,
                    f"⚡ Fatura Enel processada via WhatsApp: {log_entry.reason}",
                )
                return {
                    "status": "enel_pdf_imported",
                    "enel_status": log_entry.status,
                    "reason": log_entry.reason,
                }
        except Exception:
            logger.debug("PDF enviado pelo admin não era fatura Enel ou senha não bateu; seguindo como Pix.")

    file_sha256 = hashlib.sha256(raw_bytes).hexdigest() if raw_bytes else None
    billing_month = f"{today.year:04d}-{today.month:02d}"
    cycle = get_or_create_cycle(db, settings, billing_month)

    resident = _find_resident_by_whatsapp(db, phone=sender_phone, lid=sender_lid)
    suggested_resident_id: int | None = None

    if resident is None:
        # Fallback seguro: sugere morador pelo nome do pagador, mas NUNCA dá OK automático
        all_active = list(db.scalars(select(Resident).where(Resident.active.is_(True))))
        suggested_resident_id = match_resident_by_payer_name(
            receipt_data.payer_name,
            [(r.id, r.name, r.pix_payer_aliases) for r in all_active],
        )
        reasons = [
            f"Remetente WhatsApp ({sender_phone or remote_jid}) não corresponde a nenhum morador ativo cadastrado."
        ]
        if suggested_resident_id:
            reasons.append("Sugestão automática encontrada pelo nome do pagador — aguarda conferência manual.")

        receipt = _persist_receipt(
            db,
            cycle_id=cycle.id,
            resident_id=None,
            suggested_resident_id=suggested_resident_id,
            charge_id=None,
            message_id=message_id,
            sender_jid=remote_jid,
            sender_phone=sender_phone,
            media_type=media_type,
            file_sha256=file_sha256,
            receipt_data=receipt_data,
            validation_status="em_analise",
            reasons=reasons,
        )
        db.commit()
        notify_admin(
            db,
            settings=settings,
            cycle_id=cycle.id,
            today=today,
            evolution=evolution,
            text=(
                f"⚠️ *Comprovante Pix em análise (remetente desconhecido)*\n"
                f"• WhatsApp: {sender_phone or remote_jid}\n"
                f"• Valor lido: {receipt_data.amount or 'não identificado'}\n"
                f"• Pagador lido: {receipt_data.payer_name or 'não identificado'}\n"
                f"Verifique no painel web para vincular e aprovar manualmente."
            ),
        )
        return {"status": "em_analise", "receipt_id": receipt.id, "reasons": reasons}

    # Anti-replay: impede reaproveitar o mesmo comprovante/E2EID já aprovado
    duplicate_proof_reason = _check_duplicate_approved_proof(
        db, e2e_id=receipt_data.transaction_id, file_sha256=file_sha256
    )
    if duplicate_proof_reason:
        receipt = _persist_receipt(
            db,
            cycle_id=cycle.id,
            resident_id=resident.id,
            suggested_resident_id=None,
            charge_id=None,
            message_id=message_id,
            sender_jid=remote_jid,
            sender_phone=sender_phone,
            media_type=media_type,
            file_sha256=file_sha256,
            receipt_data=receipt_data,
            validation_status="divergente",
            reasons=[duplicate_proof_reason],
        )
        db.commit()
        notify_admin(
            db,
            settings=settings,
            cycle_id=cycle.id,
            resident_id=resident.id,
            today=today,
            evolution=evolution,
            text=f"⚠️ *Comprovante Pix duplicado* enviado por *{resident.display_name}*. {duplicate_proof_reason}",
        )
        return {"status": "divergente", "receipt_id": receipt.id, "reasons": [duplicate_proof_reason]}

    pending_charges = list(
        db.scalars(
            select(Charge)
            .where(
                Charge.cycle_id == cycle.id,
                Charge.resident_id == resident.id,
                Charge.status != "pago",
            )
            .order_by(Charge.due_date.asc())
        )
    )
    target_charge = _select_target_charge(pending_charges, receipt_data.amount)

    if target_charge is None:
        reasons = [f"Morador {resident.name} não possui parcelas pendentes em {cycle.billing_month}."]
        receipt = _persist_receipt(
            db,
            cycle_id=cycle.id,
            resident_id=resident.id,
            suggested_resident_id=None,
            charge_id=None,
            message_id=message_id,
            sender_jid=remote_jid,
            sender_phone=sender_phone,
            media_type=media_type,
            file_sha256=file_sha256,
            receipt_data=receipt_data,
            validation_status="em_analise",
            reasons=reasons,
        )
        db.commit()
        return {"status": "em_analise", "receipt_id": receipt.id, "reasons": reasons}

    expected_dest = _build_expected_destination(settings)
    validation = validate_pix_receipt(
        receipt=receipt_data,
        expected_dest=expected_dest,
        expected_amount=target_charge.total_amount,
    )

    receipt = _persist_receipt(
        db,
        cycle_id=cycle.id,
        resident_id=resident.id,
        suggested_resident_id=None,
        charge_id=target_charge.id,
        message_id=message_id,
        sender_jid=remote_jid,
        sender_phone=sender_phone,
        media_type=media_type,
        file_sha256=file_sha256,
        receipt_data=receipt_data,
        validation_status=validation.status,
        reasons=validation.reasons,
    )

    if validation.status == "approved":
        before = {"status": target_charge.status}
        target_charge.status = "pago"
        target_charge.paid_at = utcnow()
        target_charge.paid_via = "pix_auto"
        target_charge.notes = (
            f"Baixa automática via Pix (receipt #{receipt.id}"
            + (f", pagador: {receipt_data.payer_name}" if receipt_data.payer_name else "")
            + ")."
        )
        if validation.wrong_account:
            target_charge.notes += " Pago na conta errada."
        record_audit(
            db,
            entity_type="charge",
            entity_id=target_charge.id,
            action="pix_auto_ok",
            actor="webhook_pix",
            before=before,
            after={
                "status": "pago",
                "receipt_id": receipt.id,
                "amount": str(receipt_data.amount),
                "recipient": receipt_data.recipient_name,
            },
        )
        db.commit()

        if settings.pix_send_confirmation_message or validation.wrong_account:
            label = "parcela do dia 05" if target_charge.charge_type == "dia_5" else "energia (dia 10)"
            message = f"✅ Comprovante validado, *{resident.display_name}*! Sua *{label}* (R$ {target_charge.total_amount:.2f}) já foi marcada como *OK (pago)*."
            if validation.wrong_account:
                right = (settings.expected_institutions_list or ["do apartamento"])[0]
                message += (
                    f"\n\n⚠️ Tá ok, mas esse Pix foi pra conta errada. Na próxima manda na conta certa, "
                    f"a do *{right}*, tá? 😉"
                )
            evolution.send_text(sender_phone or resident.phone, message)
    else:
        before = {"status": target_charge.status}
        # NEVER mark as pago when divergent or under analysis!
        target_charge.status = validation.status
        target_charge.notes = "; ".join(validation.reasons)
        record_audit(
            db,
            entity_type="charge",
            entity_id=target_charge.id,
            action=f"pix_{validation.status}",
            actor="webhook_pix",
            before=before,
            after={"status": target_charge.status, "receipt_id": receipt.id},
            note="; ".join(validation.reasons),
        )
        db.commit()

        reasons_bullet = "\n".join(f"• {r}" for r in validation.reasons)
        notify_admin(
            db,
            settings=settings,
            cycle_id=cycle.id,
            charge_id=target_charge.id,
            resident_id=resident.id,
            today=today,
            evolution=evolution,
            text=(
                f"⚠️ *Comprovante Pix ({validation.status}) — {resident.display_name}*\n"
                f"Parcela: {target_charge.charge_type} (esperado R$ {target_charge.total_amount:.2f})\n"
                f"Valor lido: {f'R$ {receipt_data.amount:.2f}' if receipt_data.amount is not None else 'não lido'}\n"
                f"Recebedor lido: {receipt_data.recipient_name or 'não lido'}\n"
                f"Motivo(s):\n{reasons_bullet}\n"
                f"Confira no painel web antes de dar baixa."
            ),
        )

    return {
        "status": validation.status,
        "receipt_id": receipt.id,
        "resident_id": resident.id,
        "charge_id": target_charge.id,
        "reasons": validation.reasons,
    }


def _check_duplicate_approved_proof(
    db: Session, *, e2e_id: str | None, file_sha256: str | None
) -> str | None:
    if e2e_id:
        existing_e2e = db.scalar(
            select(PixReceipt).where(
                PixReceipt.transaction_e2e_id == e2e_id,
                PixReceipt.validation_status == "approved",
            )
        )
        if existing_e2e is not None:
            return f"ID da transação Pix ({e2e_id}) já foi utilizado no comprovante #{existing_e2e.id}."
    if file_sha256:
        existing_hash = db.scalar(
            select(PixReceipt).where(
                PixReceipt.file_sha256 == file_sha256,
                PixReceipt.validation_status == "approved",
            )
        )
        if existing_hash is not None:
            return f"Arquivo de comprovante idêntico já foi aprovado anteriormente (#{existing_hash.id})."
    return None


def _persist_receipt(
    db: Session,
    *,
    cycle_id: int | None,
    resident_id: int | None,
    suggested_resident_id: int | None,
    charge_id: int | None,
    message_id: str | None,
    sender_jid: str,
    sender_phone: str,
    media_type: str,
    file_sha256: str | None,
    receipt_data: PixReceiptData,
    validation_status: str,
    reasons: list[str],
) -> PixReceipt:
    extracted_dict = {
        "is_pix": receipt_data.is_pix,
        "is_scheduled_or_incomplete": receipt_data.is_scheduled_or_incomplete,
        "amount": str(receipt_data.amount) if receipt_data.amount is not None else None,
        "recipient_name": receipt_data.recipient_name,
        "recipient_document": receipt_data.recipient_document,
        "recipient_key": receipt_data.recipient_key,
        "recipient_institution": receipt_data.recipient_institution,
        "recipient_account": receipt_data.recipient_account,
        "payer_name": receipt_data.payer_name,
        "transaction_id": receipt_data.transaction_id,
        "confidence": receipt_data.extraction_confidence,
    }
    receipt = PixReceipt(
        cycle_id=cycle_id,
        resident_id=resident_id,
        suggested_resident_id=suggested_resident_id,
        charge_id=charge_id,
        evolution_message_id=message_id,
        sender_jid=sender_jid,
        sender_phone=sender_phone,
        media_type=media_type,
        file_sha256=file_sha256,
        raw_text=receipt_data.raw_text[:8000],
        extracted_json=json.dumps(extracted_dict, ensure_ascii=False),
        is_valid_pix=receipt_data.is_pix,
        extracted_amount=receipt_data.amount,
        extracted_payer_name=receipt_data.payer_name,
        extracted_recipient=receipt_data.recipient_name,
        extracted_recipient_doc=receipt_data.recipient_document,
        extracted_key=receipt_data.recipient_key,
        extracted_institution=receipt_data.recipient_institution,
        extracted_account=receipt_data.recipient_account,
        transaction_e2e_id=receipt_data.transaction_id,
        validation_status=validation_status,
        divergence_reasons=json.dumps(reasons, ensure_ascii=False),
    )
    db.add(receipt)
    db.flush()
    return receipt
