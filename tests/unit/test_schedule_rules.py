"""Unit tests for day 1, day 4-5+, day 9-10+ windows and immediate stop on OK."""

from __future__ import annotations

from datetime import date

from backend.domain.schedule_rules import (
    should_send_group_summary,
    should_send_private_reminder,
)


def test_group_summary_runs_only_on_day_1():
    assert should_send_group_summary(date(2026, 12, 1)) is True
    assert should_send_group_summary(date(2026, 12, 2)) is False
    assert should_send_group_summary(date(2026, 12, 5)) is False


def test_day5_reminder_window_and_immediate_stop_after_ok():
    due = date(2026, 12, 5)

    # Days 1-3: outside window
    for day in (1, 2, 3):
        assert (
            should_send_private_reminder(
                charge_status="pendente",
                charge_type="dia_5",
                due_date=due,
                today=date(2026, 12, day),
                already_sent_today=False,
            )
            is False
        )

    # Days 4, 5, and overdue day 7: inside window
    for day in (4, 5, 7):
        assert (
            should_send_private_reminder(
                charge_status="pendente",
                charge_type="dia_5",
                due_date=due,
                today=date(2026, 12, day),
                already_sent_today=False,
            )
            is True
        )

    # Immediate stop once marked OK (pago)
    assert (
        should_send_private_reminder(
            charge_status="pago",
            charge_type="dia_5",
            due_date=due,
            today=date(2026, 12, 4),
            already_sent_today=False,
        )
        is False
    )

    # Idempotency: already sent today
    assert (
        should_send_private_reminder(
            charge_status="pendente",
            charge_type="dia_5",
            due_date=due,
            today=date(2026, 12, 4),
            already_sent_today=True,
        )
        is False
    )


def test_energy_day10_reminder_window():
    due = date(2026, 12, 10)
    assert (
        should_send_private_reminder(
            charge_status="pendente",
            charge_type="energia_dia_10",
            due_date=due,
            today=date(2026, 12, 8),
            already_sent_today=False,
        )
        is False
    )
    assert (
        should_send_private_reminder(
            charge_status="pendente",
            charge_type="energia_dia_10",
            due_date=due,
            today=date(2026, 12, 9),
            already_sent_today=False,
        )
        is True
    )
    assert (
        should_send_private_reminder(
            charge_status="pendente",
            charge_type="energia_dia_10",
            due_date=due,
            today=date(2026, 12, 10),
            already_sent_today=False,
        )
        is True
    )
    assert (
        should_send_private_reminder(
            charge_status="pago",
            charge_type="energia_dia_10",
            due_date=due,
            today=date(2026, 12, 10),
            already_sent_today=False,
        )
        is False
    )
