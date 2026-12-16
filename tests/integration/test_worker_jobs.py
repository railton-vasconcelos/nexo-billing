"""Integration tests for scheduled jobs: day 1 summary, daily private reminders with idempotency, immediate stop after OK, and Enel fallback."""

from __future__ import annotations

import io
from datetime import date
from decimal import Decimal

from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from sqlalchemy import select

from backend.db.models import Charge, EnelSyncLog, Resident
from backend.integrations.enel_email import EnelInvoiceResult
from backend.services.charge_service import set_charge_status
from backend.services.cycle_service import (
    get_or_create_cycle,
    import_enel_pdf,
    set_manual_energy,
    sync_cycle_charges,
)
from backend.services.notification_service import send_daily_private_reminders
from workers.jobs import (
    job_daily_enel_sync,
    job_daily_private_reminders,
    job_monthly_group_summary,
)


class FakeEnelEmailFetcher:
    def __init__(self, result: EnelInvoiceResult) -> None:
        self._result = result

    def fetch_current_invoice(self, _billing_month: str) -> EnelInvoiceResult:
        return self._result


def _make_encrypted_enel_pdf(lines: list[str], password: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 780
    for line in lines:
        c.drawString(50, y, line)
        y -= 20
    c.save()

    reader = PdfReader(io.BytesIO(buf.getvalue()))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(password)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _seed_3_residents(db_session, test_settings):
    residents = []
    for i in range(1, 4):
        r = Resident(name=f"Morador {i}", phone=f"558599999000{i}", active=True)
        db_session.add(r)
        residents.append(r)
    db_session.commit()
    cycle = get_or_create_cycle(db_session, test_settings, "2026-12")
    return residents, cycle


def test_monthly_group_summary_day1_and_daily_idempotency(
    db_session, test_settings, fake_evolution
):
    _seed_3_residents(db_session, test_settings)

    # Day 2 -> skipped
    res_day2 = job_monthly_group_summary(
        settings=test_settings,
        db_session=db_session,
        evolution=fake_evolution,
        today=date(2026, 12, 2),
    )
    assert res_day2["status"] == "skipped"
    assert len(fake_evolution.sent_messages) == 0

    # Day 1 -> sent
    res_day1 = job_monthly_group_summary(
        settings=test_settings,
        db_session=db_session,
        evolution=fake_evolution,
        today=date(2026, 12, 1),
    )
    assert res_day1["status"] == "sent"
    assert len(fake_evolution.sent_messages) == 1
    assert fake_evolution.sent_messages[0][0] == test_settings.evolution_group_jid

    # Re-run same day -> idempotent skip!
    res_dup = job_monthly_group_summary(
        settings=test_settings,
        db_session=db_session,
        evolution=fake_evolution,
        today=date(2026, 12, 1),
    )
    assert res_dup["status"] == "skipped"
    assert len(fake_evolution.sent_messages) == 1


def test_private_reminders_idempotency_and_immediate_stop_after_ok(
    db_session, test_settings, fake_evolution
):
    residents, cycle = _seed_3_residents(db_session, test_settings)

    # Mark Morador 1 as OK (pago) BEFORE day 4
    c1 = db_session.scalar(
        select(Charge).where(Charge.cycle_id == cycle.id, Charge.resident_id == residents[0].id)
    )
    set_charge_status(db_session, charge=c1, new_status="pago")

    # Day 3 -> nobody reminded
    r3 = job_daily_private_reminders(
        settings=test_settings,
        db_session=db_session,
        evolution=fake_evolution,
        today=date(2026, 12, 3),
    )
    assert r3["sent"] == 0

    # Day 4 -> only Morador 2 and Morador 3 receive reminders (Morador 1 is OK!)
    r4 = job_daily_private_reminders(
        settings=test_settings,
        db_session=db_session,
        evolution=fake_evolution,
        today=date(2026, 12, 4),
    )
    assert r4["sent"] == 2
    targets_day4 = {t for t, _ in fake_evolution.sent_messages}
    assert targets_day4 == {"5585999990002", "5585999990003"}

    # Re-running on Day 4 -> strictly 0 additional messages (idempotency)
    r4_again = job_daily_private_reminders(
        settings=test_settings,
        db_session=db_session,
        evolution=fake_evolution,
        today=date(2026, 12, 4),
    )
    assert r4_again["sent"] == 0
    assert len(fake_evolution.sent_messages) == 4  # lembrete + Pix copia e cola

    # Morador 2 pays on Day 5 -> only Morador 3 gets reminded on Day 5!
    c2 = db_session.scalar(
        select(Charge).where(Charge.cycle_id == cycle.id, Charge.resident_id == residents[1].id)
    )
    set_charge_status(db_session, charge=c2, new_status="pago")

    r5 = job_daily_private_reminders(
        settings=test_settings,
        db_session=db_session,
        evolution=fake_evolution,
        today=date(2026, 12, 5),
    )
    assert r5["sent"] == 1
    assert fake_evolution.sent_messages[-1][0] == "5585999990003"


def test_enel_email_failure_is_isolated_and_encrypted_pdf_import_unlocks_and_sends_to_group(
    db_session, test_settings, fake_evolution
):
    _residents, cycle = _seed_3_residents(db_session, test_settings)

    # Enel email returns auth error -> isolated, logged, admin alerted 1x
    failed_fetcher = FakeEnelEmailFetcher(
        EnelInvoiceResult(
            status="auth_error",
            reason="Falha de login IMAP. Verifique a Senha de App.",
        )
    )
    res = job_daily_enel_sync(
        settings=test_settings,
        db_session=db_session,
        fetcher=failed_fetcher,  # type: ignore[arg-type]
        evolution=fake_evolution,
        today=date(2026, 12, 6),
    )
    assert res["status"] == "auth_error"
    logs = db_session.scalars(select(EnelSyncLog)).all()
    assert len(logs) == 1
    assert logs[0].status == "auth_error"
    assert len(fake_evolution.sent_messages) == 1
    assert fake_evolution.sent_messages[0][0] == test_settings.evolution_admin_phone

    # Admin uploads encrypted Enel PDF (protected with 08600) -> unlocks, parses, creates charges & sends to group!
    encrypted_pdf = _make_encrypted_enel_pdf(
        [
            "ENEL DISTRIBUICAO CEARA",
            "UC: 4983457 / Cliente: 62915382",
            "Total a pagar: R$ 300,00",
            "Data de vencimento: 10/12/2026",
        ],
        password="08600",
    )
    log_pdf, cycle = import_enel_pdf(
        db_session,
        settings=test_settings,
        billing_month="2026-12",
        pdf_bytes=encrypted_pdf,
        filename="fatura_dezembro.pdf",
        send_to_group=True,
        evolution=fake_evolution,
        actor="admin",
    )
    assert log_pdf.status == "success"
    assert cycle.energy_amount == Decimal("300.00")
    assert cycle.energy_source == "manual_pdf"
    assert len(fake_evolution.sent_documents) == 1
    group_jid, fname, sent_bytes, caption = fake_evolution.sent_documents[0]
    assert group_jid == test_settings.evolution_group_jid
    assert fname == "fatura_dezembro.pdf"
    assert "R$ 300.00" in caption
    # Sent PDF is unlocked so residents don't need CPF digits on mobile!
    assert PdfReader(io.BytesIO(sent_bytes)).is_encrypted is False

    # Pay all dia_5 charges so only energia_dia_10 is pending on day 9
    for c in db_session.scalars(select(Charge).where(Charge.charge_type == "dia_5")).all():
        set_charge_status(db_session, charge=c, new_status="pago")

    # Day 9 -> all 3 receive private energy reminder
    fake_evolution.sent_messages.clear()
    r9 = job_daily_private_reminders(
        settings=test_settings,
        db_session=db_session,
        evolution=fake_evolution,
        today=date(2026, 12, 9),
    )
    assert r9["sent"] == 3
    assert all("Energia Enel" in text for _, text in fake_evolution.sent_messages[::2])

    # If manual value is set, subsequent email sync preserves manual override
    set_manual_energy(
        db_session,
        cycle=cycle,
        energy_amount=Decimal("310.00"),
        energy_due_date=date(2026, 12, 10),
        actor="admin",
    )
    ok_fetcher = FakeEnelEmailFetcher(
        EnelInvoiceResult(
            status="success",
            amount=Decimal("999.00"),
            due_date=date(2026, 12, 10),
            reason="Fatura capturada",
        )
    )
    job_daily_enel_sync(
        settings=test_settings,
        db_session=db_session,
        fetcher=ok_fetcher,  # type: ignore[arg-type]
        evolution=fake_evolution,
        today=date(2026, 12, 9),
    )
    db_session.refresh(cycle)
    assert cycle.energy_amount == Decimal("310.00")
    assert cycle.energy_source == "manual"


def test_manual_reminder_resends_only_the_unpaid_part_same_day(db_session, test_settings, fake_evolution):
    residents, cycle = _seed_3_residents(db_session, test_settings)
    cycle.energy_amount = Decimal("300.00")
    sync_cycle_charges(db_session, cycle)
    db_session.commit()

    def send(force):
        fake_evolution.sent_messages.clear()
        send_daily_private_reminders(
            db_session, settings=test_settings, evolution=fake_evolution, today=date(2026, 12, 14), force=force
        )
        return [text for target, text in fake_evolution.sent_messages[::2] if target == "5585999990001"]

    assert len(send(False)) == 2
    dia_5 = db_session.scalar(
        select(Charge).where(Charge.resident_id == residents[0].id, Charge.charge_type == "dia_5")
    )
    set_charge_status(db_session, charge=dia_5, new_status="pago")

    assert send(False) == []  # agendado: 1x por dia
    for _ in range(2):  # botão manual: reenvia só a energia, sem estourar a chave única
        texts = send(True)
        assert len(texts) == 1 and "Energia Enel" in texts[0]
