from collections.abc import Generator
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import SessionLocal
from backend.models import Company, CrawlRun, Source, SourceCheck
from backend.schemas import CrawlRunRead, CrawlStartResponse, SourceCheckRead
from backend.services.crawler import execute_crawl_run


router = APIRouter(tags=["crawls"])


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@router.post(
    "/companies/{company_id}/crawls",
    response_model=CrawlStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_crawl(
    company_id: UUID,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_db),
) -> CrawlStartResponse:
    if session.get(Company, company_id) is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    run = CrawlRun(
        company_id=company_id,
        run_type="manual",
        status="queued",
        sources_checked=0,
        new_docs=0,
        errors=[],
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    background_tasks.add_task(execute_crawl_run, company_id, run.id)
    return CrawlStartResponse(run_id=run.id, status=run.status)


@router.get(
    "/companies/{company_id}/crawls",
    response_model=list[CrawlRunRead],
)
def list_crawls(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> list[CrawlRun]:
    if session.get(Company, company_id) is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    return list(
        session.scalars(
            select(CrawlRun)
            .where(CrawlRun.company_id == company_id)
            .order_by(CrawlRun.started_at.desc())
        )
    )


@router.get(
    "/companies/{company_id}/sources/{source_id}/checks",
    response_model=list[SourceCheckRead],
)
def list_source_checks(
    company_id: UUID,
    source_id: UUID,
    session: Session = Depends(get_db),
) -> list[SourceCheck]:
    if session.get(Company, company_id) is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    source = session.get(Source, source_id)
    if source is None or source.company_id != company_id:
        raise HTTPException(status_code=404, detail="Source not found.")
    return list(
        session.scalars(
            select(SourceCheck)
            .where(SourceCheck.source_id == source_id)
            .order_by(SourceCheck.checked_at.desc())
        )
    )
