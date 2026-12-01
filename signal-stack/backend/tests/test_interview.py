import asyncio

import pytest
import httpx
from pydantic import BaseModel
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend import db
from backend.db import Base
from backend.models import Company, InterviewQA, ProfileField
from backend.main import app
from backend.routers import interview as interview_router
from backend.schemas import (
    InterviewExtractedFact,
    InterviewExtractedFacts,
    InterviewQuestionCandidate,
)
from backend.services import interview
from backend.services.llm import LLMProviderError


def _session_factory() -> tuple[sessionmaker[Session], Engine]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    return factory, engine


def test_interview_persists_answers_followups_and_rejects_repeated_questions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(
        name="Example Company",
        url="https://example.com/",
        industry="Consulting services",
    )
    session.add(company)
    session.commit()
    session.add(
        ProfileField(
            company_id=company.id,
            field="customer_segments",
            value="Regional logistics companies",
            status="assumption",
        )
    )
    session.commit()

    candidates = [
        InterviewQuestionCandidate(
            question="Which consulting service lines generate most revenue?",
            topic="business_lines_revenue",
            why_asking="This identifies the company's main revenue drivers.",
        ),
        InterviewQuestionCandidate(
            question="What makes your consulting services grow?",
            topic="business_lines_revenue",
            why_asking="This clarifies the drivers behind your largest business line.",
            is_followup=True,
        ),
        InterviewQuestionCandidate(
            question="Which consulting service lines generate most revenue?",
            topic="top_customer_segments",
            why_asking="This identifies the most important customer groups.",
        ),
        InterviewQuestionCandidate(
            question="Which regional logistics customers contribute most to growth?",
            topic="top_customer_segments",
            why_asking="This identifies the segments with the greatest opportunity.",
        ),
    ]
    calls = {"questions": 0}

    async def fake_generate(*args: object, **kwargs: object) -> BaseModel:
        response_model = kwargs.get(
            "response_model", args[2] if len(args) > 2 else None
        )
        if response_model is InterviewQuestionCandidate:
            calls["questions"] += 1
            return candidates.pop(0)
        assert response_model is InterviewExtractedFacts
        return InterviewExtractedFacts(
            facts=[
                InterviewExtractedFact(
                    field="business_model",
                    value="Revenue primarily comes from consulting services.",
                )
            ]
        )

    monkeypatch.setattr(interview, "generate_structured_response", fake_generate)

    async def run_flow():
        first = await interview.get_next_question(session, company.id)
        pending = await interview.get_next_question(session, company.id)
        answer = await interview.answer_question(
            session,
            first.question_id,
            "We earn revenue from advisory services.",
            False,
        )
        followup = await interview.get_next_question(session, company.id)
        await interview.answer_question(
            session,
            followup.question_id,
            None,
            True,
        )
        next_core = await interview.get_next_question(session, company.id)
        return first, pending, answer, followup, next_core

    first, pending, answer, followup, next_core = asyncio.run(run_flow())

    assert first.question_id == pending.question_id
    assert calls["questions"] == 4
    assert followup.is_followup is True
    assert followup.core_completed == 1
    assert next_core.topic == "top_customer_segments"
    assert next_core.core_completed == 1
    assert answer["extracted_facts"][0].field == "business_model"

    saved_answer = session.get(InterviewQA, first.question_id)
    assert saved_answer is not None
    assert saved_answer.answer == "We earn revenue from advisory services."
    saved_fact = session.scalar(
        select(ProfileField).where(
            ProfileField.company_id == company.id,
            ProfileField.field == "business_model",
        )
    )
    assert saved_fact is not None
    assert saved_fact.status == "founder_stated"
    session.close()
    engine.dispose()


def test_startup_adds_why_asking_to_an_existing_interview_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE companies (id CHAR(32) PRIMARY KEY)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE interview_qa ("
            "id CHAR(32) PRIMARY KEY, company_id CHAR(32) NOT NULL, "
            "idx INTEGER NOT NULL, topic VARCHAR(255) NOT NULL, "
            "question TEXT NOT NULL, answer TEXT, skipped BOOLEAN NOT NULL, "
            "is_followup BOOLEAN NOT NULL, updated_at DATETIME NOT NULL)"
        )
    monkeypatch.setattr(db, "engine", engine)

    db.create_tables()

    column_names = {
        column["name"] for column in inspect(engine).get_columns("interview_qa")
    }
    assert "why_asking" in column_names
    engine.dispose()


