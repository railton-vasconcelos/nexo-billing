"""Fault-isolated scheduled job functions for Enel Ceará sync and WhatsApp automation."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from backend.db.session import init_db, session_factory_for
from backend.integrations.enel_email import EnelEmailFetcher
from backend.integrations.evolution_client import EvolutionClient
from backend.integrations.imob_site import fetch_latest_boleto
from backend.services.cycle_service import get_or_create_cycle, run_enel_sync, today_in_tz
from backend.services.notification_service import (
    notify_admin,
    send_daily_private_reminders,
    send_monthly_group_summary,
)
from backend.services.rent_boleto_service import import_rent_boleto
from config.settings import Settings, get_settings

logger = logging.getLogger(__name__)


def _acquire_session(db_session: Session | None, cfg: Settings) -> tuple[Session, bool]:
    if db_session is not None:
        return db_session, False
    session = session_factory_for(cfg.database_url)()
    session.info["base_due_day"] = cfg.base_due_day
    return session, True


def job_daily_enel_sync(
    *,
    settings: Settings | None = None,
    db_session: Session | None = None,
    fetcher: EnelEmailFetcher | None = None,
    evolution: EvolutionClient | None = None,
    today: date | None = None,
) -> dict[str, object]:
    """Daily attempt to fetch Enel Ceará bill via IMAP email; logs failures safely for manual fallback."""
    cfg = settings or get_settings()
    effective_today = today or today_in_tz(cfg)
    billing_month = f"{effective_today.year:04d}-{effective_today.month:02d}"
    session, should_close = _acquire_session(db_session, cfg)
    try:
        log_entry, cycle = run_enel_sync(
            session,
            settings=cfg,
            billing_month=billing_month,
            fetcher=fetcher,
            evolution=evolution,
            actor="worker_enel",
        )
        logger.info(
            "[worker:enel] %s -> status=%s reason=%s",
            billing_month,
            log_entry.status,
            log_entry.reason,
        )
        if log_entry.status in ("auth_error", "email_error", "pdf_error"):
            notify_admin(
                session,
                settings=cfg,
                cycle_id=cycle.id,
                today=effective_today,
                evolution=evolution,
                dedup_key=f"enel_alert:{billing_month}:{effective_today.isoformat()}",
                text=(
                    f"⚡ *Alerta Enel Ceará ({billing_month})*\n"
                    f"Status: `{log_entry.status}`\n"
                    f"Motivo: {log_entry.reason}\n"
                    f"Você pode enviar o PDF da fatura no painel web ou aqui no privado."
                ),
            )
        return {
            "status": log_entry.status,
            "billing_month": billing_month,
            "amount": str(log_entry.amount_found) if log_entry.amount_found is not None else None,
            "reason": log_entry.reason,
        }
    except Exception as exc:
        logger.exception("[worker:enel] Erro isolado durante job diário.")
        session.rollback()
        return {"status": "error_isolated", "reason": str(exc)}
    finally:
        if should_close:
            session.close()


def job_daily_rent_boleto(
    *,
    settings: Settings | None = None,
    db_session: Session | None = None,
    evolution: EvolutionClient | None = None,
) -> dict[str, object]:
    """Fetch the newest rent boleto from the agency site; a known one is neither relaunched nor resent."""
    cfg = settings or get_settings()
    session, should_close = _acquire_session(db_session, cfg)
    try:
        try:
            pdf_bytes, filename = fetch_latest_boleto(cfg)
            outcome = import_rent_boleto(
                session,
                settings=cfg,
                pdf_bytes=pdf_bytes,
                filename=filename,
                evolution=evolution,
                actor="worker_rent_boleto",
                reapply=False,
            )
        except Exception as exc:
            logger.exception("[worker:rent_boleto] Erro ao buscar o boleto.")
            session.rollback()
            outcome = {"status": "error", "reason": str(exc)}
        logger.info("[worker:rent_boleto] %s", outcome)
        if outcome["status"] == "error":
            today = today_in_tz(cfg)
            cycle = get_or_create_cycle(session, cfg, f"{today.year:04d}-{today.month:02d}")
            notify_admin(
                session,
                settings=cfg,
                cycle_id=cycle.id,
                today=today,
                evolution=evolution,
                dedup_key=f"rent_boleto_alert:{today.isoformat()}",
                text=(
                    f"🏠 *Não consegui pegar o boleto na imobiliária*\n{outcome['reason']}\n"
                    "Dá pra enviar o PDF no painel ou aqui no privado."
                ),
            )
        return outcome
    finally:
        if should_close:
            session.close()


def job_monthly_group_summary(
    *,
    settings: Settings | None = None,
    db_session: Session | None = None,
    evolution: EvolutionClient | None = None,
    today: date | None = None,
) -> dict[str, object]:
    """Send monthly billing summary in WhatsApp group on the 1st of every month."""
    cfg = settings or get_settings()
    session, should_close = _acquire_session(db_session, cfg)
    try:
        result = send_monthly_group_summary(
            session,
            settings=cfg,
            today=today,
            evolution=evolution,
            force=False,
        )
        logger.info("[worker:group_summary] resultado=%s", result)
        return result
    except Exception as exc:
        logger.exception("[worker:group_summary] Erro isolado ao enviar resumo mensal.")
        session.rollback()
        return {"status": "error_isolated", "reason": str(exc)}
    finally:
        if should_close:
            session.close()


def job_daily_private_reminders(
    *,
    settings: Settings | None = None,
    db_session: Session | None = None,
    evolution: EvolutionClient | None = None,
    today: date | None = None,
) -> dict[str, object]:
    """Send 1x/day private WhatsApp reminders to pending residents in active windows (4-5+, 9-10+)."""
    cfg = settings or get_settings()
    session, should_close = _acquire_session(db_session, cfg)
    try:
        counts = send_daily_private_reminders(
            session,
            settings=cfg,
            today=today,
            evolution=evolution,
        )
        logger.info("[worker:private_reminders] resultado=%s", counts)
        return counts
    except Exception as exc:
        logger.exception("[worker:private_reminders] Erro isolado nas cobranças diárias.")
        session.rollback()
        return {"status": "error_isolated", "reason": str(exc)}
    finally:
        if should_close:
            session.close()


def job_daily_backup(
    *, settings: Settings | None = None, today: date | None = None, keep: int = 14
) -> dict[str, object]:
    """Copy the SQLite database to <db dir>/backups, keeping the newest `keep` files."""
    cfg = settings or get_settings()
    source = Path(cfg.database_url.removeprefix("sqlite:///"))
    if not cfg.database_url.startswith("sqlite:///") or not source.is_file():
        return {"status": "skipped", "reason": "Banco não é um arquivo SQLite."}
    # shortcut: cópia no mesmo disco, mandar pra fora (nuvem/outro PC) quando for pra VPS
    folder = source.parent / "backups"
    target = folder / f"{source.stem}-{(today or today_in_tz(cfg)).isoformat()}.db"
    partial = target.with_suffix(".tmp")
    try:
        folder.mkdir(exist_ok=True)
        with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(partial)) as dst:
            src.backup(dst)
        partial.replace(target)
        for old in sorted(folder.glob(f"{source.stem}-*.db"))[:-keep]:
            old.unlink()
    except Exception as exc:
        logger.exception("[worker:backup] Erro ao copiar o banco.")
        partial.unlink(missing_ok=True)
        return {"status": "error_isolated", "reason": str(exc)}
    logger.info("[worker:backup] salvo em %s", target)
    return {"status": "ok", "file": str(target)}


def bootstrap_worker_db() -> None:
    init_db()
