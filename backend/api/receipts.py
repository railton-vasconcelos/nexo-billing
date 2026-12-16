"""Pix receipts inspection and manual review queue endpoints."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from backend.api.deps import AdminUser, DbSession
from backend.db.models import PixReceipt
from backend.schemas import PixReceiptResponse, PixReceiptReviewRequest
from backend.services.charge_service import review_pix_receipt

router = APIRouter(prefix="/api/receipts", tags=["receipts"])


def _to_response(receipt: PixReceipt) -> PixReceiptResponse:
    try:
        reasons = json.loads(receipt.divergence_reasons or "[]")
        if not isinstance(reasons, list):
            reasons = [str(reasons)]
    except Exception:
        reasons = []

    return PixReceiptResponse(
        id=receipt.id,
        cycle_id=receipt.cycle_id,
        resident_id=receipt.resident_id,
        resident_name=receipt.resident.name if receipt.resident else None,
        suggested_resident_id=receipt.suggested_resident_id,
        suggested_resident_name=receipt.suggested_resident.name if receipt.suggested_resident else None,
        charge_id=receipt.charge_id,
        evolution_message_id=receipt.evolution_message_id,
        sender_phone=receipt.sender_phone,
        media_type=receipt.media_type,
        is_valid_pix=receipt.is_valid_pix,
        extracted_amount=receipt.extracted_amount,
        extracted_payer_name=receipt.extracted_payer_name,
        extracted_recipient=receipt.extracted_recipient,
        extracted_recipient_doc=receipt.extracted_recipient_doc,
        extracted_key=receipt.extracted_key,
        extracted_institution=receipt.extracted_institution,
        extracted_account=receipt.extracted_account,
        transaction_e2e_id=receipt.transaction_e2e_id,
        validation_status=receipt.validation_status,
        divergence_reasons=[str(r) for r in reasons],
        raw_text_preview=(receipt.raw_text or "")[:600],
        reviewed_by=receipt.reviewed_by,
        reviewed_at=receipt.reviewed_at,
        created_at=receipt.created_at,
    )


@router.get("", response_model=list[PixReceiptResponse])
def list_receipts(
    db: DbSession,
    _admin: AdminUser,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=300),
):
    stmt = (
        select(PixReceipt)
        .options(
            joinedload(PixReceipt.resident),
            joinedload(PixReceipt.suggested_resident),
        )
        .order_by(PixReceipt.created_at.desc())
        .limit(limit)
    )
    if status_filter:
        stmt = stmt.where(PixReceipt.validation_status == status_filter)
    receipts = db.scalars(stmt).all()
    return [_to_response(r) for r in receipts]


@router.post("/{receipt_id}/review", response_model=PixReceiptResponse)
def review_receipt(
    receipt_id: int,
    payload: PixReceiptReviewRequest,
    db: DbSession,
    admin: AdminUser,
):
    receipt = (
        db.query(PixReceipt)
        .options(
            joinedload(PixReceipt.resident),
            joinedload(PixReceipt.suggested_resident),
        )
        .filter(PixReceipt.id == receipt_id)
        .first()
    )
    if receipt is None:
        raise HTTPException(status_code=404, detail="Comprovante Pix não encontrado.")

    try:
        updated = review_pix_receipt(
            db,
            receipt=receipt,
            approve=payload.approve,
            resident_id=payload.resident_id,
            charge_id=payload.charge_id,
            actor=admin,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    db.refresh(updated)
    return _to_response(updated)
