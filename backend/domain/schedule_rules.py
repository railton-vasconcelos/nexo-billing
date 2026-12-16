"""Pure scheduling window rules for AP132 automated WhatsApp messaging."""

from __future__ import annotations

from datetime import date, timedelta


def should_send_group_summary(today: date) -> bool:
    """Monthly group summary runs only on the 1st of each month."""
    return today.day == 1


def reminder_window_start(charge_type: str, due_date: date) -> date:
    """Return the first date private reminders should be sent for a charge.

    - dia_5: starts on day 4 (covers days 4 and 5, plus overdue if enabled)
    - energia_dia_10: starts on day 9 (covers days 9 and 10, plus overdue if enabled)
    """
    if charge_type == "dia_5":
        return date(due_date.year, due_date.month, 4)
    if charge_type == "energia_dia_10":
        return date(due_date.year, due_date.month, 9)
    return due_date - timedelta(days=1)


def is_in_reminder_window(
    *,
    charge_type: str,
    due_date: date,
    today: date,
    continue_after_due: bool = True,
    max_days_overdue: int = 25,
) -> bool:
    """Check whether `today` falls inside the allowed private reminder window."""
    start = reminder_window_start(charge_type, due_date)
    if today < start:
        return False

    base_due = due_date
    if charge_type == "dia_5":
        base_due = max(due_date, date(due_date.year, due_date.month, 5))
    elif charge_type == "energia_dia_10":
        base_due = max(due_date, date(due_date.year, due_date.month, 10))

    if today <= base_due:
        return True

    if not continue_after_due:
        return False

    overdue_days = (today - base_due).days
    return overdue_days <= max_days_overdue


def should_send_private_reminder(
    *,
    charge_status: str,
    charge_type: str,
    due_date: date,
    today: date,
    already_sent_today: bool,
    continue_after_due: bool = True,
    max_days_overdue: int = 25,
    notify_on_em_analise: bool = False,
) -> bool:
    """Determine if a private reminder should be dispatched for a single charge.

    Guarantees:
      - Immediate stop as soon as status == 'pago' (OK).
      - Daily idempotency when already_sent_today is True.
      - Respects day 4-5+ (dia_5) and day 9-10+ (energia_dia_10) windows.
    """
    if charge_status == "pago":
        return False
    if already_sent_today:
        return False
    if charge_status == "em_analise" and not notify_on_em_analise:
        return False

    return is_in_reminder_window(
        charge_type=charge_type,
        due_date=due_date,
        today=today,
        continue_after_due=continue_after_due,
        max_days_overdue=max_days_overdue,
    )
