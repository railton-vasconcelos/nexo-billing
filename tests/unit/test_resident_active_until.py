"""Morador com último mês (active_until): entra até a competência informada e sai das seguintes."""

from __future__ import annotations

import sqlite3
from decimal import Decimal

from sqlalchemy import select

from backend.db.models import BillingCycle, Charge, Resident
from backend.db.session import build_engine, init_db
from backend.services.cycle_service import sync_cycle_charges


def test_is_active_in_respects_last_month():
    leaving = Resident(name="João Batista", phone="85999990001", active=False, active_until="2026-12")
    assert leaving.is_active_in("2026-11") is True
    assert leaving.is_active_in("2026-12") is True
    assert leaving.is_active_in("2027-01") is False

    assert Resident(name="A", phone="1", active=True).is_active_in("2030-01") is True
    assert Resident(name="B", phone="2", active=False).is_active_in("2020-01") is False


def _cycle(month: str) -> BillingCycle:
    return BillingCycle(
        billing_month=month,
        reference_month=month,
        condo_amount=Decimal("0"),
        internet_amount=Decimal("100.00"),
        iptu_amount=Decimal("0"),
        rent_amount=Decimal("300.00"),
        apartment_fund_fee=Decimal("0"),
        water_fee=Decimal("0"),
    )


def test_active_in_clause_and_sync_keep_past_month(db_session):
    db_session.add_all([
        Resident(name="Ana", phone="85999990002", active=True),
        Resident(name="João Batista", phone="85999990001", active=False, active_until="2026-12"),
        Resident(name="Velho", phone="85999990003", active=False),
    ])
    dec, jan = _cycle("2026-12"), _cycle("2027-01")
    db_session.add_all([dec, jan])
    db_session.flush()

    names = lambda m: sorted(  # noqa: E731
        r.name for r in db_session.scalars(select(Resident).where(Resident.active_in_clause(m)))
    )
    assert names("2026-12") == ["Ana", "João Batista"]
    assert names("2027-01") == ["Ana"]

    sync_cycle_charges(db_session, dec)
    sync_cycle_charges(db_session, jan)

    dec_charges = db_session.scalars(select(Charge).where(Charge.cycle_id == dec.id)).all()
    jan_charges = db_session.scalars(select(Charge).where(Charge.cycle_id == jan.id)).all()
    assert dec.active_residents_snapshot == 2
    assert {c.total_amount for c in dec_charges} == {Decimal("200.00")}
    assert len(dec_charges) == 2
    assert jan.active_residents_snapshot == 1
    assert [c.total_amount for c in jan_charges] == [Decimal("400.00")]


def test_init_db_backfills_last_month_of_old_inactive_residents(tmp_path):
    db_file = tmp_path / "old.db"
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "CREATE TABLE residents (id INTEGER PRIMARY KEY, name TEXT, phone TEXT, active BOOLEAN)"
        )
        conn.execute("CREATE TABLE billing_cycles (id INTEGER PRIMARY KEY, billing_month VARCHAR(7))")
        conn.execute(
            "CREATE TABLE charges (id INTEGER PRIMARY KEY, cycle_id INTEGER, resident_id INTEGER)"
        )
        conn.executemany(
            "INSERT INTO residents (id, name, phone, active) VALUES (?, ?, ?, ?)",
            [(1, "Ativo", "1", 1), (2, "Saiu", "2", 0), (3, "Nunca cobrado", "3", 0)],
        )
        conn.executemany(
            "INSERT INTO billing_cycles (id, billing_month) VALUES (?, ?)",
            [(1, "2026-10"), (2, "2026-11")],
        )
        conn.executemany(
            "INSERT INTO charges (cycle_id, resident_id) VALUES (?, ?)",
            [(1, 1), (2, 1), (1, 2), (2, 2)],
        )

    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    init_db(engine)  # reiniciar não pode quebrar

    with sqlite3.connect(db_file) as conn:
        rows = dict(conn.execute("SELECT id, active_until FROM residents").fetchall())
    assert rows == {1: None, 2: "2026-11", 3: None}
