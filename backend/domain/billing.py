"""Pure financial calculation rules for Nexo monthly billing cycles."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

TWO_PLACES = Decimal("0.01")


def quantize_money(value: Decimal | int | str) -> Decimal:
    """Round monetary amounts cleanly using HALF_UP to 2 decimal places."""
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return dec.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def parse_billing_month(billing_month: str) -> tuple[int, int]:
    """Parse YYYY-MM string into (year, month) integers."""
    parts = billing_month.strip().split("-")
    if len(parts) != 2:
        raise ValueError(f"Competência inválida '{billing_month}'. Use formato YYYY-MM.")
    year, month = int(parts[0]), int(parts[1])
    if not (2000 <= year <= 2100 and 1 <= month <= 12):
        raise ValueError(f"Competência fora do intervalo válido: '{billing_month}'.")
    return year, month


def previous_month(billing_month: str) -> str:
    """Return the previous calendar month in YYYY-MM format (reference month for day-5 cycle)."""
    year, month = parse_billing_month(billing_month)
    if month == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month - 1:02d}"


def current_billing_month(today: date) -> str:
    return f"{today.year:04d}-{today.month:02d}"


@dataclass(frozen=True)
class Day5Calculation:
    billing_month: str
    reference_month: str
    base_total: Decimal
    extra_expenses_total: Decimal
    active_residents: int
    base_share_per_resident: Decimal
    apartment_fund_fee: Decimal
    water_fee: Decimal
    extra_fees_total: Decimal
    total_per_resident: Decimal
    due_date: date


@dataclass(frozen=True)
class EnergyCalculation:
    billing_month: str
    energy_total: Decimal
    active_residents: int
    total_per_resident: Decimal
    due_date: date


def pix_split(
    *, base_total: Decimal, internet_amount: Decimal, energy_amount: Decimal | None, active_residents: int
) -> tuple[Decimal, Decimal]:
    """Per resident, when there are two Pix keys: (rent bills, internet + energy)."""
    rent = quantize_money((base_total - internet_amount) / active_residents)
    utilities = quantize_money(internet_amount / active_residents)
    if energy_amount is not None:
        utilities += quantize_money(energy_amount / active_residents)
    return rent, utilities


def calculate_day5_charge(
    *,
    condo_amount: Decimal,
    internet_amount: Decimal,
    iptu_amount: Decimal,
    rent_amount: Decimal,
    active_residents: int,
    billing_month: str,
    water_bill_amount: Decimal = Decimal("0.00"),
    bank_fee_amount: Decimal = Decimal("0.00"),
    apartment_fund_fee: Decimal = Decimal("10.00"),
    water_fee: Decimal = Decimal("7.00"),
    extra_expenses_total: Decimal = Decimal("0.00"),
    due_day: int = 5,
) -> Day5Calculation:
    """Calculate the day-5 installment per active resident.

    Rule:
      1. Sum editable base expenses (condo + internet + IPTU + rent + water bill + bank fee + extras).
      2. Divide equally among active residents (ROUND_HALF_UP to cents).
      3. AFTER division, add apartment fund fee (R$ 10.00) + water fee (R$ 7.00).
    """
    if active_residents <= 0:
        raise ValueError("É necessário ao menos 1 morador ativo para calcular o rateio.")

    values = [
        condo_amount,
        internet_amount,
        iptu_amount,
        rent_amount,
        water_bill_amount,
        bank_fee_amount,
        apartment_fund_fee,
        water_fee,
        extra_expenses_total,
    ]
    if any(Decimal(str(v)) < Decimal("0.00") for v in values):
        raise ValueError("Valores monetários do rateio não podem ser negativos.")

    year, month = parse_billing_month(billing_month)
    condo = quantize_money(condo_amount)
    internet = quantize_money(internet_amount)
    iptu = quantize_money(iptu_amount)
    rent = quantize_money(rent_amount)
    water_bill = quantize_money(water_bill_amount)
    bank_fee = quantize_money(bank_fee_amount)
    extras = quantize_money(extra_expenses_total)
    fund = quantize_money(apartment_fund_fee)
    water = quantize_money(water_fee)

    base_total = quantize_money(condo + internet + iptu + rent + water_bill + bank_fee + extras)
    base_share = quantize_money(base_total / Decimal(active_residents))
    extra_fees = quantize_money(fund + water)
    total_per_resident = quantize_money(base_share + extra_fees)

    return Day5Calculation(
        billing_month=billing_month,
        reference_month=previous_month(billing_month),
        base_total=base_total,
        extra_expenses_total=extras,
        active_residents=active_residents,
        base_share_per_resident=base_share,
        apartment_fund_fee=fund,
        water_fee=water,
        extra_fees_total=extra_fees,
        total_per_resident=total_per_resident,
        due_date=date(year, month, due_day),
    )


def calculate_energy_charge(
    *,
    energy_total: Decimal,
    active_residents: int,
    billing_month: str,
    due_date: date | None = None,
) -> EnergyCalculation:
    """Calculate the day-10 energy installment split equally among active residents."""
    if active_residents <= 0:
        raise ValueError("É necessário ao menos 1 morador ativo para calcular o rateio de energia.")

    total = quantize_money(energy_total)
    if total < Decimal("0.00"):
        raise ValueError("O valor da energia não pode ser negativo.")

    year, month = parse_billing_month(billing_month)
    effective_due_date = due_date or date(year, month, 10)
    per_resident = quantize_money(total / Decimal(active_residents))

    return EnergyCalculation(
        billing_month=billing_month,
        energy_total=total,
        active_residents=active_residents,
        total_per_resident=per_resident,
        due_date=effective_due_date,
    )
