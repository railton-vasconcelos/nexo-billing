from datetime import date
from decimal import Decimal

from sqlalchemy import select

from backend.db.models import Charge, Resident
from backend.services.cycle_service import get_or_create_cycle, set_manual_energy, sync_cycle_charges
from backend.services.webhook_service import process_evolution_webhook

PHONE = "5585999990001"


def _setup(db, settings):
    # 4 moradoras: aluguel 600 + internet 80 + energia 100 -> Pix de 150 e de 45
    settings.pix_utilities_key = "util@ap132.com"
    settings.pix_expected_keys += ",util@ap132.com"
    settings.default_condo_amount = settings.default_iptu_amount = Decimal("0")
    settings.default_apartment_fund_fee = settings.default_water_fee = Decimal("0")
    settings.default_rent_amount, settings.default_internet_amount = Decimal("600"), Decimal("80")
    db.add_all([Resident(name=f"R{i}", phone=f"558599999000{i}") for i in range(1, 5)])
    db.commit()
    cycle = get_or_create_cycle(db, settings, "2026-12")
    set_manual_energy(db, cycle=cycle, energy_amount=Decimal("100"))
    sync_cycle_charges(db, cycle)
    db.commit()


def _send(db, settings, evolution, amount, message_id, key="railton@ap132.com"):
    text = (
        f"Comprovante de transferência Pix\nValor: R$ {amount}\nDestino\nNome: Railton Santiago\n"
        f"Instituição: Nubank\nChave Pix: {key}\nID da transação: E18236120202612051200{message_id:0>11}"
    )
    payload = {
        "event": "messages.upsert",
        "data": {
            "key": {"id": message_id, "fromMe": False, "remoteJid": f"{PHONE}@s.whatsapp.net"},
            "message": {"conversation": text},
        },
    }
    res = process_evolution_webhook(
        db, settings=settings, payload=payload, evolution=evolution, today=date(2026, 12, 9)
    )
    return res["results"][0]["status"]


def _statuses(db):
    resident = db.scalar(select(Resident).where(Resident.phone == PHONE))
    return {c.status for c in db.scalars(select(Charge).where(Charge.resident_id == resident.id))}


def test_two_halves_pay_the_month_in_any_order(db_session, test_settings, fake_evolution):
    _setup(db_session, test_settings)
    assert _send(db_session, test_settings, fake_evolution, "45,00", "a1", "util@ap132.com") == "approved_half"
    assert _statuses(db_session) == {"pendente"}
    # repetir a mesma metade não quita o mês
    assert _send(db_session, test_settings, fake_evolution, "45,00", "a2", "util@ap132.com") != "approved"
    assert _send(db_session, test_settings, fake_evolution, "150,00", "a3") == "approved"
    assert _statuses(db_session) == {"pago"}


def test_single_pix_of_everything_pays_both_charges(db_session, test_settings, fake_evolution):
    _setup(db_session, test_settings)
    assert _send(db_session, test_settings, fake_evolution, "195,00", "b1") == "approved"
    assert _statuses(db_session) == {"pago"}


def test_wrong_amount_is_not_accepted(db_session, test_settings, fake_evolution):
    _setup(db_session, test_settings)
    assert _send(db_session, test_settings, fake_evolution, "100,00", "c1") == "divergente"
    assert "pago" not in _statuses(db_session)
