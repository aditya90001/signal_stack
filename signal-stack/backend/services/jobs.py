import asyncio
import logging
from uuid import UUID

from backend.db import SessionLocal
from backend.models import Failure, utc_now
from backend.services.analysis import analyze_company_documents
from backend.services.audit import run_audit
from backend.services.brief import generate_brief
from backend.services.crawler import execute_crawl_run


LOGGER = logging.getLogger(__name__)


def record_failure(company_id: UUID | None, job: str, exc: BaseException) -> None:
    with SessionLocal() as session:
        session.add(
            Failure(
                company_id=company_id,
                job=job,
                error=f"{type(exc).__name__}: {exc}",
            )
        )
        session.commit()


async def weekly_job(company_id: UUID) -> dict[str, object]:
    try:
        with SessionLocal() as session:
            run = __import__(
                "backend.models",
                fromlist=["CrawlRun"],
            ).CrawlRun(
                company_id=company_id,
                run_type="weekly",
                status="queued",
                sources_checked=0,
                new_docs=0,
                errors=[],
            )
            session.add(run)
            session.commit()
            session.refresh(run)
            run_id = run.id
        await asyncio.to_thread(execute_crawl_run, company_id, run_id)
        with SessionLocal() as session:
            analysis = await analyze_company_documents(session, company_id)
            brief = generate_brief(session, company_id)
            return {
                "status": "completed",
                "crawl_run_id": str(run_id),
                "brief_id": str(brief.id),
                "analysis": analysis,
            }
    except BaseException as exc:
        LOGGER.exception("Weekly job failed for company %s", company_id)
        record_failure(company_id, "weekly", exc)
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}


async def monthly_job(company_id: UUID) -> dict[str, object]:
    try:
        with SessionLocal() as session:
            report = run_audit(session, company_id)
            return {
                "status": "completed",
                "audit_report_id": str(report.id),
            }
    except BaseException as exc:
        LOGGER.exception("Monthly job failed for company %s", company_id)
        record_failure(company_id, "monthly", exc)
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
