"""Integration tests for Evolution API webhook: private-only, local PDF/text Pix validation, divergence, replay, fault isolation."""

from __future__ import annotations

import base64
import io
from datetime import date

from reportlab.pdfgen import canvas
from sqlalchemy import select

from backend.db.models import AuditLog, Charge, PixReceipt, Resident
from backend.services.cycle_service import get_or_create_cycle, set_manual_energy
from backend.services.webhook_service import process_evolution_webhook


def _make_pdf_bytes(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 780
    for line in lines:
        c.drawString(50, y, line)
        y -= 20
    c.save()
    return buf.getvalue()


def _seed_residents_and_cycle(db_session, test_settings):
    residents = []
    for i in range(1, 9):
        r = Resident(
            name=f"Morador {i}",
            phone=f"558599999000{i}",
            pix_payer_aliases=f"Mae do Morador {i}",
            active=True,
        )
        db_session.add(r)
        residents.append(r)
    db_session.commit()
    cycle = get_or_create_cycle(db_session, test_settings, "2026-12")
    return residents, cycle


def test_webhook_rejects_invalid_secret(api_client):
    res = api_client.post(
        "/api/webhooks/evolution",
        json={"event": "messages.upsert", "data": {}},
        headers={"X-Webhook-Secret": "wrong-secret"},
    )
    assert res.status_code == 401


def test_private_valid_text_pix_auto_marks_ok_even_with_third_party_payer_and_9th_digit_variant(
    db_session, test_settings, fake_evolution
):
    residents, cycle = _seed_residents_and_cycle(db_session, test_settings)
    resident = residents[0]

    # Note: WhatsApp sends 12-digit variant (without the 9th digit) and payer is resident's mother
    payload = {
        "event": "messages.upsert",
        "data": {
            "key": {
                "id": "MSG-VALID-001",
                "fromMe": False,
                "remoteJid": "558599990001@s.whatsapp.net",
            },
            "message": {
                "conversation": (
                    "Comprovante de transferência Pix\n"
                    "Valor: R$ 292,98\n"
                    "ID da transação: E1823612020261204100000000000001\n"
                    "Destino\n"
                    "Nome: Railton Santiago\n"
                    "Instituição: Nubank\n"
                    "Chave Pix: railton@ap132.com\n"
                    "Origem\n"
                    "Nome: Mae do Morador 1\n"
                    "Instituição: Caixa Economica\n"
                )
            },
        },
    }

    res = process_evolution_webhook(
        db_session,
        settings=test_settings,
        payload=payload,
        evolution=fake_evolution,
        today=date(2026, 12, 4),
    )
    assert res["status"] == "processed"
    assert res["results"][0]["status"] == "approved"

    charge = db_session.scalar(
        select(Charge).where(
            Charge.cycle_id == cycle.id,
            Charge.resident_id == resident.id,
            Charge.charge_type == "dia_5",
        )
    )
    assert charge.status == "pago"
    assert charge.paid_via == "pix_auto"

    audit = db_session.scalar(
        select(AuditLog).where(
            AuditLog.entity_type == "charge",
            AuditLog.entity_id == charge.id,
            AuditLog.action == "pix_auto_ok",
        )
    )
    assert audit is not None
    # Confirmation message sent to resident
    assert len(fake_evolution.sent_messages) == 1
    assert "OK (pago)" in fake_evolution.sent_messages[0][1]


def test_private_valid_pdf_pix_extracts_locally_and_approves_energy_charge(
    db_session, test_settings, fake_evolution
):
    residents, cycle = _seed_residents_and_cycle(db_session, test_settings)
    set_manual_energy(db_session, cycle=cycle, energy_amount=400, actor="admin")  # 50.00 each
    resident = residents[1]

    pdf_bytes = _make_pdf_bytes(
        [
            "Comprovante de transferencia Pix",
            "Valor: R$ 50,00",
            "ID da transacao: E1823612020261209111111111111112",
            "Destino",
            "Nome: Railton Santiago",
            "Instituicao: Banco Inter",
            "Chave Pix: railton@ap132.com",
            "Origem",
            "Nome: Morador 2",
        ]
    )
    b64_pdf = base64.b64encode(pdf_bytes).decode("ascii")

    payload = {
        "event": "messages.upsert",
        "data": {
            "key": {
                "id": "MSG-PDF-002",
                "fromMe": False,
                "remoteJid": f"{resident.phone}@s.whatsapp.net",
            },
            "message": {
                "base64": b64_pdf,
                "documentMessage": {
                    "mimetype": "application/pdf",
                    "fileName": "comprovante_energia.pdf",
                },
            },
        },
    }

    res = process_evolution_webhook(
        db_session,
        settings=test_settings,
        payload=payload,
        evolution=fake_evolution,
        today=date(2026, 12, 9),
    )
    assert res["results"][0]["status"] == "approved"

    energy_charge = db_session.scalar(
        select(Charge).where(
            Charge.cycle_id == cycle.id,
            Charge.resident_id == resident.id,
            Charge.charge_type == "energia_dia_10",
        )
    )
    day5_charge = db_session.scalar(
        select(Charge).where(
            Charge.cycle_id == cycle.id,
            Charge.resident_id == resident.id,
            Charge.charge_type == "dia_5",
        )
    )
    # Matched exact energy charge (50.00) and left day_5 pending!
    assert energy_charge.status == "pago"
    assert day5_charge.status == "pendente"


def test_group_message_is_ignored_private_only(db_session, test_settings, fake_evolution):
    _seed_residents_and_cycle(db_session, test_settings)
    payload = {
        "event": "messages.upsert",
        "data": {
            "key": {
                "id": "MSG-GROUP-001",
                "fromMe": False,
                "remoteJid": "120363999999999@g.us",
                "participant": "5585999990001@s.whatsapp.net",
            },
            "message": {"conversation": "Comprovante Pix R$ 292,98"},
        },
    }
    res = process_evolution_webhook(
        db_session,
        settings=test_settings,
        payload=payload,
        evolution=fake_evolution,
        today=date(2026, 12, 4),
    )
    assert res["results"][0]["status"] == "ignored"
    assert db_session.scalars(select(PixReceipt)).all() == []


def test_divergent_amount_and_wrong_recipient_never_mark_ok_and_notify_admin(
    db_session, test_settings, fake_evolution
):
    residents, cycle = _seed_residents_and_cycle(db_session, test_settings)
    resident = residents[2]

    payload = {
        "event": "messages.upsert",
        "data": {
            "key": {
                "id": "MSG-BAD-003",
                "fromMe": False,
                "remoteJid": f"{resident.phone}@s.whatsapp.net",
            },
            "message": {
                "conversation": (
                    "Comprovante Pix\n"
                    "Valor: R$ 200,00\n"
                    "Destino\n"
                    "Nome: Pessoa Errada\n"
                    "Instituição: Banco Bradesco\n"
                )
            },
        },
    }
    res = process_evolution_webhook(
        db_session,
        settings=test_settings,
        payload=payload,
        evolution=fake_evolution,
        today=date(2026, 12, 4),
    )
    assert res["results"][0]["status"] == "divergente"

    charge = db_session.scalar(
        select(Charge).where(
            Charge.cycle_id == cycle.id,
            Charge.resident_id == resident.id,
            Charge.charge_type == "dia_5",
        )
    )
    assert charge.status == "divergente"
    assert charge.paid_at is None
    # Admin alert sent
    assert any(target == "5585999990000" for target, _ in fake_evolution.sent_messages)


def test_unknown_sender_suggests_resident_by_alias_without_auto_ok(
    db_session, test_settings, fake_evolution
):
    residents, _ = _seed_residents_and_cycle(db_session, test_settings)
    payload = {
        "event": "messages.upsert",
        "data": {
            "key": {
                "id": "MSG-UNKNOWN-004",
                "fromMe": False,
                "remoteJid": "5585988887777@s.whatsapp.net",
            },
            "message": {
                "conversation": (
                    "Comprovante Pix\n"
                    "Valor: R$ 292,98\n"
                    "Destino\n"
                    "Nome: Railton Santiago\n"
                    "Instituição: Nubank\n"
                    "Origem\n"
                    "Nome: Mae do Morador 4\n"
                )
            },
        },
    }
    res = process_evolution_webhook(
        db_session,
        settings=test_settings,
        payload=payload,
        evolution=fake_evolution,
        today=date(2026, 12, 4),
    )
    assert res["results"][0]["status"] == "em_analise"
    receipt = db_session.get(PixReceipt, res["results"][0]["receipt_id"])
    assert receipt.resident_id is None
    assert receipt.suggested_resident_id == residents[3].id


def test_duplicate_e2e_replay_blocked_and_extractor_exception_isolated(
    db_session, test_settings, fake_evolution
):
    residents, _ = _seed_residents_and_cycle(db_session, test_settings)
    base_text = (
        "Comprovante Pix\n"
        "Valor: R$ 292,98\n"
        "ID da transação: E9999999920261204100000000000099\n"
        "Destino\n"
        "Nome: Railton Santiago\n"
        "Instituição: Nubank\n"
        "Chave Pix: railton@ap132.com\n"
    )

    first = process_evolution_webhook(
        db_session,
        settings=test_settings,
        payload={
            "event": "messages.upsert",
            "data": {
                "key": {"id": "MSG-R1", "fromMe": False, "remoteJid": f"{residents[0].phone}@s.whatsapp.net"},
                "message": {"conversation": base_text},
            },
        },
        evolution=fake_evolution,
        today=date(2026, 12, 4),
    )
    assert first["results"][0]["status"] == "approved"

    # Another resident tries to replay the exact same receipt E2EID
    replay = process_evolution_webhook(
        db_session,
        settings=test_settings,
        payload={
            "event": "messages.upsert",
            "data": {
                "key": {"id": "MSG-R2", "fromMe": False, "remoteJid": f"{residents[1].phone}@s.whatsapp.net"},
                "message": {"conversation": base_text},
            },
        },
        evolution=fake_evolution,
        today=date(2026, 12, 4),
    )
    assert replay["results"][0]["status"] == "divergente"

    # Fault isolation: broken extractor must never crash webhook processing
    class BrokenExtractor:
        def extract_text(self, _text):
            raise RuntimeError("OCR crash simulated")

    isolated = process_evolution_webhook(
        db_session,
        settings=test_settings,
        payload={
            "event": "messages.upsert",
            "data": {
                "key": {"id": "MSG-CRASH", "fromMe": False, "remoteJid": f"{residents[2].phone}@s.whatsapp.net"},
                "message": {"conversation": "Comprovante Pix R$ 292,98"},
            },
        },
        evolution=fake_evolution,
        extractor=BrokenExtractor(),  # type: ignore[arg-type]
        today=date(2026, 12, 4),
    )
    assert isolated["status"] == "error_isolated"
