from datetime import date
from decimal import Decimal

from backend.db.models import Resident
from backend.db.session import session_factory_for
from backend.services.cycle_service import get_or_create_cycle
from backend.services.notification_service import build_group_summary_text, send_daily_private_reminders
from config.units import build_unit_settings


def test_apj_is_isolated_from_ap132(test_settings, monkeypatch):
    monkeypatch.delenv("APJ_ENEL_UC", raising=False)
    apj = build_unit_settings("apj", test_settings)

    assert apj.database_url.endswith("apj.db")
    assert apj.pix_display_key == apj.pix_expected_keys == apj.evolution_group_jid == ""
    assert not apj.enel_enabled  # sem UC própria não pode buscar no Gmail
    assert apj.admin_username == apj.admin_password == ""  # login do AP132 não entra no APJ
    assert apj.default_internet_amount == Decimal("79.99")

    monkeypatch.setenv("APJ_ENEL_UC", "1111111")
    configured = build_unit_settings("apj", test_settings)
    assert configured.enel_uc == "1111111" and configured.enel_enabled


def test_apj_cycle_splits_by_three_and_waits_for_rent(tmp_path, test_settings, fake_evolution):
    apj = build_unit_settings("apj", test_settings)
    apj.database_url = f"sqlite:///{tmp_path}/apj.db"
    with session_factory_for(apj.database_url)() as db:
        db.info["base_due_day"] = apj.base_due_day
        db.add_all(Resident(name=f"R{i}", phone=f"558599999000{i}") for i in range(3))
        db.commit()
        cycle = get_or_create_cycle(db, apj, "2026-12")

        assert {c.total_amount for c in cycle.charges} == {Decimal("26.66")}
        assert {c.due_date for c in cycle.charges} == {date(2026, 12, 10)}
        counts = send_daily_private_reminders(
            db, settings=apj, today=date(2026, 12, 10), evolution=fake_evolution
        )
        assert counts["sent"] == 0


def test_apj_group_message_has_two_pix_keys(tmp_path, test_settings, fake_evolution):
    apj = build_unit_settings("apj", test_settings)
    apj.database_url = f"sqlite:///{tmp_path}/apj.db"
    apj.pix_display_key, apj.pix_utilities_key = "rent@x.com", "util@x.com"
    apj.evolution_group_jid = "1@g.us"
    with session_factory_for(apj.database_url)() as db:
        db.info["base_due_day"] = apj.base_due_day
        db.add_all(Resident(name=f"R{i}", phone=f"558599999000{i}") for i in range(3))
        db.commit()
        cycle = get_or_create_cycle(db, apj, "2026-12")
        cycle.rent_amount = Decimal("900.00")
        db.commit()
        text = build_group_summary_text(cycle, 3, apj)

    assert "R$ 300,00 (boleto do aluguel): `rent@x.com`" in text
    assert "R$ 26,66 (internet): `util@x.com`" in text
    assert "comprovante" not in text


def test_apj_group_is_found_by_name_not_jid(test_settings, fake_evolution):
    from backend.integrations.evolution_client import resolve_group_target

    apj = build_unit_settings("apj", test_settings)
    apj.evolution_group_jid = "notas@g.us"
    assert apj.evolution_group_name == "APJ Benfica"
    assert resolve_group_target(apj, fake_evolution) == ""
    fake_evolution.groups = {"APJ Benfica": "benfica@g.us"}
    assert resolve_group_target(apj, fake_evolution) == "benfica@g.us"
    assert resolve_group_target(test_settings, fake_evolution) == test_settings.evolution_group_jid
