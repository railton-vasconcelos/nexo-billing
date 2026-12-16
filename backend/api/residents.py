"""Residents management endpoints (dynamic active/inactive roster)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from backend.api.deps import AdminUser, AppSettings, DbSession
from backend.db.models import BillingCycle, Resident
from backend.domain.billing import current_billing_month
from backend.domain.phone import normalize_br_phone
from backend.schemas import ResidentCreate, ResidentResponse, ResidentUpdate
from backend.services.audit_service import record_audit
from backend.services.cycle_service import sync_cycle_charges, today_in_tz

router = APIRouter(prefix="/api/residents", tags=["residents"])


def _sync_current_cycle_if_exists(db: DbSession, settings: AppSettings) -> None:
    month_str = current_billing_month(today_in_tz(settings))
    cycle = db.scalar(select(BillingCycle).where(BillingCycle.billing_month == month_str))
    if cycle is not None:
        sync_cycle_charges(db, cycle)


@router.get("", response_model=list[ResidentResponse])
def list_residents(db: DbSession, _admin: AdminUser):
    residents = db.scalars(
        select(Resident).order_by(Resident.active.desc(), Resident.name.asc())
    ).all()
    return list(residents)


@router.post("", response_model=ResidentResponse, status_code=status.HTTP_201_CREATED)
def create_resident(
    payload: ResidentCreate,
    db: DbSession,
    settings: AppSettings,
    admin: AdminUser,
):
    phone = normalize_br_phone(payload.phone)
    if len(phone) < 10:
        raise HTTPException(status_code=400, detail="Número de WhatsApp inválido (informe DDD + número).")

    existing = db.scalar(select(Resident).where(Resident.phone == phone))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Já existe um morador cadastrado com este WhatsApp.")

    resident = Resident(
        name=payload.name.strip(),
        nickname=(payload.nickname or "").strip() or None,
        phone=phone,
        whatsapp_lid=payload.whatsapp_lid.strip() if payload.whatsapp_lid else None,
        pix_payer_aliases=payload.pix_payer_aliases.strip() if payload.pix_payer_aliases else None,
        active=payload.active,
    )
    db.add(resident)
    db.flush()
    record_audit(
        db,
        entity_type="resident",
        entity_id=resident.id,
        action="create_resident",
        actor=admin,
        after={"name": resident.name, "phone": resident.phone, "active": resident.active},
    )
    _sync_current_cycle_if_exists(db, settings)
    db.commit()
    db.refresh(resident)
    return resident


@router.patch("/{resident_id}", response_model=ResidentResponse)
def update_resident(
    resident_id: int,
    payload: ResidentUpdate,
    db: DbSession,
    settings: AppSettings,
    admin: AdminUser,
):
    resident = db.get(Resident, resident_id)
    if resident is None:
        raise HTTPException(status_code=404, detail="Morador não encontrado.")

    before = {"name": resident.name, "phone": resident.phone, "active": resident.active}

    if payload.name is not None:
        resident.name = payload.name.strip()
    if payload.nickname is not None:
        resident.nickname = payload.nickname.strip() or None
    if payload.phone is not None:
        phone = normalize_br_phone(payload.phone)
        if len(phone) < 10:
            raise HTTPException(status_code=400, detail="Número de WhatsApp inválido.")
        dup = db.scalar(select(Resident).where(Resident.phone == phone, Resident.id != resident.id))
        if dup is not None:
            raise HTTPException(status_code=409, detail="WhatsApp já cadastrado em outro morador.")
        resident.phone = phone
    if payload.whatsapp_lid is not None:
        resident.whatsapp_lid = payload.whatsapp_lid.strip() or None
    if payload.pix_payer_aliases is not None:
        resident.pix_payer_aliases = payload.pix_payer_aliases.strip() or None
    if payload.active is not None:
        resident.active = payload.active

    record_audit(
        db,
        entity_type="resident",
        entity_id=resident.id,
        action="update_resident",
        actor=admin,
        before=before,
        after={"name": resident.name, "phone": resident.phone, "active": resident.active},
    )
    _sync_current_cycle_if_exists(db, settings)
    db.commit()
    db.refresh(resident)
    return resident
