"""Charge 1-click status update endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy.orm import joinedload

from backend.api.deps import AdminUser, DbSession
from backend.db.models import Charge
from backend.schemas import ChargeResponse, ChargeStatusUpdate
from backend.services.charge_service import set_charge_status

router = APIRouter(prefix="/api/charges", tags=["charges"])


@router.patch("/{charge_id}/status", response_model=ChargeResponse)
def update_charge_status(
    charge_id: int,
    payload: ChargeStatusUpdate,
    db: DbSession,
    admin: AdminUser,
):
    charge = db.query(Charge).options(joinedload(Charge.resident)).filter(Charge.id == charge_id).first()
    if charge is None:
        raise HTTPException(status_code=404, detail="Cobrança não encontrada.")

    updated = set_charge_status(
        db,
        charge=charge,
        new_status=payload.status,
        actor=admin,
        paid_via="manual" if payload.status == "pago" else None,
        note=payload.note,
    )
    return ChargeResponse(
        id=updated.id,
        cycle_id=updated.cycle_id,
        resident_id=updated.resident_id,
        resident_name=updated.resident.name,
        resident_phone=updated.resident.phone,
        resident_active=updated.resident.is_active_in(updated.cycle.billing_month),
        charge_type=updated.charge_type,
        base_share_amount=updated.base_share_amount,
        extra_fees_amount=updated.extra_fees_amount,
        total_amount=updated.total_amount,
        due_date=updated.due_date,
        status=updated.status,
        paid_at=updated.paid_at,
        paid_via=updated.paid_via,
        notes=updated.notes,
        updated_at=updated.updated_at,
    )
