"""Evolution API webhook endpoint (private Pix receipts, fault-isolated)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from backend.api.deps import AppSettings, DbSession, verify_webhook_secret
from backend.services.webhook_service import process_evolution_webhook

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


@router.post("/evolution", dependencies=[Depends(verify_webhook_secret)])
def receive_evolution_webhook(
    payload: dict[str, Any],
    db: DbSession,
    settings: AppSettings,
):
    return process_evolution_webhook(db, settings=settings, payload=payload)
