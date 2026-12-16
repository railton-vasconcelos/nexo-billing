"""Unit tests for dynamic billing calculations and post-division fee rules."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from backend.domain.billing import (
    calculate_day5_charge,
    calculate_energy_charge,
    previous_month,
)


def test_day5_default_8_residents_exact_calculation():
    calc = calculate_day5_charge(
        condo_amount=Decimal("600.00"),
        internet_amount=Decimal("100.00"),
        iptu_amount=Decimal("107.81"),
        rent_amount=Decimal("1400.00"),
        active_residents=8,
        billing_month="2026-12",
    )
    # 600 + 100 + 107.81 + 1400 = 2207.81
    # 2207.81 / 8 = 275.97625 -> 275.98
    # Pós-soma: 275.98 + 10.00 (fundo) + 7.00 (água) = 292.98
    assert calc.base_total == Decimal("2207.81")
    assert calc.base_share_per_resident == Decimal("275.98")
    assert calc.extra_fees_total == Decimal("17.00")
    assert calc.total_per_resident == Decimal("292.98")
    assert calc.reference_month == "2026-11"
    assert calc.due_date == date(2026, 12, 5)


@pytest.mark.parametrize(
    ("active_residents", "expected_base_share", "expected_total"),
    [
        (5, Decimal("441.56"), Decimal("458.56")),
        (6, Decimal("367.97"), Decimal("384.97")),
        (7, Decimal("315.40"), Decimal("332.40")),
        (9, Decimal("245.31"), Decimal("262.31")),
        (10, Decimal("220.78"), Decimal("237.78")),
    ],
)
def test_day5_dynamic_residents_always_adds_10_and_7_after_division(
    active_residents: int,
    expected_base_share: Decimal,
    expected_total: Decimal,
):
    calc = calculate_day5_charge(
        condo_amount=Decimal("600.00"),
        internet_amount=Decimal("100.00"),
        iptu_amount=Decimal("107.81"),
        rent_amount=Decimal("1400.00"),
        active_residents=active_residents,
        billing_month="2026-01",
    )
    assert calc.reference_month == "2025-12"
    assert calc.base_share_per_resident == expected_base_share
    assert calc.total_per_resident == expected_total
    # Prove 17.00 is added AFTER division (never divided by active_residents)
    assert calc.total_per_resident - calc.base_share_per_resident == Decimal("17.00")


def test_previous_month_year_rollover():
    assert previous_month("2026-01") == "2025-12"
    assert previous_month("2026-03") == "2026-02"


def test_energy_charge_calculation():
    calc = calculate_energy_charge(
        energy_total=Decimal("512.35"),
        active_residents=8,
        billing_month="2026-12",
    )
    assert calc.total_per_resident == Decimal("64.04")
    assert calc.due_date == date(2026, 12, 10)


def test_day5_includes_extra_apartment_expenses_before_division():
    calc = calculate_day5_charge(
        condo_amount=Decimal("600.00"),
        internet_amount=Decimal("100.00"),
        iptu_amount=Decimal("107.81"),
        rent_amount=Decimal("1400.00"),
        active_residents=8,
        billing_month="2026-12",
        extra_expenses_total=Decimal("57.00"),
    )
    # 2207.81 + 57.00 = 2264.81 / 8 = 283.10125 -> 283.10 + 17.00 = 300.10
    assert calc.extra_expenses_total == Decimal("57.00")
    assert calc.base_total == Decimal("2264.81")
    assert calc.base_share_per_resident == Decimal("283.10")
    assert calc.total_per_resident == Decimal("300.10")


def test_invalid_inputs_raise_value_error():
    with pytest.raises(ValueError):
        calculate_day5_charge(
            condo_amount=Decimal(600),
            internet_amount=Decimal(100),
            iptu_amount=Decimal(100),
            rent_amount=Decimal(1400),
            active_residents=0,
            billing_month="2026-12",
        )
    with pytest.raises(ValueError):
        calculate_energy_charge(
            energy_total=Decimal("-10.00"),
            active_residents=8,
            billing_month="2026-12",
        )
