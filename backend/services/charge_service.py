"""Charge status transitions (1-click manual OK) and manual Pix receipt review."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.base import utcnow
from backend.db.models import Charge, PixReceipt
from backend.services.audit_service import record_audit


def set_charge_status(
    db: Session,
    *,
    charge: Charge,
    new_status: str,
    actor: str = "admin",
    paid_via: str | None = "manual",
    note: str | None = None,
) -> Charge:
    before = {
        "status": charge.status,
        "paid_at": charge.paid_at.isoformat() if charge.paid_at else None,
        "paid_via": charge.paid_via,
        "notes": charge.notes,
    }
    charge.status = new_status
    if new_status == "pago":
        charge.paid_at = utcnow()
        charge.paid_via = paid_via or "manual"
    else:
        charge.paid_at = None
        charge.paid_via = None

    if note is not None:
        charge.notes = note

    after = {
        "status": charge.status,
        "paid_at": charge.paid_at.isoformat() if charge.paid_at else None,
        "paid_via": charge.paid_via,
        "notes": charge.notes,
    }
    record_audit(
        db,
        entity_type="charge",
        entity_id=charge.id,
        action=f"status_{new_status}",
        actor=actor,
        before=before,
        after=after,
        note=note,
    )
    db.commit()
    db.refresh(charge)
    return charge


def review_pix_receipt(
    db: Session,
    *,
    receipt: PixReceipt,
    approve: bool,
    resident_id: int | None = None,
    charge_id: int | None = None,
    actor: str = "admin",
    note: str | None = None,
) -> PixReceipt:
    """Resolve an 'em_analise' or 'divergente' Pix receipt manually from the admin panel."""
    before = {
        "validation_status": receipt.validation_status,
        "resident_id": receipt.resident_id,
        "charge_id": receipt.charge_id,
    }

    if resident_id is not None:
        receipt.resident_id = resident_id

    target_charge: Charge | None = None
    effective_charge_id = charge_id or receipt.charge_id
    if effective_charge_id is not None:
        target_charge = db.get(Charge, effective_charge_id)
    elif approve and receipt.resident_id and receipt.cycle_id:
        target_charge = db.scalar(
            select(Charge)
            .where(
                Charge.cycle_id == receipt.cycle_id,
                Charge.resident_id == receipt.resident_id,
                Charge.status != "pago",
            )
            .order_by(Charge.due_date.asc())
        )

    if approve:
        if target_charge is None:
            raise ValueError("Selecione uma parcela válida para aprovar o comprovante Pix.")
        receipt.charge_id = target_charge.id
        receipt.resident_id = target_charge.resident_id
        receipt.validation_status = "approved"
        receipt.reviewed_by = actor
        receipt.reviewed_at = utcnow()

        target_charge.status = "pago"
        target_charge.paid_at = utcnow()
        target_charge.paid_via = "pix_manual_review"
        if note:
            target_charge.notes = note

        record_audit(
            db,
            entity_type="charge",
            entity_id=target_charge.id,
            action="pix_manual_approve",
            actor=actor,
            after={"status": "pago", "receipt_id": receipt.id},
            note=note,
        )
    else:
        receipt.validation_status = "divergente"
        receipt.reviewed_by = actor
        receipt.reviewed_at = utcnow()
        if target_charge is not None and target_charge.status != "pago":
            target_charge.status = "pendente"
            if note:
                target_charge.notes = note

    record_audit(
        db,
        entity_type="pix_receipt",
        entity_id=receipt.id,
        action="manual_approve" if approve else "manual_reject",
        actor=actor,
        before=before,
        after={
            "validation_status": receipt.validation_status,
            "resident_id": receipt.resident_id,
            "charge_id": receipt.charge_id,
        },
        note=note,
    )
    db.commit()
    db.refresh(receipt)
    return receipt
