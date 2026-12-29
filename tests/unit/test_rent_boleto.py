import io
from datetime import date
from decimal import Decimal

import pytest
from reportlab.pdfgen import canvas

from backend.db.models import Resident
from backend.db.session import session_factory_for
from backend.integrations.rent_boleto import parse_rent_boleto
from backend.services.rent_boleto_service import import_rent_boleto
from config.units import build_unit_settings

LINES = [
    "Recibo de Cobrança",
    "1º Via Número 133034",
    "Vencimento 10/12/2026",
    "(+) ALUGUEL 12/2026 490,00",
    "(+) TAXA COBRANCA BANCARIA 12/2026 5,20",
    "(+) TAXA DE ÁGUA 12/2026 127,86",
    "(+) PROPORCIONAL DE IPTU 12/2026 19,03",
    "Desconto (R$) Total (R$)",
    "R$ 642,09",
    "341-7 34191.09008 13303.408788 95315.580001 1 16560000064209",
]


def _pdf(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i, line in enumerate(lines):
        c.drawString(40, 800 - 16 * i, line)
    c.save()
    return buf.getvalue()


def test_parse_rent_boleto_reads_items_total_and_barcode():
    boleto = parse_rent_boleto("\n".join(LINES))

    assert boleto.number == "133034"
    assert boleto.billing_month == "2026-12"
    assert boleto.due_date == date(2026, 12, 10)
    assert boleto.total == Decimal("642.09")
    assert [i.amount for i in boleto.items] == [
        Decimal("490.00"), Decimal("5.20"), Decimal("127.86"), Decimal("19.03")
    ]
    assert boleto.payment_code == "34191090081330340878895315580001116560000064209"


def test_parse_prefers_pix_and_rejects_total_mismatch():
    pix = "00020101021226850014br.gov.bcb.pix2563qrpix.exemplo/abc5204000053039865802BR6304AB12"
    assert parse_rent_boleto("\n".join([*LINES, pix])).payment_code == pix
    with pytest.raises(ValueError, match="não bate"):
        parse_rent_boleto("\n".join(LINES).replace("R$ 642,09", "R$ 700,00"))


def test_import_fills_cycle_and_sends_group_and_payer(tmp_path, test_settings, fake_evolution):
    apj = build_unit_settings("apj", test_settings)
    apj.database_url = f"sqlite:///{tmp_path}/apj.db"
    apj.enel_invoices_dir = str(tmp_path / "enel")
    fake_evolution.groups = {"APJ Benfica": "1@g.us"}
    apj.pix_display_key, apj.pix_utilities_key = "rent@x.com", "util@x.com"
    apj.rent_payer_phone = "85921489480"
    with session_factory_for(apj.database_url)() as db:
        db.info["base_due_day"] = apj.base_due_day
        db.add_all([
            Resident(name="Imanne Karolyne", nickname="Imanne", phone="5585921489480"),
            Resident(name="R1", phone="5585999990001"),
            Resident(name="R2", phone="5585999990002"),
        ])
        db.commit()
        outcome = import_rent_boleto(db, settings=apj, pdf_bytes=_pdf(LINES), evolution=fake_evolution)
        again = import_rent_boleto(db, settings=apj, pdf_bytes=_pdf(LINES), evolution=fake_evolution)

        from backend.services.cycle_service import get_or_create_cycle

        cycle = get_or_create_cycle(db, apj, "2026-12")
        assert outcome["status"] == "success", outcome
        assert (cycle.rent_amount, cycle.iptu_amount) == (Decimal("490.00"), Decimal("19.03"))
        assert (cycle.water_bill_amount, cycle.bank_fee_amount) == (Decimal("127.86"), Decimal("5.20"))
        assert cycle.extra_expenses == []
        # (642,09 + 79,99) / 3
        assert {c.total_amount for c in cycle.charges} == {Decimal("240.69")}

    assert len(fake_evolution.sent_documents) == 1  # reimportar não reenvia
    assert "R$ 214,03 (boleto do aluguel)" in fake_evolution.sent_documents[0][3]
    to_payer = [t for target, t in fake_evolution.sent_messages if target.endswith("921489480")]
    assert "Imanne" in to_payer[0] and "código de barras" in to_payer[0]
    assert to_payer[1] == "34191090081330340878895315580001116560000064209"
    assert "já enviado" in again["reason"]

    # busca diária (reapply=False): não desfaz ajuste feito no painel
    with session_factory_for(apj.database_url)() as db:
        db.info["base_due_day"] = apj.base_due_day
        get_or_create_cycle(db, apj, "2026-12").rent_amount = Decimal("1.00")
        db.commit()
        import_rent_boleto(db, settings=apj, pdf_bytes=_pdf(LINES), evolution=fake_evolution, reapply=False)
        assert get_or_create_cycle(db, apj, "2026-12").rent_amount == Decimal("1.00")


def test_existing_database_gets_new_cycle_columns(tmp_path):
    import sqlite3

    from backend.db.session import build_engine, init_db

    db_file = tmp_path / "old.db"
    with sqlite3.connect(db_file) as conn:
        conn.execute("CREATE TABLE residents (id INTEGER PRIMARY KEY, nickname VARCHAR(60))")
        conn.execute("CREATE TABLE billing_cycles (id INTEGER PRIMARY KEY, rent_amount NUMERIC)")
        conn.execute("INSERT INTO billing_cycles (id, rent_amount) VALUES (1, 490)")
    init_db(build_engine(f"sqlite:///{db_file}"))
    with sqlite3.connect(db_file) as conn:
        row = conn.execute("SELECT water_bill_amount, bank_fee_amount FROM billing_cycles").fetchone()
    assert row == (0, 0)
