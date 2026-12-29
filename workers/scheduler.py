"""APScheduler entrypoint running Nexo daily and monthly jobs in America/Fortaleza."""

from __future__ import annotations

import logging
import signal
import sys
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from config.settings import Settings, get_settings
from config.units import DEFAULT_UNIT, UNIT_IDS, build_unit_settings, get_unit_settings
from workers.jobs import (
    bootstrap_worker_db,
    job_daily_backup,
    job_daily_enel_sync,
    job_daily_private_reminders,
    job_daily_rent_boleto,
    job_monthly_group_summary,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def build_scheduler(settings: Settings | None = None) -> BlockingScheduler:
    cfg = settings or get_settings()
    tz = ZoneInfo(cfg.app_timezone)
    scheduler = BlockingScheduler(timezone=tz)

    for unit_id in UNIT_IDS:
        unit = cfg if unit_id == DEFAULT_UNIT else build_unit_settings(unit_id, cfg)
        suffix = "" if unit_id == DEFAULT_UNIT else f"_{unit_id}"

        # Captura diária da fatura da Enel Ceará (Playwright headless)
        scheduler.add_job(
            job_daily_enel_sync,
            trigger=CronTrigger(hour=unit.enel_sync_hour, minute=unit.enel_sync_minute, timezone=tz),
            id=f"daily_enel_sync{suffix}",
            kwargs={"settings": unit},
            name="Captura diária Enel Ceará",
            replace_existing=True,
            misfire_grace_time=3600,
        )

        if unit.rent_boleto_enabled and unit.rent_site_cpf and unit.rent_site_password:
            scheduler.add_job(
                job_daily_rent_boleto,
                trigger=CronTrigger(hour=unit.enel_sync_hour, minute=unit.enel_sync_minute, timezone=tz),
                id=f"daily_rent_boleto{suffix}",
                kwargs={"settings": unit},
                name="Busca diária do boleto na imobiliária",
                replace_existing=True,
                misfire_grace_time=3600,
            )

        if unit.collection_enabled:
            # Resumo consolidado no grupo todo dia 1º
            scheduler.add_job(
                job_monthly_group_summary,
                trigger=CronTrigger(day=1, hour=unit.group_summary_hour, minute=unit.group_summary_minute, timezone=tz),
                id=f"monthly_group_summary{suffix}",
                kwargs={"settings": unit},
                name="Resumo mensal no grupo (dia 1º)",
                replace_existing=True,
                misfire_grace_time=3600,
            )

            # Cobrança diária no privado (verifica janelas dia 4-5+ e energia dia 9-10+ com idempotência)
            scheduler.add_job(
                job_daily_private_reminders,
                trigger=CronTrigger(
                    hour=unit.private_reminder_hour,
                    minute=unit.private_reminder_minute,
                    timezone=tz,
                ),
                id=f"daily_private_reminders{suffix}",
                kwargs={"settings": unit},
                name="Cobranças diárias no privado (pendentes)",
                replace_existing=True,
                misfire_grace_time=3600,
            )
        scheduler.add_job(
            job_daily_backup,
            trigger=CronTrigger(hour=3, minute=0, timezone=tz),
            id=f"daily_backup{suffix}",
            kwargs={"settings": unit},
            name="Backup diário do banco",
            replace_existing=True,
            misfire_grace_time=3600,
        )

    return scheduler


def main() -> None:
    cfg = get_settings()
    bootstrap_worker_db()
    for unit_id in UNIT_IDS:
        job_daily_backup(settings=get_unit_settings(unit_id))  # garante uma cópia sempre que o worker sobe
    scheduler = build_scheduler(cfg)

    def _shutdown(signum, _frame):
        logger.info("Recebido sinal %s; encerrando scheduler Nexo...", signum)
        scheduler.shutdown(wait=False)
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    logger.info(
        "Scheduler Nexo iniciado (tz=%s | Enel %02d:%02d | Grupo dia 1 %02d:%02d | Privado %02d:%02d)",
        cfg.app_timezone,
        cfg.enel_sync_hour,
        cfg.enel_sync_minute,
        cfg.group_summary_hour,
        cfg.group_summary_minute,
        cfg.private_reminder_hour,
        cfg.private_reminder_minute,
    )
    scheduler.start()


if __name__ == "__main__":
    main()
