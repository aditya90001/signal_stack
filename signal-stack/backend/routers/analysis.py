from collections.abc import Generator
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.db import SessionLocal
from backend.models import (
    Company,
    Competitor,
    CustomerSignal,
    Development,
    Document,
    InternalFinding,
    InternalUpload,
    Source,
)
from backend.schemas import (
    AnalysisRunResponse,
    CustomerSignalRead,
    DevelopmentFeedRead,
    InternalFindingRead,
    InternalUploadRead,
    InternalUploadResponse,
    TriageReviewRead,
)
from backend.services.analysis import analyze_company_documents
from backend.services.internal_intel import (
    InternalExtractionError,
    MAX_UPLOAD_BYTES,
    rebuild_customer_signals,
    store_internal_upload,
)


router = APIRouter(tags=["analysis"])


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _require_company(session: Session, company_id: UUID) -> None:
    if session.get(Company, company_id) is None:
        raise HTTPException(status_code=404, detail="Company not found.")


@router.post(
    "/companies/{company_id}/analysis/run",
    response_model=AnalysisRunResponse,
)
async def run_analysis(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> dict[str, object]:
    _require_company(session, company_id)
    try:
        result = await analyze_company_documents(session, company_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    result["customer_signals"] = rebuild_customer_signals(session, company_id)
    return result


@router.get(
    "/companies/{company_id}/developments",
    response_model=list[DevelopmentFeedRead],
)
def list_developments(
    company_id: UUID,
    category: Literal["customers", "competitors", "market", "internal"] | None = None,
    competitor_id: UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_relevance: float | None = Query(default=None, ge=0, le=1),
    min_impact: float | None = Query(default=None, ge=0, le=1),
    verified_status: Literal["verified", "single_source"] | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
) -> list[dict[str, object]]:
    _require_company(session, company_id)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=422,
            detail="date_from must be on or before date_to.",
        )

    statement = (
        select(Development, Document, Competitor.name)
        .join(Document, Document.id == Development.document_id)
        .outerjoin(Competitor, Competitor.id == Development.competitor_id)
        .where(Development.company_id == company_id)
    )
    if category:
        statement = statement.where(Development.category == category)
    if competitor_id:
        statement = statement.where(Development.competitor_id == competitor_id)
    if date_from:
        statement = statement.where(
            func.coalesce(Development.event_date, Document.published_at)
            >= datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        )
    if date_to:
        statement = statement.where(
            func.coalesce(Development.event_date, Document.published_at)
            < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc)
        )
    if min_relevance is not None:
        statement = statement.where(Development.sc_relevance >= min_relevance)
    if min_impact is not None:
        statement = statement.where(Development.sc_impact >= min_impact)
    if verified_status:
        statement = statement.where(
            Development.verified_status == verified_status
        )
    rows = session.execute(
        statement.order_by(
            Development.final_score.desc(),
            Development.created_at.desc(),
        )
        .offset(offset)
        .limit(limit)
    )
    results: list[dict[str, object]] = []
    for development, document, competitor_name in rows:
        results.append(
            {
                "id": development.id,
                "document_id": document.id,
                "title": document.title,
                "category": development.category,
                "competitor_id": development.competitor_id,
                "competitor_name": competitor_name,
                "what_happened": development.what_happened,
                "event_date": development.event_date,
                "published_at": document.published_at,
                "source_url": development.source_url,
                "evidence_snippet": development.evidence_snippet,
                "verified_status": development.verified_status,
                "verification_reason": development.verification_reason,
                "why_it_matters": development.why_it_matters,
                "business_area": development.business_area,
                "impact_type": development.impact_type,
                "urgency": development.urgency,
                "suggested_action": development.suggested_action,
                "source_reliability": development.source_reliability,
                "evidence_strength": development.evidence_strength,
                "strategic_relevance": development.strategic_relevance,
                "relevance_score": development.sc_relevance,
                "impact_score": development.sc_impact,
                "urgency_score": development.sc_urgency,
                "credibility_score": development.sc_credibility,
                "recency_score": development.sc_recency,
                "novelty_score": development.sc_novelty,
                "final_score": development.final_score,
                "score_explanation": development.score_explanation,
                "triage_status": document.triage_status,
                "triage_score": document.triage_score,
                "triage_reason": document.triage_reason,
            }
        )
    return results


@router.get(
    "/companies/{company_id}/analysis/review-queue",
    response_model=list[TriageReviewRead],
)
def list_review_queue(
    company_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    session: Session = Depends(get_db),
) -> list[dict[str, object]]:
    _require_company(session, company_id)
    rows = session.execute(
        select(Document, Source.category)
        .join(Source, Source.id == Document.source_id)
        .where(
            Document.company_id == company_id,
            Document.triage_status.in_(("relevant", "uncertain")),
            ~select(Development.id)
            .where(Development.document_id == Document.id)
            .exists(),
        )
        .order_by(Document.discovered_at.desc())
        .limit(limit)
    )
    return [
        {
            "id": document.id,
            "title": document.title,
            "url": document.url,
            "source_category": source_category,
            "triage_status": document.triage_status,
            "triage_score": document.triage_score,
            "triage_reason": document.triage_reason,
            "discovered_at": document.discovered_at,
        }
        for document, source_category in rows
    ]


@router.get(
    "/companies/{company_id}/customer-signals",
    response_model=list[CustomerSignalRead],
)
def list_customer_signals(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> list[CustomerSignal]:
    _require_company(session, company_id)
    return list(
        session.scalars(
            select(CustomerSignal)
            .where(CustomerSignal.company_id == company_id)
            .order_by(CustomerSignal.frequency.desc(), CustomerSignal.theme)
        )
    )


@router.post(
    "/companies/{company_id}/internal-uploads",
    response_model=InternalUploadResponse,
)
async def upload_internal_document(
    company_id: UUID,
    file: UploadFile = File(...),
    is_synthetic: bool = Form(default=False),
    session: Session = Depends(get_db),
) -> dict[str, object]:
    _require_company(session, company_id)
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    filename = file.filename or ""
    try:
        upload, findings = store_internal_upload(
            session,
            company_id,
            filename,
            data,
            is_synthetic,
        )
    except InternalExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "upload": InternalUploadRead.model_validate(upload),
        "findings": [
            {
                "id": finding.id,
                "upload_id": finding.upload_id,
                "filename": upload.filename,
                "kind": finding.kind,
                "text": finding.text,
                "frequency": finding.frequency,
                "quotes": finding.quotes or ([finding.quote] if finding.quote else []),
                "is_synthetic": upload.is_synthetic,
            }
            for finding in findings
        ],
    }


@router.get(
    "/companies/{company_id}/internal-findings",
    response_model=list[InternalFindingRead],
)
def list_internal_findings(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> list[dict[str, object]]:
    _require_company(session, company_id)
    rows = session.execute(
        select(InternalFinding, InternalUpload)
        .join(InternalUpload, InternalUpload.id == InternalFinding.upload_id)
        .where(InternalFinding.company_id == company_id)
        .order_by(InternalUpload.uploaded_at.desc(), InternalFinding.kind)
    )
    return [
        {
            "id": finding.id,
            "upload_id": finding.upload_id,
            "filename": upload.filename,
            "kind": finding.kind,
            "text": finding.text,
            "frequency": finding.frequency,
            "quotes": finding.quotes or ([finding.quote] if finding.quote else []),
            "is_synthetic": upload.is_synthetic,
        }
        for finding, upload in rows
    ]