def test_question_similarity_flags_substantial_repeats() -> None:
    assert interview._is_substantial_repeat(
        "Which customer groups contribute most to growth?",
        ["Which customer groups contribute most to your growth?"],
    )
    assert not interview._is_substantial_repeat(
        "What material risks could disrupt your plans?",
        ["Which customer groups contribute most to your growth?"],
    )


def test_company_specific_guard_rejects_generic_question() -> None:
    profile_context = (
        "Study abroad advising for students in India with university selection "
        "and application assistance."
    )

    assert not interview._is_company_specific(
        "What are your top growth priorities for next year?",
        profile_context,
    )
    assert interview._is_company_specific(
        "How are Indian students using your university application assistance?",
        profile_context,
    )


def test_interview_finishes_after_ten_core_questions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Complete Company", url="https://complete.example/")
    session.add(company)
    session.commit()
    session.add_all(
        InterviewQA(
            company_id=company.id,
            idx=index,
            topic=topic,
            question=f"Question about {topic}?",
            skipped=True,
        )
        for index, (topic, _) in enumerate(interview.CORE_TOPICS, start=1)
    )
    session.commit()

    async def unexpected_generation(
        *args: object, **kwargs: object
    ) -> BaseModel:
        assert args or kwargs
        pytest.fail("No question should be generated after all core topics are asked.")

    monkeypatch.setattr(
        interview, "generate_structured_response", unexpected_generation
    )

    result = asyncio.run(interview.get_next_question(session, company.id))

    assert result.complete is True
    assert result.question is None
    assert result.core_completed == 10
    session.close()
    engine.dispose()


def test_interview_retries_invalid_structured_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Retry Company", url="https://retry.example/")
    session.add(company)
    session.commit()
    attempts = 0

    async def flaky_generate(*args: object, **kwargs: object) -> BaseModel:
        nonlocal attempts
        attempts += 1
        response_model = kwargs.get(
            "response_model", args[2] if len(args) > 2 else None
        )
        if attempts == 1:
            raise LLMProviderError(
                "Groq could not produce a valid structured response; retry.",
                502,
            )
        assert response_model is InterviewQuestionCandidate
        return InterviewQuestionCandidate(
            question="What decisions should Retry Company support?",
            topic="decisions_to_support",
            why_asking="This focuses future intelligence work on useful decisions.",
        )

    monkeypatch.setattr(interview, "generate_structured_response", flaky_generate)

    result = asyncio.run(interview.get_next_question(session, company.id))

    assert attempts == 2
    assert result.topic == "decisions_to_support"
    session.close()
    engine.dispose()


def test_interview_api_persists_answer_and_returns_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="API Company", url="https://api.example/")
    session.add(company)
    session.commit()
    company_id = company.id
    session.close()
    monkeypatch.setattr(interview_router, "SessionLocal", factory)

    async def fake_generate(*args: object, **kwargs: object) -> BaseModel:
        response_model = kwargs.get(
            "response_model", args[2] if len(args) > 2 else None
        )
        if response_model is InterviewQuestionCandidate:
            return InterviewQuestionCandidate(
                question="What problem do your customers most need solved?",
                topic="customer_problems",
                why_asking="This identifies the core customer need.",
            )
        return InterviewExtractedFacts(
            facts=[
                InterviewExtractedFact(
                    field="customer_problems",
                    value="Customers need faster onboarding.",
                )
            ]
        )

    monkeypatch.setattr(interview, "generate_structured_response", fake_generate)

    async def exercise_api() -> tuple[httpx.Response, httpx.Response, httpx.Response]:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            next_response = await client.get(
                "/interview/next", params={"company_id": str(company_id)}
            )
            answer_response = await client.post(
                "/interview/answer",
                json={
                    "question_id": next_response.json()["question_id"],
                    "answer": "Customers need faster onboarding.",
                },
            )
            history_response = await client.get(
                "/interview/history", params={"company_id": str(company_id)}
            )
            return next_response, answer_response, history_response

    next_response, answer_response, history_response = asyncio.run(exercise_api())

    assert next_response.status_code == 200
    assert next_response.json()["topic"] == "customer_problems"
    assert answer_response.status_code == 200
    assert answer_response.json()["extracted_facts"][0]["field"] == "customer_problems"
    assert history_response.status_code == 200
    assert history_response.json()["core_completed"] == 1
    assert history_response.json()["items"][0]["answer"] == (
        "Customers need faster onboarding."
    )
    engine.dispose()
