"""Brazilian WhatsApp JID and phone normalization utilities."""

from __future__ import annotations

import re

DIGITS_RE = re.compile(r"\D+")


def is_group_jid(jid: str | None) -> bool:
    """Return True if a WhatsApp JID represents a group, broadcast, or status channel."""
    if not jid:
        return False
    lowered = jid.strip().lower()
    return (
        lowered.endswith("@g.us")
        or lowered.endswith("@broadcast")
        or lowered == "status@broadcast"
        or lowered.endswith("@newsletter")
    )


def is_lid_jid(jid: str | None) -> bool:
    if not jid:
        return False
    return jid.strip().lower().endswith("@lid")


def normalize_br_phone(raw: str | None) -> str:
    """Normalize a Brazilian phone number or WhatsApp JID to E.164 digits (e.g. 5585999998888)."""
    if not raw:
        return ""
    # Remove WhatsApp JID domain and device suffix (e.g., 5585999998888:12@s.whatsapp.net)
    local_part = raw.strip().split("@")[0].split(":")[0]
    digits = DIGITS_RE.sub("", local_part)
    if not digits:
        return ""
    digits = digits.removeprefix("00")
    if len(digits) in (10, 11) and not digits.startswith("55"):
        digits = "55" + digits
    return digits


def br_phone_variants(raw: str | None) -> set[str]:
    """Return both 12-digit and 13-digit BR variants (with and without the 9th digit)."""
    normalized = normalize_br_phone(raw)
    if not normalized:
        return set()
    variants = {normalized}
    if normalized.startswith("55"):
        if len(normalized) == 13 and normalized[4] == "9":
            # 55 + DD + 9 + 8 digits -> also add 55 + DD + 8 digits
            variants.add(normalized[:4] + normalized[5:])
        elif len(normalized) == 12:
            # 55 + DD + 8 digits -> also add 55 + DD + 9 + 8 digits
            variants.add(normalized[:4] + "9" + normalized[4:])
    return variants


def to_whatsapp_jid(phone: str) -> str:
    normalized = normalize_br_phone(phone)
    if not normalized:
        raise ValueError("Número de WhatsApp inválido.")
    return f"{normalized}@s.whatsapp.net"
