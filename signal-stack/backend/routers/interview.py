from collections.abc import Generator
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.db import SessionLocal
from backend.schemas import (
    InterviewAnswerRequest,
    InterviewAnswerResponse,
    InterviewHistoryResponse,
    InterviewNextResponse,
)
from backend.services.interview import (
    InterviewGenerationError,
    answer_question,
    get_interview_history,
    get_next_question,
)
from backend.services.llm import (
    LLMConfigurationError,
    LLMOutputError,
    LLMProviderError,
)


router = APIRouter(prefix="/interview", tags=["interview"])


def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@router.get("/next", response_model=InterviewNextResponse)
async def next_question(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> InterviewNextResponse:
    try:
        return await get_next_question(session, company_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InterviewGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (LLMOutputError, LLMProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/history", response_model=InterviewHistoryResponse)
def interview_history(
    company_id: UUID,
    session: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return get_interview_history(session, company_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/answer", response_model=InterviewAnswerResponse)
async def submit_answer(
    payload: InterviewAnswerRequest,
    session: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return await answer_question(
            session,
            payload.question_id,
            payload.answer,
            payload.skip,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (LLMOutputError, LLMProviderError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
