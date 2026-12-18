"""Picks which apartment unit an incoming WhatsApp message belongs to."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select

from backend.db.models import Charge
from backend.db.session import session_factory_for
from backend.domain.phone import br_phone_variants
from backend.integrations.enel_email import looks_like_enel_invoice_pdf, unlock_and_extract_enel_pdf
from backend.integrations.evolution_client import EvolutionClient
from backend.integrations.pix_extractor import LocalPixExtractor
from backend.integrations.rent_boleto import looks_like_rent_boleto
from backend.services.webhook_service import (
    _detect_media_and_extract,
    _extract_message_entries,
    _extract_sender_identifiers,
    _find_resident_by_whatsapp,
    process_evolution_webhook,
)
from config.settings import Settings
from config.units import DEFAULT_UNIT, UNIT_IDS, build_unit_settings

logger = logging.getLogger(__name__)


def _unit_for_entry(entry: dict[str, Any], units: dict[str, Settings]) -> str:
    """Unit where the sender lives (preferring one with open charges), else the default."""
    _, phone, lid = _extract_sender_identifiers(entry)
    registered: list[str] = []
    for unit_id, settings in units.items():
        with session_factory_for(settings.database_url)() as session:
            resident = _find_resident_by_whatsapp(session, phone=phone, lid=lid)
            if resident is None:
                continue
            open_charge = session.scalar(
                select(Charge.id).where(Charge.resident_id == resident.id, Charge.status != "pago")
            )
        if open_charge is not None:
            return unit_id
        registered.append(unit_id)
    return registered[0] if registered else DEFAULT_UNIT


def _enel_unit(entry: dict[str, Any], base: Settings, units: dict[str, Settings]) -> str | None:
    """Admin forwarding an Enel bill: the UC printed on it decides the unit."""
    if "documentMessage" not in (entry.get("message") or {}):
        return None
    _, phone, _ = _extract_sender_identifiers(entry)
    if not br_phone_variants(phone) & br_phone_variants(base.evolution_admin_phone):
        return None
    try:
        _, raw, _, _ = _detect_media_and_extract(
            entry=entry, evolution=EvolutionClient(base), extractor=LocalPixExtractor()
        )
        text, _, _ = unlock_and_extract_enel_pdf(raw, password=base.enel_pdf_password)
        if looks_like_rent_boleto(text):
            return next((u for u, s in units.items() if s.rent_boleto_enabled), DEFAULT_UNIT)
        if not looks_like_enel_invoice_pdf(text):
            return None
    except Exception:
        logger.debug("Documento do admin não pôde ser lido como fatura Enel.", exc_info=True)
        return None
    for unit_id, settings in units.items():
        codes = (settings.enel_uc, settings.enel_client_number)
        if any(code and code in text for code in codes):
            return unit_id
    return DEFAULT_UNIT


def route_evolution_webhook(base: Settings, payload: dict[str, Any], default_db) -> dict[str, Any]:
    entries = _extract_message_entries(payload)
    units = {u: build_unit_settings(u, base) for u in UNIT_IDS}
    results: list[dict[str, Any]] = []
    for entry in entries:
        unit_id = _enel_unit(entry, base, units) or _unit_for_entry(entry, units)
        single = {**payload, "data": entry}
        settings = units[unit_id]
        if unit_id == DEFAULT_UNIT:
            res = process_evolution_webhook(default_db, settings=settings, payload=single)
        else:
            with session_factory_for(settings.database_url)() as session:
                session.info["base_due_day"] = settings.base_due_day
                res = process_evolution_webhook(session, settings=settings, payload=single)
        results.extend(res.get("results") or [res])
    if not entries:
        return process_evolution_webhook(default_db, settings=base, payload=payload)
    return {"status": "processed", "results": results}
