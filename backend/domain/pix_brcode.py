"""Pix "copia e cola" (BR Code estático, padrão EMV do Banco Central)."""

from __future__ import annotations

import binascii
import unicodedata
from decimal import Decimal


def _field(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def _ascii(text: str, limit: int) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return plain.strip().upper()[:limit]


def build_pix_copy_paste(*, key: str, recipient: str, amount: Decimal, city: str = "FORTALEZA") -> str:
    """`key` precisa estar no formato do DICT: e-mail, CPF só dígitos, +55DDDNÚMERO ou chave aleatória."""
    payload = (
        _field("00", "01")
        + _field("26", _field("00", "br.gov.bcb.pix") + _field("01", key.strip()))
        + _field("52", "0000")
        + _field("53", "986")
        + _field("54", f"{amount:.2f}")
        + _field("58", "BR")
        + _field("59", _ascii(recipient, 25) or "RECEBEDOR")
        + _field("60", _ascii(city, 15))
        + _field("62", _field("05", "***"))
        + "6304"
    )
    return payload + f"{binascii.crc_hqx(payload.encode(), 0xFFFF):04X}"
