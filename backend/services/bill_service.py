"""The unit's own bills (rent boleto and energy): PDF, copy-paste code and paid mark."""

from __future__ import annotations

import logging
import re
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import Bill
from backend.integrations.enel_email import unlock_and_extract_enel_pdf
from backend.integrations.rent_boleto import LINE_RE, PIX_RE

logger = logging.getLogger(__name__)

# Conta de consumo (arrecadação): começa com 8, quatro blocos de 11 dígitos + verificador.
UTILITY_LINE_RE = re.compile(r"(?<!\d)8\d{10}[\s.-]*\d(?:[\s.-]*\d{11}[\s.-]*\d){3}(?!\d)")


def find_payment_code(text: str) -> str | None:
    """Pix copia e cola quando existir; senão a linha digitável (boleto ou conta de consumo)."""
    pix = PIX_RE.search(re.sub(r"\s+", "", text))
    if pix:
        return pix.group(0)
    utility = UTILITY_LINE_RE.search(text)
    if utility:
        return re.sub(r"\D", "", utility.group(0))
    bank = LINE_RE.search(text)
    return "".join(bank.groups()) if bank else None


def code_from_pdf(pdf_bytes: bytes, password: str | None = None) -> str | None:
    try:
        return find_payment_code(unlock_and_extract_enel_pdf(pdf_bytes, password=password)[0])
    except Exception:
        logger.warning("Não foi possível ler o código de pagamento do PDF.", exc_info=True)
        return None


def get_bill(db: Session, cycle_id: int, kind: str) -> Bill | None:
    return db.scalar(select(Bill).where(Bill.cycle_id == cycle_id, Bill.kind == kind))


def save_bill(
    db: Session,
    *,
    cycle_id: int,
    kind: str,
    amount: Decimal,
    due_date: date | None,
    code: str | None,
    pdf_path: str | None,
) -> None:
    """Create or update; the paid mark survives a reimport."""
    bill = get_bill(db, cycle_id, kind)
    if bill is None:
        bill = Bill(cycle_id=cycle_id, kind=kind)
        db.add(bill)
    bill.amount, bill.due_date = amount, due_date
    bill.code = code or bill.code
    bill.pdf_path = pdf_path or bill.pdf_path
