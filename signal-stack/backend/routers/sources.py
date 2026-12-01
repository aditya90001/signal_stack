from collections.abc import Generator
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import SessionLocal
from backend.models import Company, Competitor, Source
from backend.schemas import (
    CompetitorRead,
    DiscoveryResponse,
    SourceCreate,
    SourceRead,
    SourceStatusUpdate,
)
from backend.services.discovery import DiscoveryError, discover_company_sources
from backend.services.llm import (
    LLMConfigurationError,
    LLMOutputError,
    LLMProviderError,
)


router = APIRouter(tags=["sources"])


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _require_company(session: Session, company_id: UUID) -> Company:
    company = session.get(Company, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="Company not found.")
    return company


@router.post(
    "/companies/{company_id}/sources/discover",
    response_model=DiscoveryResponse,
)
async def discover_sources(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> dict[str, object]:
    _require_company(session, company_id)
    try:
        return await discover_company_sources(session, company_id)
    except DiscoveryError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (LLMOutputError, LLMProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get(
    "/companies/{company_id}/sources",
    response_model=list[SourceRead],
)
def list_sources(
    company_id: UUID,
    category: str | None = None,
    session: Session = Depends(get_db),
) -> list[Source]:
    _require_company(session, company_id)
    statement = select(Source).where(Source.company_id == company_id)
    if category:
        statement = statement.where(Source.category == category)
    statement = statement.order_by(
        Source.category,
        Source.status,
        Source.relevance.desc(),
        Source.name,
    )
    return list(session.scalars(statement))


@router.post(
    "/companies/{company_id}/sources",
    response_model=SourceRead,
    status_code=status.HTTP_201_CREATED,
)
def add_source(
    company_id: UUID,
    payload: SourceCreate,
    session: Session = Depends(get_db),
) -> Source:
    _require_company(session, company_id)
    existing = session.scalar(
        select(Source).where(
            Source.company_id == company_id,
            Source.url == payload.url,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="This URL is already in the company's source stack.",
        )
    source = Source(
        company_id=company_id,
        category=payload.category,
        name=payload.name,
        url=payload.url,
        source_type=payload.source_type,
        reason=payload.reason,
        status="discovered",
        s_specific=0.7,
        s_recent=0.7,
        s_credible=0.7,
        relevance=0.7,
    )
    session.add(source)
    session.commit()
    session.refresh(source)
    return source


@router.put(
    "/companies/{company_id}/sources/{source_id}",
    response_model=SourceRead,
)
def update_source_status(
    company_id: UUID,
    source_id: UUID,
    payload: SourceStatusUpdate,
    session: Session = Depends(get_db),
) -> Source:
    _require_company(session, company_id)
    source = session.get(Source, source_id)
    if source is None or source.company_id != company_id:
        raise HTTPException(status_code=404, detail="Source not found.")
    source.status = payload.status
    session.commit()
    session.refresh(source)
    return source


@router.delete(
    "/companies/{company_id}/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_source(
    company_id: UUID,
    source_id: UUID,
    session: Session = Depends(get_db),
) -> None:
    _require_company(session, company_id)
    source = session.get(Source, source_id)
    if source is None or source.company_id != company_id:
        raise HTTPException(status_code=404, detail="Source not found.")
    session.delete(source)
    session.commit()


@router.post(
    "/companies/{company_id}/sources/approve-all",
    response_model=list[SourceRead],
)
def approve_all_sources(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> list[Source]:
    _require_company(session, company_id)
    sources = list(
        session.scalars(
            select(Source).where(
                Source.company_id == company_id,
                Source.status == "discovered",
            )
        )
    )
    for source in sources:
        if source.status != "blocked":
            source.status = "approved"
    session.commit()
    return sources


@router.get(
    "/companies/{company_id}/competitors",
    response_model=list[CompetitorRead],
)
def list_competitors(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> list[Competitor]:
    _require_company(session, company_id)
    return list(
        session.scalars(
            select(Competitor)
            .where(Competitor.company_id == company_id)
            .order_by(Competitor.name)
        )
    )
