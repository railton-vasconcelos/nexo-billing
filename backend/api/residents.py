"""Residents management endpoints (dynamic active/inactive roster)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from backend.api.deps import AdminUser, AppSettings, DbSession
from backend.db.models import BillingCycle, Resident
from backend.domain.billing import current_billing_month, previous_month
from backend.domain.phone import normalize_br_phone
from backend.schemas import ResidentCreate, ResidentResponse, ResidentUpdate
from backend.services.audit_service import record_audit
from backend.services.cycle_service import sync_cycle_charges, today_in_tz

router = APIRouter(prefix="/api/residents", tags=["residents"])


def _current_month(settings: AppSettings) -> str:
    return current_billing_month(today_in_tz(settings))


def _sync_open_cycles(db: DbSession, settings: AppSettings) -> None:
    """Recalcula só o ciclo atual e os futuros já criados; meses anteriores ficam como estão."""
    cycles = db.scalars(
        select(BillingCycle).where(BillingCycle.billing_month >= _current_month(settings))
    ).all()
    for cycle in cycles:
        sync_cycle_charges(db, cycle)


def _to_response(resident: Resident, month: str) -> ResidentResponse:
    return ResidentResponse.model_validate(resident).model_copy(
        update={"active": resident.is_active_in(month)}
    )


def _audit_state(resident: Resident) -> dict[str, object]:
    return {
        "name": resident.name,
        "phone": resident.phone,
        "active": resident.active,
        "active_until": resident.active_until,
    }


@router.get("", response_model=list[ResidentResponse])
def list_residents(db: DbSession, settings: AppSettings, _admin: AdminUser):
    month = _current_month(settings)
    residents = db.scalars(select(Resident).order_by(Resident.name.asc())).all()
    items = [_to_response(r, month) for r in residents]
    items.sort(key=lambda r: not r.active)
    return items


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
        after=_audit_state(resident),
    )
    _sync_open_cycles(db, settings)
    db.commit()
    db.refresh(resident)
    return _to_response(resident, _current_month(settings))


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

    before = _audit_state(resident)
    current_month = _current_month(settings)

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

    if payload.active_until is not None:
        # Saída agendada: continua nos ciclos até active_until e sai dos seguintes.
        earliest = previous_month(current_month)
        if payload.active_until < earliest:
            raise HTTPException(
                status_code=400,
                detail=f"O último mês não pode ser anterior a {earliest}: meses passados não são alterados.",
            )
        resident.active = False
        resident.active_until = payload.active_until
    elif payload.active is True:
        resident.active = True
        resident.active_until = None
    elif payload.active is False:
        # Sem mês informado: sai já da competência atual (comportamento antigo), mas fica
        # registrado até quando entrou, para não sumir dos ciclos anteriores.
        resident.active = False
        if resident.active_until is None or resident.active_until >= current_month:
            resident.active_until = previous_month(current_month)

    record_audit(
        db,
        entity_type="resident",
        entity_id=resident.id,
        action="update_resident",
        actor=admin,
        before=before,
        after=_audit_state(resident),
    )
    _sync_open_cycles(db, settings)
    db.commit()
    db.refresh(resident)
    return _to_response(resident, current_month)
