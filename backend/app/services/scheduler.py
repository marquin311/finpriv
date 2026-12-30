import asyncio
import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models.investments import PluggyItem
from app.models.user import User
from app.services.notifications import evaluate_and_dispatch_alerts
from app.services.pluggy import PluggyService

logger = logging.getLogger("finpriv.scheduler")

_scheduler: BackgroundScheduler | None = None


def run_daily_alerts_job() -> None:
    db = SessionLocal()
    try:
        users = list(db.scalars(select(User).where(User.is_active.is_(True))).all())
        for u in users:
            res = evaluate_and_dispatch_alerts(db, u.id, send_push=True)
            logger.info("Alerts evaluated user=%s created=%s push_sent=%s", u.id, res["created"], res["push_sent"])
    except Exception:
        logger.exception("Error during scheduled alerts evaluation")
    finally:
        db.close()


def run_daily_pluggy_sync() -> None:
    service = PluggyService()
    if not service.is_configured():
        logger.info("Daily Pluggy sync skipped: credentials not configured.")
        return

    db = SessionLocal()
    try:
        stored_items = list(db.scalars(select(PluggyItem)).all())
        item_targets: dict[str, int | None] = {pi.item_id: pi.user_id for pi in stored_items}
        for env_item_id in settings.pluggy_item_id_list:
            item_targets.setdefault(env_item_id, None)

        if not item_targets:
            logger.info("Daily Pluggy sync skipped: no connected items found.")
            return

        for item_id, user_id in item_targets.items():
            result = asyncio.run(service.sync_item(db, item_id, user_id=user_id))
            logger.info("Pluggy sync item=%s result=%s", item_id, result)
    except Exception:
        logger.exception("Error during scheduled Pluggy sync")
    finally:
        db.close()
    run_daily_alerts_job()


def start_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return
    _scheduler = BackgroundScheduler(timezone="America/Sao_Paulo")
    _scheduler.add_job(
        run_daily_pluggy_sync,
        trigger=CronTrigger(hour=settings.pluggy_sync_hour, minute=settings.pluggy_sync_minute),
        id="daily_pluggy_sync",
        replace_existing=True,
    )
    _scheduler.add_job(
        run_daily_alerts_job,
        trigger=CronTrigger(hour=9, minute=0),
        id="daily_alerts_job",
        replace_existing=True,
    )
    _scheduler.start()
    logger.info(
        "APScheduler started: daily Pluggy sync at %02d:%02d",
        settings.pluggy_sync_hour,
        settings.pluggy_sync_minute,
    )


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        _scheduler = None
