from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import settings
from backend.db import SessionLocal
from backend.models import (
    AuditReport,
    Brief,
    BriefAction,
    Company,
    CompanySettings,
    Failure,
)
from backend.schemas import (
    AuditReportRead,
    BriefActionRead,
    BriefActionUpdate,
    BriefGenerateResponse,
    BriefRead,
    FailureRead,
    JobResponse,
    ReassessResponse,
    SettingsRead,
    SettingsUpdate,
)
from backend.services.audit import run_audit
from backend.services.brief import generate_brief
from backend.services.jobs import monthly_job, weekly_job
from backend.services.reassessment import reassess_company
from backend.services.scheduler import configure_scheduler, schedule_test_job


router = APIRouter(tags=["operations"])


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _require_company(session: Session, company_id: UUID) -> None:
    if session.get(Company, company_id) is None:
        raise HTTPException(status_code=404, detail="Company not found.")


def _require_job_authorization(x_job_token: str | None) -> None:
    if not settings.job_token:
        return
    if x_job_token != settings.job_token:
        raise HTTPException(status_code=401, detail="Invalid job token.")


@router.post(
    "/companies/{company_id}/briefs/generate",
    response_model=BriefGenerateResponse,
)
def generate_company_brief(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> dict[str, object]:
    _require_company(session, company_id)
    try:
        brief = generate_brief(session, company_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    actions = list(
        session.scalars(
            select(BriefAction)
            .where(BriefAction.brief_id == brief.id)
            .order_by(BriefAction.priority.desc(), BriefAction.id)
        )
    )
    return {"brief": brief, "actions": actions}


@router.get(
    "/companies/{company_id}/briefs",
    response_model=list[BriefRead],
)
def list_briefs(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> list[Brief]:
    _require_company(session, company_id)
    return list(
        session.scalars(
            select(Brief)
            .where(Brief.company_id == company_id)
            .order_by(Brief.created_at.desc())
        )
    )


@router.get(
    "/briefs/{brief_id}",
    response_model=BriefRead,
)
def get_brief(
    brief_id: UUID,
    session: Session = Depends(get_db),
) -> Brief:
    brief = session.get(Brief, brief_id)
    if brief is None:
        raise HTTPException(status_code=404, detail="Brief not found.")
    return brief


@router.get(
    "/briefs/{brief_id}/actions",
    response_model=list[BriefActionRead],
)
def list_brief_actions(
    brief_id: UUID,
    session: Session = Depends(get_db),
) -> list[BriefAction]:
    if session.get(Brief, brief_id) is None:
        raise HTTPException(status_code=404, detail="Brief not found.")
    return list(
        session.scalars(
            select(BriefAction)
            .where(BriefAction.brief_id == brief_id)
            .order_by(BriefAction.priority.desc(), BriefAction.id)
        )
    )


@router.patch(
    "/brief-actions/{action_id}",
    response_model=BriefActionRead,
)
def update_brief_action(
    action_id: UUID,
    payload: BriefActionUpdate,
    session: Session = Depends(get_db),
) -> BriefAction:
    action = session.get(BriefAction, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Brief action not found.")
    if payload.owner is not None:
        action.owner = payload.owner.strip() or None
    if payload.priority is not None:
        action.priority = payload.priority
    if payload.status is not None:
        action.status = payload.status
    session.commit()
    session.refresh(action)
    return action


@router.get(
    "/companies/{company_id}/settings",
    response_model=SettingsRead,
)
def get_settings(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> CompanySettings:
    _require_company(session, company_id)
    setting = session.get(CompanySettings, company_id)
    if setting is None:
        setting = CompanySettings(company_id=company_id)
        session.add(setting)
        session.commit()
        session.refresh(setting)
    return setting


@router.put(
    "/companies/{company_id}/settings",
    response_model=SettingsRead,
)
def update_settings(
    company_id: UUID,
    payload: SettingsUpdate,
    session: Session = Depends(get_db),
) -> CompanySettings:
    _require_company(session, company_id)
    setting = session.get(CompanySettings, company_id)
    if setting is None:
        setting = CompanySettings(company_id=company_id)
        session.add(setting)
    for field in (
        "brief_day",
        "brief_time",
        "timezone",
        "monitor_freq_hours",
        "refresh_freq_days",
        "audit_enabled",
    ):
        value = getattr(payload, field)
        if value is not None:
            setattr(setting, field, value)
    session.commit()
    session.refresh(setting)
    configure_scheduler()
    return setting


@router.post(
    "/companies/{company_id}/audit",
    response_model=AuditReportRead,
)
def create_audit(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> AuditReport:
    _require_company(session, company_id)
    try:
        return run_audit(session, company_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/companies/{company_id}/audit-reports",
    response_model=list[AuditReportRead],
)
def list_audits(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> list[AuditReport]:
    _require_company(session, company_id)
    return list(
        session.scalars(
            select(AuditReport)
            .where(AuditReport.company_id == company_id)
            .order_by(AuditReport.created_at.desc())
        )
    )


@router.get(
    "/failures",
    response_model=list[FailureRead],
)
def list_failures(
    limit: int = Query(default=50, ge=1, le=200),
    company_id: UUID | None = None,
    session: Session = Depends(get_db),
) -> list[Failure]:
    statement = select(Failure).order_by(Failure.created_at.desc()).limit(limit)
    if company_id is not None:
        statement = statement.where(Failure.company_id == company_id)
    return list(session.scalars(statement))


@router.post(
    "/companies/{company_id}/reassess",
    response_model=ReassessResponse,
)
async def reassess(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> dict[str, object]:
    _require_company(session, company_id)
    try:
        return await reassess_company(session, company_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/companies/{company_id}/jobs/weekly",
    response_model=JobResponse,
)
async def run_weekly(
    company_id: UUID,
    x_job_token: str | None = Header(default=None),
    session: Session = Depends(get_db),
) -> dict[str, object]:
    _require_company(session, company_id)
    _require_job_authorization(x_job_token)
    return await weekly_job(company_id)


@router.post(
    "/companies/{company_id}/jobs/monthly",
    response_model=JobResponse,
)
async def run_monthly(
    company_id: UUID,
    x_job_token: str | None = Header(default=None),
    session: Session = Depends(get_db),
) -> dict[str, object]:
    _require_company(session, company_id)
    _require_job_authorization(x_job_token)
    return await monthly_job(company_id)


@router.post(
    "/companies/{company_id}/jobs/test-schedule",
)
def schedule_test(
    company_id: UUID,
    minutes: int = Query(default=2, ge=1, le=60),
    session: Session = Depends(get_db),
) -> dict[str, object]:
    _require_company(session, company_id)
    run_at = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    job_id = schedule_test_job(company_id, run_at)
    return {
        "job_id": job_id,
        "run_at": run_at.isoformat(),
        "timezone": "UTC",
        "status": "scheduled",
    }
