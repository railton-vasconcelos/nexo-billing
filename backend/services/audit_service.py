"""Audit logging helper for financial and status changes."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from backend.db.models import AuditLog


def _serialize(data: Any) -> str | None:
    if data is None:
        return None
    return json.dumps(data, ensure_ascii=False, default=str)


def record_audit(
    db: Session,
    *,
    entity_type: str,
    entity_id: int,
    action: str,
    actor: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    note: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor=actor,
        before_json=_serialize(before),
        after_json=_serialize(after),
        note=note,
    )
    db.add(entry)
    return entry
