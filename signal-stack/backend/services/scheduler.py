from datetime import time
from uuid import UUID

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from backend.db import SessionLocal
from backend.models import CompanySettings
from backend.services.jobs import monthly_job, weekly_job


scheduler = AsyncIOScheduler(timezone="UTC")


def configure_scheduler() -> None:
    with SessionLocal() as session:
        settings_rows = list(session.scalars(select(CompanySettings)))
    for setting in settings_rows:
        _schedule_company(setting)
    if not scheduler.running:
        scheduler.start()


def _schedule_company(setting: CompanySettings) -> None:
    try:
        brief_time = setting.brief_time or time(8, 0)
        timezone_name = setting.timezone or "UTC"
        weekly_id = f"weekly-{setting.company_id}"
        monthly_id = f"monthly-{setting.company_id}"
        scheduler.add_job(
            weekly_job,
            CronTrigger(
                day_of_week=setting.brief_day,
                hour=brief_time.hour,
                minute=brief_time.minute,
                timezone=timezone_name,
            ),
            args=[setting.company_id],
            id=weekly_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            monthly_job,
            CronTrigger(
                day=1,
                hour=3,
                timezone=timezone_name,
            ),
            args=[setting.company_id],
            id=monthly_id,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
    except Exception:
        return


def schedule_test_job(company_id: UUID, run_at: object) -> str:
    job_id = f"test-{company_id}-{str(run_at).replace(':', '').replace(' ', '-')}"
    scheduler.add_job(
        weekly_job,
        "date",
        run_date=run_at,
        args=[company_id],
        id=job_id,
        replace_existing=True,
        max_instances=1,
    )
    return job_id


def shutdown_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
