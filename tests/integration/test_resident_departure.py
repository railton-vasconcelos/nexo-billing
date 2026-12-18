"""Desativar morador a partir de um mês: os ciclos anteriores ficam intactos (AP132 e APJ)."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

import backend.api.residents as residents_api

DEC, JAN = "2026-12", "2027-01"


def _today(monkeypatch, day: date) -> None:
    monkeypatch.setattr(residents_api, "today_in_tz", lambda _settings: day)


def _create(client: TestClient, names: list[str]) -> dict[str, int]:
    ids = {}
    for i, name in enumerate(names, start=1):
        res = client.post("/api/residents", json={"name": name, "phone": f"8599977000{i}", "active": True})
        assert res.status_code == 201
        ids[name] = res.json()["id"]
    return ids


def _snapshot(cycle: dict) -> tuple:
    charges = sorted(
        (c["resident_name"], c["charge_type"], c["total_amount"], c["status"]) for c in cycle["charges"]
    )
    return cycle["active_residents_count"], cycle["day5_total_per_resident"], charges


@pytest.fixture()
def apj_settings(test_settings):
    # Mesmos padrões do APJ (splitOnly): só rateio, sem taxas por pessoa.
    test_settings.base_due_day = 10
    test_settings.default_condo_amount = 0
    test_settings.default_iptu_amount = 0
    test_settings.default_rent_amount = 2400
    test_settings.default_internet_amount = 80
    test_settings.default_apartment_fund_fee = 0
    test_settings.default_water_fee = 0
    return test_settings


def test_ap132_departure_from_january_keeps_paid_december(auth_client: TestClient, monkeypatch):
    _today(monkeypatch, date(2026, 12, 18))
    ids = _create(auth_client, ["Ana", "Bruno", "Carla", "João Batista"])
    joao = ids["João Batista"]

    dec = auth_client.get(f"/api/cycles/{DEC}").json()
    for charge in dec["charges"]:
        if charge["resident_id"] in (joao, ids["Ana"]):
            assert auth_client.patch(
                f"/api/charges/{charge['id']}/status", json={"status": "pago"}
            ).status_code == 200
    # Janeiro já criado antes da saída também precisa ser recalculado.
    assert auth_client.get(f"/api/cycles/{JAN}").json()["active_residents_count"] == 4
    before = _snapshot(auth_client.get(f"/api/cycles/{DEC}").json())

    res = auth_client.patch(f"/api/residents/{joao}", json={"active": False, "active_until": DEC})
    assert res.status_code == 200
    assert res.json()["active"] is True  # ainda está em dezembro
    assert res.json()["active_until"] == DEC

    dec_after = auth_client.get(f"/api/cycles/{DEC}").json()
    assert _snapshot(dec_after) == before
    assert dec_after["active_residents_count"] == 4

    jan = auth_client.get(f"/api/cycles/{JAN}").json()
    assert jan["active_residents_count"] == 3
    assert joao not in {c["resident_id"] for c in jan["charges"]}
    assert len(jan["charges"]) == 3

    # Mexer em dezembro depois (ex.: energia chegou) ainda rateia entre os 4.
    energy = auth_client.put(
        f"/api/cycles/{DEC}/energy", json={"energy_amount": 400.00, "energy_due_date": "2026-12-10"}
    ).json()
    energy_charges = [c for c in energy["charges"] if c["charge_type"] == "energia_dia_10"]
    assert {c["resident_id"] for c in energy_charges} == set(ids.values())
    assert {c["total_amount"] for c in energy_charges} == {"100.00"}

    # Em janeiro ele aparece como inativo.
    _today(monkeypatch, date(2027, 1, 3))
    listed = {r["id"]: r for r in auth_client.get("/api/residents").json()}
    assert listed[joao]["active"] is False
    assert listed[ids["Ana"]]["active"] is True


def test_apj_split_redistributes_only_future_months(apj_settings, auth_client: TestClient, monkeypatch):
    _today(monkeypatch, date(2026, 12, 18))
    ids = _create(auth_client, ["Bia", "Duda", "Lia", "Mel"])

    dec_before = auth_client.get(f"/api/cycles/{DEC}").json()
    assert dec_before["day5_total_per_resident"] == "620.00"  # (2400 + 80) / 4

    res = auth_client.patch(f"/api/residents/{ids['Mel']}", json={"active": False, "active_until": DEC})
    assert res.status_code == 200

    assert _snapshot(auth_client.get(f"/api/cycles/{DEC}").json()) == _snapshot(dec_before)
    jan = auth_client.get(f"/api/cycles/{JAN}").json()
    assert jan["active_residents_count"] == 3
    assert jan["day5_total_per_resident"] == "826.67"  # (2400 + 80) / 3


def test_reactivate_and_validation(auth_client: TestClient, monkeypatch):
    _today(monkeypatch, date(2026, 12, 18))
    ids = _create(auth_client, ["Ana", "João Batista"])
    joao = ids["João Batista"]

    too_old = auth_client.patch(f"/api/residents/{joao}", json={"active": False, "active_until": "2026-10"})
    assert too_old.status_code == 400
    bad = auth_client.patch(f"/api/residents/{joao}", json={"active_until": "2026-13"})
    assert bad.status_code == 422

    # Sem mês: sai já da competência atual, mas fica registrado até novembro.
    res = auth_client.patch(f"/api/residents/{joao}", json={"active": False})
    assert res.json()["active"] is False
    assert res.json()["active_until"] == "2026-11"
    assert auth_client.get(f"/api/cycles/{DEC}").json()["active_residents_count"] == 1

    res = auth_client.patch(f"/api/residents/{joao}", json={"active": True})
    assert res.json()["active"] is True
    assert res.json()["active_until"] is None
    assert auth_client.get(f"/api/cycles/{DEC}").json()["active_residents_count"] == 2
