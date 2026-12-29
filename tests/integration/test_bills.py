from decimal import Decimal

from backend.services.bill_service import find_payment_code, save_bill
from backend.services.cycle_service import get_or_create_cycle


def test_find_payment_code_reads_utility_line():
    line = "83680000001-2 23450048100-1 00000000000-0 00000000000-0"
    assert find_payment_code(f"Fatura Enel\n{line}\n") == "836800000012234500481001000000000000000000000000"
    assert find_payment_code("sem código") is None


def test_bill_shows_in_month_and_keeps_paid_mark(auth_client, db_session, test_settings, tmp_path):
    cycle = get_or_create_cycle(db_session, test_settings, "2027-01")
    pdf = tmp_path / "b.pdf"
    pdf.write_bytes(b"%PDF")
    data = dict(cycle_id=cycle.id, kind="rent", due_date=None, code="123", pdf_path=str(pdf))
    save_bill(db_session, amount=Decimal("623.06"), **data)
    db_session.commit()

    assert auth_client.patch("/api/cycles/2027-01/bills/rent", json={"paid": True}).status_code == 200
    save_bill(db_session, amount=Decimal("623.06"), **data)  # reimportar não desmarca
    db_session.commit()

    [bill] = auth_client.get("/api/cycles/2027-01").json()["bills"]
    assert bill["code"] == "123" and bill["has_pdf"] and bill["paid_at"]
    assert auth_client.get("/api/cycles/2027-01/bills/rent/pdf").content == b"%PDF"
    assert auth_client.patch("/api/cycles/2027-01/bills/energy", json={"paid": True}).status_code == 404
