from collections.abc import Generator
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import SessionLocal
from backend.models import Company, ProfileField, utc_now
from backend.schemas import (
    CompanyCreate,
    CompanyRead,
    ProfileFieldRead,
    ProfileFieldUpdate,
    ResearchResponse,
)
from backend.services.llm import (
    LLMConfigurationError,
    LLMOutputError,
    LLMProviderError,
)
from backend.services.research import ResearchError, research_company


router = APIRouter(prefix="/companies", tags=["companies"])


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@router.post("", response_model=CompanyRead, status_code=status.HTTP_201_CREATED)
def create_company(
    payload: CompanyCreate,
    session: Session = Depends(get_db),
) -> Company:
    company = Company(name=payload.name, url=str(payload.url))
    session.add(company)
    session.commit()
    session.refresh(company)
    return company


@router.get("", response_model=list[CompanyRead])
def list_companies(session: Session = Depends(get_db)) -> list[Company]:
    return list(
        session.scalars(
            select(Company).order_by(Company.created_at.desc(), Company.name)
        )
    )


@router.get("/{company_id}/profile", response_model=list[ProfileFieldRead])
def get_company_profile(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> list[ProfileField]:
    if session.get(Company, company_id) is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    return list(
        session.scalars(
            select(ProfileField)
            .where(ProfileField.company_id == company_id)
            .order_by(ProfileField.field)
        )
    )


@router.put(
    "/{company_id}/profile/{field}",
    response_model=ProfileFieldRead,
)
def update_profile_field(
    company_id: UUID,
    field: str,
    payload: ProfileFieldUpdate,
    session: Session = Depends(get_db),
) -> ProfileField:
    if session.get(Company, company_id) is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    profile_field = session.scalar(
        select(ProfileField).where(
            ProfileField.company_id == company_id,
            ProfileField.field == field,
        )
    )
    if profile_field is None:
        raise HTTPException(status_code=404, detail="Profile field not found.")

    profile_field.value = payload.value
    profile_field.status = "founder_stated"
    profile_field.evidence_url = None
    profile_field.evidence_quote = None
    profile_field.updated_at = utc_now()
    session.commit()
    session.refresh(profile_field)
    return profile_field


@router.post(
    "/{company_id}/research",
    response_model=ResearchResponse,
)
async def research_company_endpoint(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> dict[str, object]:
    company = session.get(Company, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    company_name = company.name
    company_url = company.url
    session.commit()

    try:
        return await research_company(
            session,
            company_id,
            company_name,
            company_url,
        )
    except ResearchError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (LLMOutputError, LLMProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
