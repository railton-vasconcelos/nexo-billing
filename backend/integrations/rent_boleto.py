"""Reads the rent boleto PDF sent by the real-estate agency (Recibo de Cobrança + ficha Itaú)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from backend.domain.billing import quantize_money

_MONEY = r"(\d{1,3}(?:\.\d{3})*,\d{2})"
ITEM_RE = re.compile(rf"\(([+-])\)\s*(.+?)\s+(\d{{2}})/(\d{{4}})\s+{_MONEY}")
TOTAL_RE = re.compile(rf"Total \(R\$\)\s*R\$\s*{_MONEY}")
DUE_RE = re.compile(r"Vencimento\s+(\d{2})/(\d{2})/(\d{4})")
NUMBER_RE = re.compile(r"N[úu]mero\s+(\d+)")
# Linha digitável de boleto bancário: 5.5 5.6 5.6 1 14
LINE_RE = re.compile(r"(\d{5})\.(\d{5})\s+(\d{5})\.(\d{6})\s+(\d{5})\.(\d{6})\s+(\d)\s+(\d{14})")
PIX_RE = re.compile(r"000201\S+?6304[0-9A-Fa-f]{4}")


def _money(raw: str) -> Decimal:
    return quantize_money(Decimal(raw.replace(".", "").replace(",", ".")))


@dataclass(frozen=True)
class BoletoItem:
    description: str
    amount: Decimal  # negativo para descontos


@dataclass(frozen=True)
class RentBoleto:
    number: str
    billing_month: str
    due_date: date
    total: Decimal
    items: list[BoletoItem] = field(default_factory=list)
    barcode_line: str | None = None
    pix_code: str | None = None

    @property
    def payment_code(self) -> str | None:
        """Pix copia e cola quando existir; senão a linha digitável."""
        return self.pix_code or self.barcode_line


def looks_like_rent_boleto(text: str) -> bool:
    low = (text or "").lower()
    return "recibo de cobran" in low and "aluguel" in low


def parse_rent_boleto(text: str) -> RentBoleto:
    """Raise ValueError when the boleto can't be read with certainty."""
    if not looks_like_rent_boleto(text):
        raise ValueError("O PDF não parece um boleto de aluguel da imobiliária.")

    items: list[BoletoItem] = []
    months: set[str] = set()
    for sign, desc, month, year, value in ITEM_RE.findall(text):
        amount = _money(value)
        items.append(BoletoItem(" ".join(desc.split()).capitalize(), -amount if sign == "-" else amount))
        months.add(f"{year}-{month}")
    if not items:
        raise ValueError("Nenhum lançamento encontrado no boleto.")
    if len(months) != 1:
        raise ValueError(f"Lançamentos de meses diferentes no mesmo boleto: {sorted(months)}.")

    items_sum = quantize_money(sum((i.amount for i in items), Decimal("0")))
    total_m = TOTAL_RE.search(text)
    total = _money(total_m.group(1)) if total_m else items_sum
    # Não lança valor que não fecha: melhor parar que cobrar errado.
    if total != items_sum:
        raise ValueError(f"Soma dos lançamentos (R$ {items_sum}) não bate com o total do boleto (R$ {total}).")

    due_m = DUE_RE.search(text)
    if not due_m:
        raise ValueError("Vencimento não encontrado no boleto.")
    dd, mm, yyyy = (int(g) for g in due_m.groups())

    number_m = NUMBER_RE.search(text)
    line_m = LINE_RE.search(text)
    pix_m = PIX_RE.search(re.sub(r"\s+", "", text))
    return RentBoleto(
        number=number_m.group(1) if number_m else f"{yyyy}{mm:02d}",
        billing_month=months.pop(),
        due_date=date(yyyy, mm, dd),
        total=total,
        items=items,
        barcode_line="".join(line_m.groups()) if line_m else None,
        pix_code=pix_m.group(0) if pix_m else None,
    )
