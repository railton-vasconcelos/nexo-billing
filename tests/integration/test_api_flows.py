"""Integration tests for admin auth, resident CRUD, dynamic billing, 1-click OK, and manual energy fallback."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.api.deps import hash_password_pbkdf2, verify_admin_password


def test_auth_protection_and_pbkdf2_hash(api_client: TestClient, test_settings):
    unauth = api_client.get("/api/cycles/current")
    assert unauth.status_code == 401

    bad_login = api_client.post(
        "/api/auth/login", json={"username": "admin", "password": "wrong"}
    )
    assert bad_login.status_code == 401

    ok_login = api_client.post(
        "/api/auth/login",
        json={
            "username": test_settings.admin_username,
            "password": test_settings.admin_password,
        },
    )
    assert ok_login.status_code == 200
    assert api_client.get("/api/auth/me").status_code == 200

    hashed = hash_password_pbkdf2("minha-senha-forte", "sal-fixo-123")
    assert verify_admin_password("minha-senha-forte", hashed) is True
    assert verify_admin_password("outra-senha", hashed) is False


def test_dynamic_roster_recalculation_preserves_paid_charges_and_manual_energy(
    auth_client: TestClient,
):
    # Create 8 active residents
    for i in range(1, 9):
        res = auth_client.post(
            "/api/residents",
            json={"name": f"Morador {i}", "phone": f"8599999000{i}", "active": True},
        )
        assert res.status_code == 201

    cycle = auth_client.get("/api/cycles/2026-12").json()
    assert cycle["active_residents_count"] == 8
    assert cycle["day5_total_per_resident"] == "292.98"
    assert len(cycle["charges"]) == 8

    # Mark Morador 1 as OK (pago) via 1-click endpoint
    first_charge = cycle["charges"][0]
    paid_res = auth_client.patch(
        f"/api/charges/{first_charge['id']}/status",
        json={"status": "pago", "note": "Pago em mãos"},
    )
    assert paid_res.status_code == 200
    assert paid_res.json()["status"] == "pago"

    # Add 9th resident -> pending charges recalculate, paid charge stays intact!
    res9 = auth_client.post(
        "/api/residents",
        json={"name": "Morador 9", "phone": "85999990009", "active": True},
    )
    assert res9.status_code == 201

    updated = auth_client.get("/api/cycles/2026-12").json()
    assert updated["active_residents_count"] == 9
    assert updated["day5_total_per_resident"] == "262.31"
    charges_by_id = {c["id"]: c for c in updated["charges"]}
    assert charges_by_id[first_charge["id"]]["status"] == "pago"
    assert charges_by_id[first_charge["id"]]["total_amount"] == "292.98"
    unpaid_amounts = {c["total_amount"] for c in updated["charges"] if c["status"] != "pago"}
    assert unpaid_amounts == {"262.31"}

    # Manual energy fallback
    energy_res = auth_client.put(
        "/api/cycles/2026-12/energy",
        json={"energy_amount": 450.00, "energy_due_date": "2026-12-10"},
    )
    assert energy_res.status_code == 200
    energy_cycle = energy_res.json()
    assert energy_cycle["energy_source"] == "manual"
    assert energy_cycle["energy_manual_override"] is True
    assert energy_cycle["energy_per_resident"] == "50.00"
    energy_charges = [c for c in energy_cycle["charges"] if c["charge_type"] == "energia_dia_10"]
    assert len(energy_charges) == 9


def test_health_spa_serving_and_receipt_manual_review_flow(
    auth_client: TestClient, test_settings
):
    health = auth_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # Built SPA frontend should be served on /
    spa = auth_client.get("/")
    assert spa.status_code == 200
    assert "Nexo" in spa.text

    # Create resident + send unreadable/divergent receipt via HTTP webhook -> review manually -> OK
    res = auth_client.post(
        "/api/residents",
        json={"name": "Ana Clara", "phone": "85999112233", "active": True},
    )
    assert res.status_code == 201
    cycle = auth_client.get("/api/cycles/current").json()
    charge_id = cycle["charges"][0]["id"]

    webhook_res = auth_client.post(
        "/api/webhooks/evolution",
        headers={"X-Webhook-Secret": test_settings.evolution_webhook_secret},
        json={
            "event": "messages.upsert",
            "data": {
                "key": {
                    "id": "HTTP-MSG-01",
                    "fromMe": False,
                    "remoteJid": "5585999112233@s.whatsapp.net",
                },
                "message": {"conversation": "Comprovante Pix valor R$ 10,00 Destino Nome: Outro Banco: Caixa"},
            },
        },
    )
    assert webhook_res.status_code == 200
    body = webhook_res.json()
    assert body["results"][0]["status"] == "divergente"
    receipt_id = body["results"][0]["receipt_id"]

    receipts = auth_client.get("/api/receipts?status=divergente").json()
    assert any(r["id"] == receipt_id for r in receipts)

    # Admin manually approves after verifying
    review = auth_client.post(
        f"/api/receipts/{receipt_id}/review",
        json={"approve": True, "charge_id": charge_id, "note": "Conferido no extrato"},
    )
    assert review.status_code == 200
    assert review.json()["validation_status"] == "approved"

    cycle_after = auth_client.get("/api/cycles/current").json()
    assert cycle_after["charges"][0]["status"] == "pago"
    assert cycle_after["charges"][0]["paid_via"] == "pix_manual_review"


def test_extra_expenses_crud_recalculates_unpaid_charges(auth_client: TestClient):
    for i in range(1, 3):
        assert (
            auth_client.post(
                "/api/residents",
                json={"name": f"Extra Morador {i}", "phone": f"8599988000{i}", "active": True},
            ).status_code
            == 201
        )

    before = auth_client.get("/api/cycles/2026-12").json()
    base_before = float(before["day5_total_per_resident"])

    # Add R$ 57.00 extra expense -> adds R$ 28.50 per resident (2 active)
    added = auth_client.post(
        "/api/cycles/2026-12/extras",
        json={"description": "Mop, saco de lixo e detergente", "amount": 57.00},
    )
    assert added.status_code == 200
    body = added.json()
    assert body["extra_expenses_total"] == "57.00"
    assert len(body["extra_expenses"]) == 1
    assert round(float(body["day5_total_per_resident"]) - base_before, 2) == 28.50

    expense_id = body["extra_expenses"][0]["id"]
    removed = auth_client.delete(f"/api/cycles/2026-12/extras/{expense_id}")
    assert removed.status_code == 200
    assert removed.json()["extra_expenses_total"] == "0.00"
    assert float(removed.json()["day5_total_per_resident"]) == base_before



def test_login_routes_each_user_to_their_unit(api_client, test_settings, monkeypatch):
    monkeypatch.setenv("APJ_ADMIN_USERNAME", "Carol")
    monkeypatch.setenv("APJ_ADMIN_PASSWORD", "senha-da-carol")

    owner = api_client.post(
        "/api/auth/login",
        json={"username": "admin", "password": test_settings.admin_password},
        headers={"X-Unit": "apj"},
    ).json()
    assert (owner["unit"], owner["locked"]) == ("ap132", False)

    res = api_client.post(
        "/api/auth/login",
        json={"username": "carol", "password": "senha-da-carol"},
        headers={"X-Unit": "ap132"},
    )
    assert res.status_code == 200
    carol = res.json()
    assert (carol["username"], carol["unit"], carol["locked"]) == ("Carol", "apj", True)

    assert api_client.get("/api/auth/me").json()["unit"] == "apj"
    # Presa ao APJ: não enxerga nada do AP132.
    assert api_client.get("/api/residents", headers={"X-Unit": "ap132"}).status_code == 403
    assert api_client.get("/api/residents", headers={"X-Unit": "apj"}).status_code == 200
