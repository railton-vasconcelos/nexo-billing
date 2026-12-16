"""Operational logs endpoints (notifications, Enel Ceará sync, audit trail)."""

from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import select

from backend.api.deps import AdminUser, DbSession
from backend.db.models import AuditLog, EnelSyncLog, NotificationLog
from backend.schemas import AuditLogResponse, EnelSyncLogResponse, NotificationLogResponse

router = APIRouter(prefix="/api/logs", tags=["logs"])


@router.get("/notifications", response_model=list[NotificationLogResponse])
def list_notification_logs(
    db: DbSession,
    _admin: AdminUser,
    limit: int = Query(default=100, ge=1, le=300),
):
    logs = db.scalars(
        select(NotificationLog).order_by(NotificationLog.created_at.desc()).limit(limit)
    ).all()
    return [NotificationLogResponse.model_validate(item) for item in logs]


@router.get("/enel", response_model=list[EnelSyncLogResponse])
def list_enel_logs(
    db: DbSession,
    _admin: AdminUser,
    limit: int = Query(default=50, ge=1, le=200),
):
    logs = db.scalars(
        select(EnelSyncLog).order_by(EnelSyncLog.created_at.desc()).limit(limit)
    ).all()
    return [EnelSyncLogResponse.model_validate(item) for item in logs]


@router.get("/audit", response_model=list[AuditLogResponse])
def list_audit_logs(
    db: DbSession,
    _admin: AdminUser,
    limit: int = Query(default=100, ge=1, le=300),
):
    logs = db.scalars(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    ).all()
    return [AuditLogResponse.model_validate(item) for item in logs]
